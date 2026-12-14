import sqlite3

import pytest

import harvest
import store
from ifage_common import sourcedb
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
    assert dict(conn.execute("SELECT id, reason FROM rejects").fetchall()) == {"2": "no_pdf"}
    state = store.harvest_state(conn, harvest.DEFAULT_COLLECTION)
    assert (state["pages"], state["total"]) == (2, 3)
    assert state["finished_at"]


def test_empty_page_ends_the_run(conn):
    pages = {None: tind_page([marc_xml("1")], total=5, search_id="s1"), "s1": tind_page([], total=5)}
    assert run(conn, pages)["kept"] == 1
    assert store.harvest_state(conn, harvest.DEFAULT_COLLECTION)["finished_at"]


def test_raw_records_are_stripped_of_staff_fields(conn):
    run(conn, two_pages())
    payloads = [r["payload"] for r in sourcedb.raw_records(conn, "marcxml")]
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


def test_old_shape_is_migrated(tmp_path):
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE raw_records (recid TEXT NOT NULL, source TEXT NOT NULL CHECK (source IN "
        "('oai_marcxml', 'tind_files_json')), payload TEXT NOT NULL, datestamp TEXT, fetched_at TEXT NOT NULL, "
        "PRIMARY KEY (recid, source));"
        "CREATE TABLE rejects (recid TEXT PRIMARY KEY, reason TEXT NOT NULL, datestamp TEXT, rejected_at TEXT NOT NULL);"
        "CREATE TABLE harvest_log (set_spec TEXT PRIMARY KEY, complete_size INTEGER, pages INTEGER NOT NULL, token TEXT,"
        " started_at TEXT NOT NULL, finished_at TEXT);"
        "CREATE INDEX rejects_reason ON rejects(reason);"
        "INSERT INTO raw_records VALUES ('1', 'oai_marcxml', '<record/>', NULL, 'now');"
        "INSERT INTO rejects VALUES ('1', 'no_pdf', NULL, 'now');"
        "INSERT INTO harvest_log VALUES ('DNLBooks', 3, 2, NULL, 'now', 'now');"
    )
    old.commit()
    old.close()
    with pytest.raises(sourcedb.OutdatedSchema):
        store.connect(path)
    assert store.migrate(path) == {"raw_records": (1, 1), "rejects": (1, 1), "harvest_log": (1, 1)}
    conn = store.connect(path)
    assert [tuple(r) for r in conn.execute("SELECT id, source FROM raw_records")] == [("1", "marcxml")]
    assert store.harvest_state(conn, "DNLBooks")["total"] == 3


def test_summary_has_counts_only(conn):
    run(conn, two_pages())
    summary = store.summary(conn)
    assert summary["documents"] == 2
    assert summary["born_digital"] == 2
    assert summary["size_hint_bytes"] == 2 * 1409408
    assert summary["rejects"] == {"no_pdf": 1}
    assert summary["coverage"]["title"] == 2


def test_each_pdf_link_is_a_download_candidate_named_recid_n(conn):
    run(conn, two_pages())
    rows = [tuple(r) for r in conn.execute("SELECT id, record_id, pdf_url FROM download_candidates ORDER BY sort_key")]
    assert rows[0] == ("1-1", "1", "https://patrinum.ch/record/1/files/a.pdf")
    assert len(rows) == 2


def test_views_join_files_to_their_record(conn):
    run(conn, two_pages())
    sourcedb.upsert_pdf_file(conn, "1-1", "1", "now", sha256="abc", pages=3)
    sourcedb.upsert_pdf_file(conn, "1-2", "1", "now", sha256="abc", pages=3)
    rows = [tuple(r) for r in conn.execute("SELECT id, language, kind, recid FROM ocr_documents")]
    assert rows == [("1-1", "fre", "Brochures", "1")]
    labels = conn.execute("SELECT id, kind, language, title IS NOT NULL, year IS NOT NULL FROM label_documents ORDER BY id")
    assert [tuple(r) for r in labels] == [("1-1", "Brochures", "fre", 1, 1), ("1-2", "Brochures", "fre", 1, 1)]
    meta = conn.execute("SELECT id, institution, sha256 FROM split_metadata ORDER BY id")
    assert [tuple(r) for r in meta] == [("1-1", None, "abc"), ("1-2", None, "abc")]
    assert conn.execute("SELECT pdf_status FROM browse_documents WHERE id = '1'").fetchone()[0] == "ok"


def test_prune_and_reject_drop_links(conn):
    run(conn, two_pages())
    run(conn, {None: tind_page([marc_xml("1")], total=1, search_id=None)})
    assert [r[0] for r in conn.execute("SELECT DISTINCT recid FROM pdf_links")] == ["1"]
