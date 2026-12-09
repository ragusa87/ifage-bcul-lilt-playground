import pytest

import harvest
import store
from tests.fixtures import marc_xml, oai_error, oai_page

NOT_DLN = {"drop": ("983",)}


@pytest.fixture
def conn():
    connection = store.connect(":memory:")
    yield connection
    connection.close()


def fake_server(pages: dict):
    calls = []

    def get_bytes(url):
        calls.append(url)
        key = url.split("resumptionToken=")[1] if "resumptionToken=" in url else None
        return pages[key]

    get_bytes.calls = calls
    return get_bytes


def two_pages():
    return {
        None: oai_page([("1", marc_xml("1"), False), ("2", marc_xml("2", **NOT_DLN), False)], token="t1", size=3),
        "t1": oai_page([("3", None, True)], token="", size=3),
    }


def test_run_keeps_rejects_and_finishes(conn):
    outcome = harvest.run(conn, fake_server(two_pages()), harvest.HarvestConfig())
    assert outcome == {"kept": 1, "not_dln": 1, "deleted": 1}
    assert [r[0] for r in conn.execute("SELECT recid FROM documents")] == ["1"]
    assert dict(conn.execute("SELECT recid, reason FROM rejects").fetchall()) == {"2": "not_dln", "3": "deleted"}
    state = store.harvest_state(conn, harvest.DEFAULT_SET)
    assert (state["pages"], state["complete_size"], state["token"]) == (2, 3, None)
    assert state["finished_at"]


def test_raw_records_are_stripped_of_staff_fields(conn):
    harvest.run(conn, fake_server(two_pages()), harvest.HarvestConfig())
    payloads = [r["payload"] for r in store.raw_records(conn)]
    assert len(payloads) == 2
    assert all("staff@example.org" not in p for p in payloads)


def test_resume_from_saved_token(conn):
    server = fake_server(two_pages())
    harvest.run(conn, server, harvest.HarvestConfig(max_pages=1))
    harvest.run(conn, server, harvest.HarvestConfig())
    assert server.calls[1].endswith("resumptionToken=t1")
    assert store.harvest_state(conn, harvest.DEFAULT_SET)["finished_at"]


def test_expired_token_restarts(conn):
    pages = two_pages()
    harvest.run(conn, fake_server(pages), harvest.HarvestConfig(max_pages=1))
    pages["t1"] = oai_error("badResumptionToken")
    pages["t2"] = oai_page([], token="", size=3)
    pages[None] = oai_page([("1", marc_xml("1"), False)], token="t2", size=3)
    server = fake_server(pages)
    harvest.run(conn, server, harvest.HarvestConfig())
    assert server.calls[0].endswith("resumptionToken=t1")
    assert "set=" in server.calls[1]


def test_deleted_record_removes_kept_document(conn):
    harvest.run(conn, fake_server({None: oai_page([("1", marc_xml("1"), False)])}), harvest.HarvestConfig())
    harvest.run(conn, fake_server({None: oai_page([("1", None, True)])}), harvest.HarvestConfig(restart=True))
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM raw_records").fetchone()[0] == 0


def test_reparse_reapplies_filter(conn):
    harvest.run(conn, fake_server(two_pages()), harvest.HarvestConfig())
    conn.execute("DELETE FROM documents")
    assert harvest.reparse(conn) == {"kept": 1, "not_dln": 1}
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1


def test_summary_has_counts_only(conn):
    harvest.run(conn, fake_server(two_pages()), harvest.HarvestConfig())
    summary = store.summary(conn)
    assert summary["documents"] == 1
    assert summary["born_digital"] == 1
    assert summary["size_hint_bytes"] == 1409408
    assert summary["rejects"] == {"not_dln": 1, "deleted": 1}
    assert summary["coverage"]["title"] == 1


def test_ocr_view_lists_downloaded_pdfs_by_hash(conn):
    harvest.run(conn, fake_server(two_pages()), harvest.HarvestConfig())
    conn.execute(
        "INSERT INTO pdf_files (sha256, recid, file_name, downloaded_at) VALUES ('abc', '1', 'a.pdf', 'now')"
    )
    rows = [tuple(r) for r in conn.execute("SELECT id, language, kind, recid FROM ocr_documents")]
    assert rows == [("abc", "fre", "Brochures", "1")]
    labels = conn.execute("SELECT id, kind, language, title IS NOT NULL, year IS NOT NULL FROM label_documents")
    assert [tuple(r) for r in labels] == [("abc", "Brochures", "fre", 1, 1)]
    meta = conn.execute("SELECT id, institution, year IS NOT NULL FROM split_metadata")
    assert [tuple(r) for r in meta] == [("abc", None, 1)]
