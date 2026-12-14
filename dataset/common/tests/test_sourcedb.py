import sqlite3

import pytest

from ifage_common import sourcedb
from ifage_common.sourcedb import Port

SCHEMA = "CREATE TABLE IF NOT EXISTS documents (pid TEXT PRIMARY KEY, title TEXT)"
VIEWS = ["CREATE VIEW label_documents AS SELECT p.id, d.title FROM pdf_documents p JOIN documents d ON d.pid = p.record_id"]
PORTS = [
    Port("pdf_files", "SELECT pid, pid, NULL, sha256, size, pages, NULL, error, downloaded_at FROM pdf_files_old",
         lambda cols: "pid" in cols),
    Port("raw_records", "SELECT pid, source, payload, NULL, NULL, fetched_at FROM raw_records_old",
         lambda cols: "pid" in cols),
]


def old_db(path):
    conn = sqlite3.connect(path)
    conn.executescript("""
CREATE TABLE documents (pid TEXT PRIMARY KEY, title TEXT);
CREATE TABLE raw_records (pid TEXT, source TEXT CHECK (source IN ('a')), payload TEXT, fetched_at TEXT,
  PRIMARY KEY (pid, source));
CREATE TABLE pdf_files (pid TEXT PRIMARY KEY, size INTEGER, sha256 TEXT, pages INTEGER, error TEXT,
  downloaded_at TEXT NOT NULL);
CREATE INDEX pdf_files_sha256 ON pdf_files(sha256);
CREATE VIEW label_documents AS SELECT pid AS id, title FROM documents;
CREATE VIEW label_first AS SELECT id FROM label_documents;
INSERT INTO documents VALUES ('1', 't1'), ('2', 't2'), ('3', 't3');
INSERT INTO raw_records VALUES ('1', 'a', '{}', 'x'), ('2', 'a', '{}', 'x');
INSERT INTO pdf_files VALUES ('1', 10, 'h1', 1, NULL, 'x'), ('2', 10, 'h1', 1, NULL, 'x'),
  ('3', NULL, NULL, NULL, 'HTTP 404', 'x');
""")
    conn.commit()
    conn.close()
    return path


def test_open_db_refuses_old_shape_without_touching_it(tmp_path):
    path = old_db(tmp_path / "s.db")
    with pytest.raises(sourcedb.OutdatedSchema, match="just src migrate"):
        sourcedb.open_db(path, "src", SCHEMA, VIEWS)
    conn = sqlite3.connect(path)
    assert sourcedb.columns_of(conn, "pdf_files")[0] == "pid"
    assert not sourcedb.columns_of(conn, "rejects")


def test_open_db_creates_fresh_db(tmp_path):
    conn = sourcedb.open_db(tmp_path / "new.db", "src", SCHEMA, VIEWS)
    assert sourcedb.columns_of(conn, "pdf_files") == sourcedb.COLUMNS["pdf_files"]
    assert conn.execute("SELECT COUNT(*) FROM label_documents").fetchone()[0] == 0


def test_migrate_ports_rows_keeps_foreign_views_and_dedups(tmp_path):
    path = old_db(tmp_path / "s.db")
    report = sourcedb.migrate(path, SCHEMA, VIEWS, PORTS)
    assert report == {"pdf_files": (3, 3), "raw_records": (2, 2)}
    assert (tmp_path / "s-pre-migrate.db").exists()
    conn = sourcedb.open_db(path, "src", SCHEMA, VIEWS)
    assert [r[0] for r in conn.execute("SELECT id FROM pdf_documents")] == ["1"]
    assert conn.execute("SELECT COUNT(*) FROM label_first").fetchone()[0] == 1
    assert conn.execute("SELECT record_id FROM pdf_files WHERE id = '3'").fetchone()[0] == "3"
    sourcedb.upsert_raw(conn, "3", "b", "{}", "x")
    assert sourcedb.summary(conn)["raw_records"] == {"a": 2, "b": 1}


def test_migrate_twice_changes_nothing(tmp_path):
    path = old_db(tmp_path / "s.db")
    sourcedb.migrate(path, SCHEMA, VIEWS, PORTS)
    assert sourcedb.migrate(path, SCHEMA, VIEWS, PORTS) == {}
    assert not (tmp_path / "s-pre-migrate-2.db").exists()


def test_migrate_rolls_back_on_failure(tmp_path):
    path = old_db(tmp_path / "s.db")
    broken = [PORTS[0], Port("raw_records", "SELECT pid, source, payload, NULL, NULL, fetched_at FROM raw_records_old "
                                            "WHERE pid = '1'", lambda cols: "pid" in cols)]
    with pytest.raises(sourcedb.MigrationError, match="raw_records: 2 rows before, 1 after"):
        sourcedb.migrate(path, SCHEMA, VIEWS, broken, snapshot=False)
    conn = sqlite3.connect(path)
    assert sourcedb.columns_of(conn, "pdf_files")[0] == "pid"
    assert conn.execute("SELECT COUNT(*) FROM label_first").fetchone()[0] == 3


def test_migrate_without_port_fails(tmp_path):
    path = old_db(tmp_path / "s.db")
    with pytest.raises(sourcedb.MigrationError, match="no port for pdf_files"):
        sourcedb.migrate(path, SCHEMA, VIEWS, PORTS[1:], snapshot=False)


def test_bookkeeping_helpers(tmp_path):
    conn = sourcedb.open_db(tmp_path / "new.db", "src", SCHEMA, VIEWS)
    sourcedb.reject(conn, "9", "no_pdf")
    sourcedb.clear_reject(conn, "9")
    sourcedb.reject(conn, "8", "no_title")
    sourcedb.start_batch(conn, "kind=a", "q")
    assert not sourcedb.finished_batch(conn, "kind=a")
    sourcedb.log_batch(conn, "kind=a", total=5, kept=4, skipped={"x": 1})
    assert sourcedb.finished_batch(conn, "kind=a", 5)
    assert not sourcedb.finished_batch(conn, "kind=a", 6)
    sourcedb.log_batch(conn, "kind=b", total=1, finished=False)
    assert sourcedb.finished_batches(conn) == {"kind=a"}
    sourcedb.upsert_pdf_file(conn, "1-1", "1", "x", sha256="h", size=3, pages=1)
    sourcedb.upsert_pdf_file(conn, "1-2", "1", "x", error="HTTP 500")
    assert sourcedb.done_ids(conn) == {"1-1"}
    assert sourcedb.failed_ids(conn) == {"1-2"}
    assert sourcedb.top_errors(conn) == [("HTTP 500", 1)]
    summary = sourcedb.summary(conn)
    assert summary["rejects"] == {"no_title": 1}
    assert (summary["pdfs_ok"], summary["pdfs_error"], summary["pdf_bytes"]) == (1, 1, 3)
