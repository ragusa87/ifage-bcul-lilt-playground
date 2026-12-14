import urllib.error

import pytest

import download
import harvest
import store
from tests.fixtures import hf_row, tiny_pdf


class FakeProgress:
    def __init__(self):
        self.fields = {}

    def add_task(self, *args, **kwargs):
        return 0

    def update(self, task, advance=0, **fields):
        self.fields.update(fields)


@pytest.fixture
def conn():
    connection = store.connect(":memory:")
    rows = [
        hf_row("r1"),
        hf_row("r2", language="eng"),
        hf_row("r3", language="eng"),
        hf_row("r4", license_type="CC BY-NC"),
        hf_row("r7", language="spa"),
        hf_row("r8", license_type="CC BY-ND"),
        hf_row("r5", url_pdf="https://example.org/same.pdf"),
        hf_row("r6", url_pdf="https://example.org/same.pdf"),
    ]
    harvest.run(connection, ["s0"], lambda _: rows)
    yield connection
    connection.close()


def server(broken=()):
    served = {}

    def get_bytes(url):
        if any(b in url for b in broken):
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)
        return served.setdefault(url, tiny_pdf(url.rsplit("/", 1)[-1]))

    return get_bytes


def test_select_caps_per_language_counting_previous_downloads():
    rows = [{"record_id": str(i), "language": lang} for i, lang in enumerate(["fre"] * 3 + ["eng"] * 3)]
    picked = download.select(rows, None, seed=1, caps={"language": 2}, already={"language": {"fre": 1}})
    langs = sorted(r["language"] for r in picked)
    assert langs == ["eng", "eng", "fre"]


def test_select_is_deterministic():
    rows = [{"record_id": str(i), "language": "eng"} for i in range(20)]
    assert download.select(rows, 5, seed=3) == download.select(rows, 5, seed=3)


def test_select_applies_language_and_publisher_caps_together():
    rows = [{"record_id": f"{p}{i}", "language": "eng", "publisher": p} for p in "AB" for i in range(5)]
    picked = download.select(rows, None, seed=2, caps={"language": 4, "publisher": 3, "unused": None})
    by_publisher = sorted(r["publisher"] for r in picked)
    assert len(picked) == 4 and by_publisher.count("A") <= 3 and by_publisher.count("B") <= 3


def test_downloaded_by_rejects_unknown_column(conn):
    with pytest.raises(ValueError):
        store.downloaded_by(conn, "1; DROP TABLE documents")


def test_pdf_info_rejects_non_pdf():
    with pytest.raises(ValueError):
        download.pdf_info(b"<html>")


def test_run_skips_other_licences_and_languages_and_names_files_by_hash(conn, tmp_path):
    outcome = download.run(conn, tmp_path, server(), download.DownloadConfig(workers=1), FakeProgress())
    assert outcome["ok"] == 5
    skipped = "SELECT COUNT(*) FROM pdf_files WHERE record_id IN ('r4', 'r7', 'r8')"
    assert conn.execute(skipped).fetchone()[0] == 0
    ids = [r[0] for r in conn.execute("SELECT id FROM ocr_documents")]
    assert len(ids) == 4
    assert sorted(p.stem for p in (tmp_path / "doab" / "pdf").glob("*.pdf")) == sorted(ids)


def test_run_reports_error_count_to_progress(conn, tmp_path):
    progress = FakeProgress()
    download.run(conn, tmp_path, server(broken=("r1", "r2")), download.DownloadConfig(workers=1), progress)
    assert progress.fields["errors"] == 2


def test_run_records_errors_and_retries_them(conn, tmp_path):
    config = download.DownloadConfig(workers=1, languages=["fre"])
    download.run(conn, tmp_path, server(broken=("r1",)), config, FakeProgress())
    assert conn.execute("SELECT error FROM pdf_files WHERE record_id = 'r1'").fetchone()[0] == "HTTP 404"
    download.run(conn, tmp_path, server(), config, FakeProgress())
    assert conn.execute("SELECT error FROM pdf_files WHERE record_id = 'r1'").fetchone()[0] is None


def test_label_documents_exposes_shared_columns(conn, tmp_path):
    download.run(conn, tmp_path, server(), download.DownloadConfig(workers=1, limit=1), FakeProgress())
    row = conn.execute("SELECT * FROM label_documents").fetchone()
    assert row.keys() == ["id", "kind", "language", "title", "subtitle", "authors", "year"]


def test_run_retry_fetches_only_failed_downloads(conn, tmp_path):
    download.run(conn, tmp_path, server(broken=("r2",)), download.DownloadConfig(workers=1, limit=3), FakeProgress())
    fetched = []

    def get_bytes(url):
        fetched.append(url)
        return tiny_pdf(url)

    config = download.DownloadConfig(workers=1, retry=True)
    assert download.run(conn, tmp_path, get_bytes, config, FakeProgress())["ok"] == len(fetched)
    assert fetched == ["https://example.org/r2.pdf"]
    assert conn.execute("SELECT COUNT(*) FROM pdf_files WHERE error IS NOT NULL").fetchone()[0] == 0


def test_run_advances_progress_as_downloads_finish(conn, tmp_path):
    import threading

    advanced = threading.Event()

    class SignalProgress(FakeProgress):
        def update(self, task, advance=0, **fields):
            advanced.set()

    config = download.DownloadConfig(workers=2)
    candidates = store.pdf_candidates(conn, config.commercial_only, config.languages)
    slow_url = download.select(candidates, None, config.seed)[0]["pdf_url"]

    def get_bytes(url):
        if url == slow_url and not advanced.wait(2):
            raise TimeoutError("progress waited for the first download")
        return tiny_pdf(url)

    assert download.run(conn, tmp_path, get_bytes, config, SignalProgress())["error"] == 0
