import urllib.error

import pymupdf
import pytest

from ifage_common import download, sourcedb
from ifage_common.progress import NullProgress

SCHEMA = "CREATE TABLE IF NOT EXISTS documents (rid TEXT PRIMARY KEY, kind TEXT, lang TEXT, url TEXT)"
VIEWS = ["CREATE VIEW download_candidates AS SELECT rid AS id, rid AS record_id, url AS pdf_url, kind, lang, "
         "CAST(rid AS INTEGER) AS sort_key FROM documents"]


def make_pdf(pages: int = 1, text: str = "") -> bytes:
    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page().insert_text((50, 50), text)
    data = doc.tobytes()
    doc.close()
    return data


class FakeProgress(NullProgress):
    def __init__(self):
        self.fields = {}

    def update(self, task, advance=0, **fields):
        self.fields.update(fields)


@pytest.fixture
def conn():
    connection = sourcedb.open_db(":memory:", "test", SCHEMA, VIEWS, check_same_thread=False)
    rows = [(str(i), "a" if i < 6 else "b", "fre" if i % 2 else "eng", f"https://x/{i}.pdf") for i in range(1, 11)]
    connection.executemany("INSERT INTO documents VALUES (?, ?, ?, ?)", rows)
    yield connection
    connection.close()


def server(broken=()):
    def fetch(row):
        if any(b == row["id"] for b in broken):
            raise urllib.error.HTTPError(row["pdf_url"], 404, "nf", {}, None)
        return make_pdf(text=row["id"])

    return fetch


def test_pdf_info_and_garbage():
    data = make_pdf(3)
    assert download.pdf_info(data)["pages"] == 3
    with pytest.raises(ValueError):
        download.pdf_info(b"<html>")


def test_select_caps_count_previous_downloads():
    rows = [{"id": str(i), "lang": lang} for i, lang in enumerate(["fre"] * 3 + ["eng"] * 3)]
    picked = download.select(rows, None, seed=1, caps={"lang": 2}, already={"lang": {"fre": 1}})
    assert sorted(r["lang"] for r in picked) == ["eng", "eng", "fre"]


def test_select_is_deterministic():
    rows = [{"id": str(i)} for i in range(20)]
    assert download.select(rows, 5, seed=3) == download.select(rows, 5, seed=3)


def test_run_names_files_by_id_filters_and_records_errors(conn, tmp_path):
    progress = FakeProgress()
    config = download.DownloadConfig(workers=2, filters={"kind": ["a"]})
    outcome = download.run(conn, tmp_path, server(broken={"3"}), config, progress)
    assert outcome == {"ok": 4, "error": 1}
    assert progress.fields["errors"] == 1
    assert sorted(p.name for p in tmp_path.glob("*.pdf")) == ["1.pdf", "2.pdf", "4.pdf", "5.pdf"]
    assert not list(tmp_path.glob("*.part"))
    assert sourcedb.top_errors(conn) == [("HTTP 404", 1)]


def test_run_caps_count_earlier_runs(conn, tmp_path):
    download.run(conn, tmp_path, server(), download.DownloadConfig(caps={"lang": 2}), NullProgress())
    assert download.downloaded_by(conn, "lang") == {"eng": 2, "fre": 2}
    outcome = download.run(conn, tmp_path, server(), download.DownloadConfig(caps={"lang": 3}), NullProgress())
    assert outcome == {"ok": 2}


def test_retry_only_fetches_failed(conn, tmp_path):
    download.run(conn, tmp_path, server(broken={"3"}), download.DownloadConfig(limit=10), NullProgress())
    fetched = []

    def fetch(row):
        fetched.append(row["id"])
        return make_pdf()

    outcome = download.run(conn, tmp_path, fetch, download.DownloadConfig(retry=True), NullProgress())
    assert fetched == ["3"] and outcome == {"ok": 1}


def test_plain_run_skips_earlier_failures(conn, tmp_path):
    download.run(conn, tmp_path, server(broken={"3"}), download.DownloadConfig(limit=10), NullProgress())
    fetched = []

    def fetch(row):
        fetched.append(row["id"])
        return make_pdf()

    assert download.run(conn, tmp_path, fetch, download.DownloadConfig(), NullProgress()) == {}
    assert fetched == []


def test_existing_file_is_reused_without_fetching(conn, tmp_path):
    (tmp_path / "1.pdf").write_bytes(make_pdf(2))

    def fetch(row):
        raise AssertionError("should not fetch")

    config = download.DownloadConfig(filters={"kind": ["a"]}, limit=6)
    conn.execute("DELETE FROM documents WHERE rid != '1'")
    download.run(conn, tmp_path, fetch, config, NullProgress())
    assert conn.execute("SELECT pages FROM pdf_files WHERE id = '1'").fetchone()[0] == 2


def test_extra_is_written_by_main_thread(conn, tmp_path):
    seen = []
    fetch = lambda row: (make_pdf(), {"files": row["id"]})
    download.run(conn, tmp_path, fetch, download.DownloadConfig(limit=2), NullProgress(),
                 on_extra=lambda extra, result: seen.append((extra["files"], result["record_id"])))
    assert sorted(a == b for a, b in seen) == [True, True]
