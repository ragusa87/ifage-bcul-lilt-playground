import urllib.error

import pymupdf
import pytest

import download
import store
from harvest import NullProgress
from tests.test_store import add


def make_pdf(pages: int) -> bytes:
    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page()
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def conn():
    connection = store.connect(":memory:")
    yield connection
    connection.close()


def test_pdf_info():
    data = make_pdf(3)
    info = download.pdf_info(data)
    assert info["pages"] == 3 and info["size"] == len(data) and len(info["sha256"]) == 64


def test_pdf_info_rejects_garbage():
    with pytest.raises(Exception):
        download.pdf_info(b"<html>not a pdf</html>")


def test_select_is_seeded_and_stratified():
    rows = [{"pid": str(i), "kind": "a" if i < 10 else "b"} for i in range(30)]
    first = download.select(rows, None, 3, seed=1)
    assert [r["pid"] for r in first] == [r["pid"] for r in download.select(rows, None, 3, seed=1)]
    assert sorted(r["kind"] for r in first) == ["a"] * 3 + ["b"] * 3
    assert len(download.select(rows, 5, None, seed=1)) == 5
    assert len(download.select(rows, None, None, seed=1)) == 30


def test_fetch_one_writes_file_and_reuses_it(tmp_path):
    data = make_pdf(2)
    calls = []
    row = {"pid": "7", "pdf_url": "https://x/7.pdf"}
    result = download.fetch_one(row, tmp_path, lambda url: calls.append(url) or data)
    assert result["pages"] == 2 and result["error"] is None
    assert download.pdf_path(tmp_path, "7").read_bytes() == data
    assert download.fetch_one(row, tmp_path, lambda url: calls.append(url) or data)["pages"] == 2
    assert calls == ["https://x/7.pdf"]


def test_fetch_one_records_errors_without_writing(tmp_path):
    def not_found(url):
        raise urllib.error.HTTPError(url, 404, "nf", {}, None)

    row = {"pid": "8", "pdf_url": "https://x/8.pdf"}
    assert download.fetch_one(row, tmp_path, not_found)["error"] == "HTTP 404"
    assert download.fetch_one(row, tmp_path, lambda url: b"<html>")["error"]
    assert not download.pdf_path(tmp_path, "8").exists()


def test_run_stores_results_and_skips_done(conn, tmp_path):
    for pid in ("1", "2"):
        add(conn, pid=pid)
        conn.execute("UPDATE documents SET pdf_url = ? WHERE pid = ?", (f"https://x/{pid}/f.pdf", pid))
    pdf = make_pdf(4)

    def get_bytes(url):
        if "/2/" in url:
            raise urllib.error.HTTPError(url, 500, "err", {}, None)
        return pdf

    outcome = download.run(conn, tmp_path, get_bytes, download.DownloadConfig(workers=2), NullProgress())
    assert outcome == {"ok": 1, "error": 1}
    rows = {r["pid"]: dict(r) for r in conn.execute("SELECT * FROM pdf_files")}
    assert rows["1"]["pages"] == 4 and rows["1"]["error"] is None
    assert rows["2"]["error"] == "HTTP 500"
    assert [c["pid"] for c in store.pdf_candidates(conn)] == ["2"]


def test_run_fills_missing_document_pages(conn, tmp_path):
    add(conn, pid="1", extent=None)
    download.run(conn, tmp_path, lambda url: make_pdf(5), download.DownloadConfig(workers=1), NullProgress())
    assert store.get_document(conn, "1")["pages"] == 5
