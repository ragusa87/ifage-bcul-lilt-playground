import urllib.error

import pymupdf
import pytest

from ifage_common import download as engine
from ifage_common.progress import NullProgress

import download
import store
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


def test_run_stores_results_and_skips_done(conn, tmp_path):
    for pid in ("1", "2"):
        add(conn, pid=pid)
        conn.execute("UPDATE documents SET pdf_url = ? WHERE pid = ?", (f"https://x/{pid}/f.pdf", pid))
    pdf = make_pdf(4)

    def get_bytes(url):
        if "/2/" in url:
            raise urllib.error.HTTPError(url, 500, "err", {}, None)
        return pdf

    config = engine.DownloadConfig(workers=2, caps=download.caps(None))
    outcome = engine.run(conn, tmp_path, download.fetch(get_bytes), config, NullProgress())
    assert outcome == {"ok": 1, "error": 1}
    rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM pdf_files")}
    assert rows["1"]["pages"] == 4 and rows["1"]["error"] is None and rows["1"]["record_id"] == "1"
    assert rows["2"]["error"] == "HTTP 500"
    assert (tmp_path / "1.pdf").exists()
    assert [c["id"] for c in engine.candidates(conn, {}, retry=False)] == []
    assert [c["id"] for c in engine.candidates(conn, {}, retry=True)] == ["2"]


def test_per_kind_cap_and_pages_filled(conn, tmp_path):
    add(conn, pid="1", extent=None)
    add(conn, pid="2", extent=None)
    add(conn, pid="3", documentType="coar:c_6501", extent=None)
    config = engine.DownloadConfig(workers=1, caps=download.caps(1))
    assert engine.run(conn, tmp_path, download.fetch(lambda url: make_pdf(5)), config, NullProgress()) == {"ok": 2}
    download.after(conn)
    assert sorted(engine.downloaded_by(conn, "kind").values()) == [1, 1]
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE pages = 5").fetchone()[0] == 2
