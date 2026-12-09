import sqlite3

import pytest

import harvest
import store
from tests.fixtures import marc_xml, tind_page

NO_PDF = {"drop": ("856",)}


@pytest.fixture
def conn():
    connection = store.connect(":memory:")
    yield connection
    connection.close()


def fake_server(pages: dict):
    calls = []

    def get_bytes(url):
        calls.append(url)
        key = url.split("search_id=")[1] if "search_id=" in url else None
        return pages[key]

    get_bytes.calls = calls
    return get_bytes


def two_pages():
    return {
        None: tind_page([marc_xml("1"), marc_xml("2", **NO_PDF)], total=3, search_id="s1"),
        "s1": tind_page([marc_xml("3")], total=3, search_id="s1"),
    }


def run(conn, pages, **config):
    return harvest.run(conn, fake_server(pages), harvest.HarvestConfig(**config))


def test_run_pages_until_total_and_finishes(conn):
    server = fake_server(two_pages())
    outcome = harvest.run(conn, server, harvest.HarvestConfig())
    assert outcome == {"kept": 2, "no_pdf": 1, "pruned": 0}
    assert len(server.calls) == 2 and server.calls[1].endswith("search_id=s1")
    assert [r[0] for r in conn.execute("SELECT recid FROM documents ORDER BY recid")] == ["1", "3"]
    assert dict(conn.execute("SELECT recid, reason FROM rejects").fetchall()) == {"2": "no_pdf"}
    state = store.harvest_state(conn, harvest.DEFAULT_COLLECTION)
    assert (state["pages"], state["complete_size"]) == (2, 3)
    assert state["finished_at"]


def test_empty_page_ends_the_run(conn):
    pages = {None: tind_page([marc_xml("1")], total=5, search_id="s1"), "s1": tind_page([], total=5)}
    assert run(conn, pages)["kept"] == 1
    assert store.harvest_state(conn, harvest.DEFAULT_COLLECTION)["finished_at"]


def test_raw_records_are_stripped_of_staff_fields(conn):
    run(conn, two_pages())
    payloads = [r["payload"] for r in store.raw_records(conn)]
    assert len(payloads) == 3
    assert all("staff@example.org" not in p for p in payloads)


def test_complete_run_prunes_records_that_left_the_collection(conn):
    run(conn, two_pages())
    pages = {None: tind_page([marc_xml("1")], total=1, search_id=None)}
    assert run(conn, pages)["pruned"] == 2
    assert [r[0] for r in conn.execute("SELECT recid FROM documents")] == ["1"]
    assert conn.execute("SELECT COUNT(*) FROM rejects").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM raw_records").fetchone()[0] == 1


def test_partial_run_does_not_prune(conn):
    run(conn, two_pages())
    outcome = run(conn, {None: tind_page([marc_xml("1")], total=3, search_id="s1")}, max_pages=1)
    assert "pruned" not in outcome
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 2
    assert store.harvest_state(conn, harvest.DEFAULT_COLLECTION)["finished_at"] is None


def test_reparse_reapplies_filter(conn):
    run(conn, two_pages())
    conn.execute("DELETE FROM documents")
    assert harvest.reparse(conn) == {"kept": 2, "no_pdf": 1}
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 2


def test_old_oai_raw_source_is_migrated(tmp_path):
    path = str(tmp_path / "old.db")

    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE raw_records (recid TEXT NOT NULL, source TEXT NOT NULL CHECK (source IN "
        "('oai_marcxml', 'tind_files_json')), payload TEXT NOT NULL, datestamp TEXT, fetched_at TEXT NOT NULL, "
        "PRIMARY KEY (recid, source));"
        "INSERT INTO raw_records VALUES ('1', 'oai_marcxml', '<record/>', NULL, 'now');"
    )
    old.commit()
    old.close()
    conn = store.connect(path)
    assert [tuple(r) for r in conn.execute("SELECT recid, source FROM raw_records")] == [("1", "marcxml")]
    store.upsert_raw(conn, "2", "marcxml", "<record/>", None, "now")


def test_summary_has_counts_only(conn):
    run(conn, two_pages())
    summary = store.summary(conn)
    assert summary["documents"] == 2
    assert summary["born_digital"] == 2
    assert summary["size_hint_bytes"] == 2 * 1409408
    assert summary["rejects"] == {"no_pdf": 1}
    assert summary["coverage"]["title"] == 2


def test_ocr_view_lists_downloaded_pdfs_by_hash(conn):
    run(conn, two_pages())
    conn.execute(
        "INSERT INTO pdf_files (sha256, recid, file_name, downloaded_at) VALUES ('abc', '1', 'a.pdf', 'now')"
    )
    rows = [tuple(r) for r in conn.execute("SELECT id, language, kind, recid FROM ocr_documents")]
    assert rows == [("abc", "fre", "Brochures", "1")]
    labels = conn.execute("SELECT id, kind, language, title IS NOT NULL, year IS NOT NULL FROM label_documents")
    assert [tuple(r) for r in labels] == [("abc", "Brochures", "fre", 1, 1)]
    meta = conn.execute("SELECT id, institution, year IS NOT NULL FROM split_metadata")
    assert [tuple(r) for r in meta] == [("abc", None, 1)]
