import json
import sqlite3

import pytest

import sonar_api
import store
from ifage_common import browse, sourcedb
from ifage_common.browse import Filters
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
    sourcedb.upsert_raw(conn, doc["pid"], "sonar_json", json.dumps(meta), "2026-12-08T00:00:00+00:00")
    if marc:
        sourcedb.upsert_raw(conn, doc["pid"], "swisscovery_marcxml", MARCXML, "2026-12-08T00:00:00+00:00")
    return doc


def test_schema_tables(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {"documents", "raw_records", "harvest_log", "pdf_files", "rejects"}
    columns = [r[1] for r in conn.execute("PRAGMA table_info(documents)")]
    assert tuple(columns) == store.DOCUMENT_COLUMNS


def test_label_documents_view(conn):
    doc = add(conn)
    rows = [tuple(r) for r in conn.execute("SELECT id, kind, language, title, authors, year FROM label_documents")]
    assert rows == [(doc["pid"], doc["kind_label"], doc["language"], doc["title"], json.dumps(doc["authors"]), doc["year"])]


def test_split_metadata_view(conn):
    doc = add(conn)
    sourcedb.upsert_pdf_file(conn, doc["pid"], doc["pid"], "now", sha256="h", pages=1)
    row = conn.execute("SELECT id, publisher, institution, series, year, sha256 FROM split_metadata").fetchone()
    assert row["id"] == doc["pid"] and row["year"] == doc["year"] and row["sha256"] == "h"
    assert row["institution"] == (doc["organisations"][0] if doc["organisations"] else None)


def test_ocr_documents_keeps_one_id_per_pdf_and_the_kind_code(conn):
    for pid in ("1", "2", "3"):
        add(conn, pid=pid)
    for pid, sha in (("1", "h"), ("2", "h"), ("3", "k")):
        sourcedb.upsert_pdf_file(conn, pid, pid, "now", sha256=sha, pages=1)
    rows = [tuple(r) for r in conn.execute("SELECT id, kind FROM ocr_documents ORDER BY id")]
    assert rows == [("1", "coar:c_db06"), ("3", "coar:c_db06")]
    assert conn.execute("SELECT COUNT(*) FROM label_documents").fetchone()[0] == 3


def test_upsert_is_idempotent(conn):
    add(conn)
    add(conn, title=[{"mainTitle": [{"value": "Autre"}]}])
    assert browse.count(conn, Filters()) == 1
    assert store.get_document(conn, "1001")["title"] == "Autre"
    assert conn.execute("SELECT COUNT(*) FROM raw_records").fetchone()[0] == 1
    assert json.loads(store.get_document(conn, "1001")["authors"]) == ["Jeanne Dupont"]


def test_browse_view_supports_sonar_filters(conn):
    add(conn, pid="1", marc=True)
    add(conn, pid="2", language=[{"value": "ger"}], provisionActivity=[{"startDate": "1999"}])
    add(conn, pid="3", documentType="coar:c_6501", organisation=[{"code": "hevs"}])
    assert browse.count(conn, Filters(language="ger")) == 1
    assert browse.count(conn, Filters(kind="coar:c_db06")) == 2
    assert browse.count(conn, Filters(group="hevs")) == 1
    assert browse.count(conn, Filters(has_marc=True)) == 1
    assert browse.count(conn, Filters(article=True)) == 1
    assert browse.count(conn, Filters(q="Dupont")) == 3
    assert browse.kind_counts(conn, Filters())[0] == ("coar:c_db06", "doctoral thesis", 2)
    assert [r["id"] for r in browse.list_documents(conn, Filters(), 1, 2)] == ["3", "2"]
    assert browse.features(conn) == {"is_article", "has_marc"}


def test_missing_marc_and_pages(conn):
    add(conn, pid="1", extent=None)
    add(conn, pid="2", marc=True)
    add(conn, pid="3", identifiedBy=[])
    assert store.missing_marc(conn) == [("1", "991000000000005501")]
    store.set_pages_if_missing(conn, "1", 99)
    store.set_pages_if_missing(conn, "2", 99)
    assert store.get_document(conn, "1")["pages"] == 99
    assert store.get_document(conn, "2")["pages"] == 212


def test_fill_pages_from_pdfs_only_when_missing(conn):
    add(conn, pid="1", extent=None)
    add(conn, pid="2")
    add(conn, pid="3", extent=None)
    add(conn, pid="4", extent=None)
    sourcedb.upsert_pdf_file(conn, "1", "1", "now", size=10, sha256="a", pages=7)
    sourcedb.upsert_pdf_file(conn, "2", "2", "now", size=10, sha256="b", pages=7)
    sourcedb.upsert_pdf_file(conn, "3", "3", "now", error="HTTP 404")
    assert store.fill_pages_from_pdfs(conn) == 1
    pages = {pid: store.get_document(conn, pid)["pages"] for pid in "1234"}
    assert pages == {"1": 7, "2": 212, "3": None, "4": None}


def test_stats_include_marc_coverage(conn):
    add(conn, pid="1", marc=True)
    stats = store.stats(conn)
    assert stats["documents"] == 1 and stats["marc_coverage"]["245$b"] == 1


OLD = """
CREATE TABLE documents (pid TEXT PRIMARY KEY, kind TEXT NOT NULL, kind_label TEXT NOT NULL, is_article INTEGER NOT NULL,
  title TEXT, pdf_key TEXT NOT NULL, pdf_url TEXT NOT NULL, harvested_at TEXT NOT NULL);
CREATE TABLE raw_records (pid TEXT NOT NULL, source TEXT NOT NULL CHECK (source IN ('sonar_json', 'swisscovery_marcxml')),
  payload TEXT NOT NULL, fetched_at TEXT NOT NULL, PRIMARY KEY (pid, source));
CREATE TABLE pdf_files (pid TEXT PRIMARY KEY, size INTEGER, sha256 TEXT, pages INTEGER, error TEXT, downloaded_at TEXT NOT NULL);
CREATE TABLE harvest_log (slice TEXT PRIMARY KEY, query TEXT NOT NULL, total INTEGER NOT NULL, kept INTEGER NOT NULL,
  skipped TEXT NOT NULL, finished_at TEXT);
CREATE TABLE ocr_runs (source TEXT, id TEXT, status TEXT, PRIMARY KEY (source, id));
CREATE VIEW label_documents AS SELECT pid AS id, kind_label AS kind, title FROM documents;
CREATE VIEW label_first AS SELECT l.id FROM label_documents l;
INSERT INTO documents VALUES ('1', 'k', 'K', 0, 't', 'f', 'u', 'x'), ('2', 'k', 'K', 0, 't', 'f', 'u', 'x');
INSERT INTO raw_records VALUES ('1', 'sonar_json', '{}', 'x'), ('2', 'sonar_json', '{}', 'x');
INSERT INTO pdf_files VALUES ('1', 1, 'h', 1, NULL, 'x'), ('2', 1, 'h', 1, NULL, 'x');
INSERT INTO harvest_log VALUES ('kind=k', 'document_type=k', 2, 2, '{}', 'x');
INSERT INTO ocr_runs VALUES ('sonar', '1', 'done'), ('sonar', '2', 'done');
"""


def test_migrate_ports_the_old_sonar_shape(tmp_path):
    path = tmp_path / "sonar.db"
    raw = sqlite3.connect(path)
    raw.executescript(OLD)
    raw.close()
    with pytest.raises(sourcedb.OutdatedSchema):
        store.connect(str(path))
    assert store.migrate(str(path)) == {"raw_records": (2, 2), "harvest_log": (1, 1), "pdf_files": (2, 2)}
    conn = store.connect(str(path))
    assert set(store.DOCUMENT_COLUMNS) <= set(sourcedb.columns_of(conn, "documents"))
    assert sourcedb.finished_batch(conn, "kind=k", 2)
    assert conn.execute("SELECT COUNT(*) FROM label_first").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM ocr_runs").fetchone()[0] == 2
    assert [r[0] for r in conn.execute("SELECT id FROM ocr_documents")] == ["1"]
    assert store.migrate(str(path)) == {}
