import sqlite3

import pytest

from ifage_common import sourcedb

import store

OLD = """
CREATE TABLE raw_records (record_id TEXT PRIMARY KEY, marc_json TEXT NOT NULL, shard TEXT NOT NULL, fetched_at TEXT NOT NULL);
CREATE TABLE documents (record_id TEXT PRIMARY KEY, title TEXT NOT NULL, subtitle TEXT, author_statement TEXT,
  authors TEXT NOT NULL, author_count INTEGER NOT NULL, date_raw TEXT, year INTEGER, publisher TEXT, language TEXT,
  series TEXT, extent TEXT, pages INTEGER, license TEXT, commercial INTEGER NOT NULL, pdf_url TEXT NOT NULL,
  harvested_at TEXT NOT NULL);
CREATE TABLE rejects (record_id TEXT PRIMARY KEY, reason TEXT NOT NULL, rejected_at TEXT NOT NULL);
CREATE TABLE pdf_files (record_id TEXT PRIMARY KEY, sha256 TEXT, size INTEGER, pages INTEGER, error TEXT,
  downloaded_at TEXT NOT NULL);
CREATE TABLE harvest_log (shard TEXT PRIMARY KEY, rows INTEGER NOT NULL, kept INTEGER NOT NULL, finished_at TEXT NOT NULL);
CREATE INDEX pdf_files_sha256 ON pdf_files(sha256);
CREATE VIEW pdf_documents AS SELECT p.sha256 AS id, MIN(d.record_id) AS record_id
  FROM pdf_files p JOIN documents d ON d.record_id = p.record_id WHERE p.error IS NULL GROUP BY p.sha256;
CREATE VIEW label_documents AS SELECT v.id, 'book' AS kind, d.language, d.title, d.subtitle, d.authors, d.year
  FROM pdf_documents v JOIN documents d ON d.record_id = v.record_id;
CREATE VIEW label_first AS SELECT id FROM label_documents;
INSERT INTO documents VALUES ('r1', 't', NULL, NULL, '[]', 0, NULL, 2000, 'P', 'fre', NULL, NULL, 1, 'CC BY', 1, 'u', 'x'),
  ('r2', 't', NULL, NULL, '[]', 0, NULL, 2000, 'P', 'fre', NULL, NULL, 1, 'CC BY', 1, 'u', 'x');
INSERT INTO raw_records VALUES ('r1', '{}', 's0', 'x'), ('r2', '{}', 's0', 'x');
INSERT INTO rejects VALUES ('r9', 'missing_title_or_pdf', 'x');
INSERT INTO pdf_files VALUES ('r1', 'h', 1, 1, NULL, 'x'), ('r2', 'h', 1, 1, NULL, 'x');
INSERT INTO harvest_log VALUES ('s0', 3, 2, 'x');
"""


def test_migrate_ports_the_old_doab_shape(tmp_path):
    path = tmp_path / "doab.db"
    raw = sqlite3.connect(path)
    raw.executescript(OLD)
    raw.close()
    with pytest.raises(sourcedb.OutdatedSchema):
        store.connect(str(path))
    report = store.migrate(str(path))
    assert report == {"raw_records": (2, 2), "rejects": (1, 1), "harvest_log": (1, 1), "pdf_files": (2, 2)}
    conn = store.connect(str(path))
    assert conn.execute("SELECT id, source, batch FROM raw_records WHERE id = 'r1'").fetchone()[:] == ("r1", "marc_json", "s0")
    assert sourcedb.finished_batches(conn) == {"s0"}
    assert [r[0] for r in conn.execute("SELECT id FROM ocr_documents")] == ["r1"]
    assert conn.execute("SELECT COUNT(*) FROM label_first").fetchone()[0] == 2
    assert "author_role" in sourcedb.columns_of(conn, "documents")
    assert store.stats(conn)["pdfs_unique"] == 1
