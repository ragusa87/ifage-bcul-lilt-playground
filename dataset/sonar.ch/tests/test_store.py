import json
import sqlite3

import pytest

import sonar_api
import store
from tests.fixtures import MARCXML, metadata


@pytest.fixture
def conn():
    connection = store.connect(":memory:")
    yield connection
    connection.close()


def add(conn, marc=False, **changes):
    meta = metadata(**changes)
    doc, _ = sonar_api.parse_document(meta)
    store.upsert_document(conn, doc, "2026-12-08T00:00:00+00:00")
    store.upsert_raw(conn, doc["pid"], "sonar_json", json.dumps(meta), "2026-12-08T00:00:00+00:00")
    if marc:
        store.upsert_raw(conn, doc["pid"], "swisscovery_marcxml", MARCXML, "2026-12-08T00:00:00+00:00")
    return doc


def test_schema_tables(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {"documents", "raw_records", "harvest_log", "pdf_files"}
    columns = [r[1] for r in conn.execute("PRAGMA table_info(documents)")]
    assert tuple(columns) == store.DOCUMENT_COLUMNS


def test_connect_adds_missing_columns(tmp_path):
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE documents (pid TEXT PRIMARY KEY)")
    old.close()
    connection = store.connect(path)
    columns = {r[1] for r in connection.execute("PRAGMA table_info(documents)")}
    connection.close()
    assert set(store.DOCUMENT_COLUMNS) <= columns


def test_label_documents_view(conn):
    doc = add(conn)
    rows = [tuple(r) for r in conn.execute("SELECT id, kind, language, title, authors, year FROM label_documents")]
    assert rows == [(doc["pid"], doc["kind_label"], doc["language"], doc["title"], json.dumps(doc["authors"]), doc["year"])]


def test_split_metadata_view(conn):
    doc = add(conn)
    row = conn.execute("SELECT id, publisher, institution, series, year FROM split_metadata").fetchone()
    assert row["id"] == doc["pid"] and row["year"] == doc["year"]
    assert row["institution"] == (doc["organisations"][0] if doc["organisations"] else None)


def test_upsert_is_idempotent(conn):
    add(conn)
    add(conn, title=[{"mainTitle": [{"value": "Autre"}]}])
    assert store.count(conn, store.Filters()) == 1
    assert store.get_document(conn, "1001")["title"] == "Autre"
    assert conn.execute("SELECT COUNT(*) FROM raw_records").fetchone()[0] == 1
    assert json.loads(store.get_document(conn, "1001")["authors"]) == ["Jeanne Dupont"]


def test_raw_source_is_checked(conn):
    add(conn)
    with pytest.raises(Exception):
        store.upsert_raw(conn, "1001", "other", "x", "now")


def test_filters(conn):
    add(conn, pid="1", marc=True)
    add(conn, pid="2", language=[{"value": "ger"}], provisionActivity=[{"startDate": "1999"}])
    add(conn, pid="3", documentType="coar:c_6501", organisation=[{"code": "hevs"}])
    assert store.count(conn, store.Filters(language="ger")) == 1
    assert store.count(conn, store.Filters(kind="coar:c_db06")) == 2
    assert store.count(conn, store.Filters(organisation="hevs")) == 1
    assert store.count(conn, store.Filters(year_from=2000)) == 2
    assert store.count(conn, store.Filters(year_to=2000)) == 1
    assert store.count(conn, store.Filters(has_marc=True)) == 1
    assert store.count(conn, store.Filters(has_marc=False)) == 2
    assert store.count(conn, store.Filters(article=True)) == 1
    assert store.count(conn, store.Filters(article=False, language="fre")) == 1
    assert store.count(conn, store.Filters(q="Dupont")) == 3
    assert store.count(conn, store.Filters(q="2")) == 1


def test_aggregates(conn):
    add(conn, pid="1")
    add(conn, pid="2", organisation=[{"code": "unifr"}, {"code": "hevs"}])
    add(conn, pid="3", documentType="coar:c_6501", extent=None)
    f = store.Filters()
    assert store.kind_counts(conn, f) == [("coar:c_db06", "doctoral thesis", 2), ("coar:c_6501", "journal article", 1)]
    assert store.organisation_counts(conn, f) == [("unifr", 3), ("hevs", 1)]
    assert store.group_counts(conn, f, "year") == [(2026, 3)]
    assert store.column_values(conn, f, "pages") == [212, 212]


def test_histogram():
    assert store.histogram([0, 1, 1, 2, 7], [0, 1, 2, 5]) == [("0", 1), ("1", 2), ("2-4", 1), ("5+", 1)]


def test_field_coverage(conn):
    add(conn, pid="1", marc=True)
    add(conn, pid="2", subtitle=None, extent=None, title=[{"mainTitle": [{"value": "T"}]}])
    rows = {r["field"]: r for r in store.field_coverage(conn, store.Filters())}
    assert rows["title"]["pct"] == 100.0
    assert rows["subtitle"]["count"] == 1 and rows["subtitle"]["pct"] == 50.0
    assert rows["pages"]["count"] == 1
    assert rows["marc"]["count"] == 1
    assert rows["MARC 245$b"]["base"] == 1 and rows["MARC 245$b"]["pct"] == 100.0
    assert rows["MARC 260"]["pct"] == 0.0
    empty = {r["field"]: r for r in store.field_coverage(conn, store.Filters(language="ita"))}
    assert empty["title"]["base"] == 0 and empty["MARC 264"]["pct"] == 0.0


def test_missing_marc_and_pages(conn):
    add(conn, pid="1", extent=None)
    add(conn, pid="2", marc=True)
    add(conn, pid="3", identifiedBy=[])
    assert store.missing_marc(conn) == [("1", "991000000000005501")]
    store.set_pages_if_missing(conn, "1", 99)
    store.set_pages_if_missing(conn, "2", 99)
    assert store.get_document(conn, "1")["pages"] == 99
    assert store.get_document(conn, "2")["pages"] == 212


def test_harvest_log(conn):
    store.log_slice(conn, "kind=x", "document_type=x", 10, 8, {"restricted": 2}, finished=False)
    assert not store.finished_slice(conn, "kind=x", 10)
    store.log_slice(conn, "kind=x", "document_type=x", 10, 8, {"restricted": 2}, finished=True)
    assert store.finished_slice(conn, "kind=x", 10)
    assert not store.finished_slice(conn, "kind=x", 11)
    assert json.loads(store.harvest_summary(conn)[0]["skipped"]) == {"restricted": 2}


def test_list_documents_paginates(conn):
    for pid in range(1, 6):
        add(conn, pid=str(pid), marc=pid == 5)
    rows = store.list_documents(conn, store.Filters(), page=1, per_page=2)
    assert [r["pid"] for r in rows] == ["5", "4"]
    assert rows[0]["has_marc"] == 1
    assert [r["pid"] for r in store.list_documents(conn, store.Filters(), page=3, per_page=2)] == ["1"]


def test_pdf_candidates_skip_downloaded_but_retry_errors(conn):
    for pid in ("1", "2", "3"):
        add(conn, pid=pid)
    store.upsert_pdf_file(conn, "1", 10, "abc", 3, None, "now")
    store.upsert_pdf_file(conn, "2", None, None, None, "HTTP 404", "now")
    assert [c["pid"] for c in store.pdf_candidates(conn)] == ["2", "3"]
    assert set(store.pdf_candidates(conn)[0]) == {"pid", "kind", "pdf_url"}


def test_fill_pages_from_pdfs_only_when_missing(conn):
    add(conn, pid="1", extent=None)
    add(conn, pid="2")
    add(conn, pid="3", extent=None)
    add(conn, pid="4", extent=None)
    store.upsert_pdf_file(conn, "1", 10, "a", 7, None, "now")
    store.upsert_pdf_file(conn, "2", 10, "b", 7, None, "now")
    store.upsert_pdf_file(conn, "3", None, None, None, "HTTP 404", "now")
    assert store.fill_pages_from_pdfs(conn) == 1
    pages = {pid: store.get_document(conn, pid)["pages"] for pid in "1234"}
    assert pages == {"1": 7, "2": 212, "3": None, "4": None}
