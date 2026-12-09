import json
import sqlite3
from datetime import UTC, datetime

RAW_SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_records (
  recid      TEXT NOT NULL,
  source     TEXT NOT NULL CHECK (source IN ('marcxml', 'tind_files_json')),
  payload    TEXT NOT NULL,
  datestamp  TEXT,
  fetched_at TEXT NOT NULL,
  PRIMARY KEY (recid, source)
);
"""

SCHEMA = RAW_SCHEMA + """
CREATE TABLE IF NOT EXISTS documents (
  recid            TEXT PRIMARY KEY,
  record_type      TEXT,
  content_type     TEXT,
  born_digital     INTEGER NOT NULL,
  title            TEXT,
  subtitle         TEXT,
  author_statement TEXT,
  authors          TEXT,
  author_count     INTEGER,
  date_raw         TEXT,
  year             INTEGER,
  year_source      TEXT,
  publisher        TEXT,
  place            TEXT,
  language         TEXT,
  isbn             TEXT,
  series           TEXT,
  series_number    TEXT,
  extent           TEXT,
  pages            INTEGER,
  pdf_url          TEXT NOT NULL,
  file_uuid        TEXT,
  size_hint        INTEGER,
  pdf_count        INTEGER NOT NULL,
  marc_datestamp   TEXT,
  harvested_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rejects (
  recid       TEXT PRIMARY KEY,
  reason      TEXT NOT NULL,
  datestamp   TEXT,
  rejected_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS record_files (
  recid     TEXT NOT NULL REFERENCES documents(recid),
  name      TEXT NOT NULL,
  format    TEXT,
  checksum  TEXT,
  size      INTEGER,
  listed_at TEXT NOT NULL,
  PRIMARY KEY (recid, name)
);
CREATE TABLE IF NOT EXISTS pdf_files (
  sha256        TEXT PRIMARY KEY,
  recid         TEXT NOT NULL REFERENCES documents(recid),
  file_name     TEXT NOT NULL,
  size          INTEGER,
  pages         INTEGER,
  checksum_ok   INTEGER,
  error         TEXT,
  downloaded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS harvest_log (
  set_spec      TEXT PRIMARY KEY,
  complete_size INTEGER,
  pages         INTEGER NOT NULL,
  token         TEXT,
  started_at    TEXT NOT NULL,
  finished_at   TEXT
);
CREATE VIEW IF NOT EXISTS ocr_documents AS
  SELECT p.sha256 AS id, d.pdf_url, d.language, d.content_type AS kind, d.recid
  FROM pdf_files p JOIN documents d ON d.recid = p.recid
  WHERE p.error IS NULL;
CREATE VIEW IF NOT EXISTS label_documents AS
  SELECT p.sha256 AS id, d.content_type AS kind, d.language, d.title, d.subtitle, d.authors, d.year
  FROM pdf_files p JOIN documents d ON d.recid = p.recid
  WHERE p.error IS NULL;
CREATE VIEW IF NOT EXISTS split_metadata AS
  SELECT p.sha256 AS id, d.publisher, NULL AS institution, d.series, d.year
  FROM pdf_files p JOIN documents d ON d.recid = p.recid
  WHERE p.error IS NULL;
CREATE INDEX IF NOT EXISTS documents_year ON documents(year);
CREATE INDEX IF NOT EXISTS rejects_reason ON rejects(reason);
"""

DOCUMENT_COLUMNS = (
    "recid", "record_type", "content_type", "born_digital", "title", "subtitle", "author_statement",
    "authors", "author_count", "date_raw", "year", "year_source", "publisher", "place", "language", "isbn",
    "series", "series_number", "extent", "pages", "pdf_url", "file_uuid", "size_hint", "pdf_count",
    "marc_datestamp", "harvested_at",
)
JSON_COLUMNS = {"authors", "isbn"}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    migrate_raw_source(conn)
    conn.executescript(SCHEMA)
    return conn


def migrate_raw_source(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'raw_records'").fetchone()
    if not row or "'oai_marcxml'" not in row[0]:
        return
    conn.executescript(
        "ALTER TABLE raw_records RENAME TO raw_records_old;"
        + RAW_SCHEMA
        + "INSERT INTO raw_records SELECT recid, "
        "CASE source WHEN 'oai_marcxml' THEN 'marcxml' ELSE source END, payload, datestamp, fetched_at "
        "FROM raw_records_old; DROP TABLE raw_records_old;"
    )


def upsert_document(conn: sqlite3.Connection, doc: dict, harvested_at: str) -> None:
    values = {**doc, "harvested_at": harvested_at}
    row = [json.dumps(values[c], ensure_ascii=False) if c in JSON_COLUMNS else values[c] for c in DOCUMENT_COLUMNS]
    updates = ", ".join(f"{c}=excluded.{c}" for c in DOCUMENT_COLUMNS[1:])
    conn.execute(
        f"INSERT INTO documents ({', '.join(DOCUMENT_COLUMNS)}) VALUES ({', '.join('?' * len(row))}) "
        f"ON CONFLICT(recid) DO UPDATE SET {updates}",
        row,
    )
    conn.execute("DELETE FROM rejects WHERE recid = ?", (doc["recid"],))


def reject(conn: sqlite3.Connection, recid: str, reason: str, datestamp: str | None, rejected_at: str) -> None:
    conn.execute("DELETE FROM documents WHERE recid = ?", (recid,))
    conn.execute(
        "INSERT INTO rejects (recid, reason, datestamp, rejected_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(recid) DO UPDATE SET reason=excluded.reason, datestamp=excluded.datestamp, "
        "rejected_at=excluded.rejected_at",
        (recid, reason, datestamp, rejected_at),
    )


def upsert_raw(conn, recid: str, source: str, payload: str, datestamp: str | None, fetched_at: str) -> None:
    conn.execute(
        "INSERT INTO raw_records (recid, source, payload, datestamp, fetched_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(recid, source) DO UPDATE SET payload=excluded.payload, datestamp=excluded.datestamp, "
        "fetched_at=excluded.fetched_at",
        (recid, source, payload, datestamp, fetched_at),
    )


def delete_raw(conn, recid: str) -> None:
    conn.execute("DELETE FROM raw_records WHERE recid = ?", (recid,))


def raw_records(conn, source: str = "marcxml"):
    return conn.execute("SELECT recid, payload, datestamp FROM raw_records WHERE source = ? ORDER BY recid", (source,))


def harvest_state(conn, set_spec: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM harvest_log WHERE set_spec = ?", (set_spec,)).fetchone()


def start_harvest(conn, set_spec: str) -> None:
    conn.execute(
        "INSERT INTO harvest_log (set_spec, pages, started_at) VALUES (?, 0, ?) "
        "ON CONFLICT(set_spec) DO UPDATE SET complete_size=NULL, pages=0, token=NULL, "
        "started_at=excluded.started_at, finished_at=NULL",
        (set_spec, now()),
    )


def save_progress(conn, collection: str, total: int | None, complete: bool) -> None:
    conn.execute(
        "UPDATE harvest_log SET pages = pages + 1, complete_size = COALESCE(?, complete_size), "
        "finished_at = CASE WHEN ? THEN ? END WHERE set_spec = ?",
        (total, complete, now(), collection),
    )


def prune(conn, keep: set[str]) -> int:
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS keep_ids (recid TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM keep_ids")
    conn.executemany("INSERT INTO keep_ids VALUES (?)", ((r,) for r in keep))
    dropped = conn.execute(
        "SELECT COUNT(*) FROM (SELECT recid FROM documents UNION SELECT recid FROM rejects "
        "UNION SELECT recid FROM raw_records) WHERE recid NOT IN (SELECT recid FROM keep_ids)"
    ).fetchone()[0]
    for table in ("documents", "rejects", "raw_records"):
        conn.execute(f"DELETE FROM {table} WHERE recid NOT IN (SELECT recid FROM keep_ids)")
    return dropped


def summary(conn) -> dict:
    one = lambda sql: conn.execute(sql).fetchone()[0]
    return {
        "documents": one("SELECT COUNT(*) FROM documents"),
        "born_digital": one("SELECT COALESCE(SUM(born_digital), 0) FROM documents"),
        "size_hint_bytes": one("SELECT COALESCE(SUM(size_hint), 0) FROM documents"),
        "multi_pdf": one("SELECT COUNT(*) FROM documents WHERE pdf_count > 1"),
        "rejects": dict(conn.execute("SELECT reason, COUNT(*) FROM rejects GROUP BY reason ORDER BY 2 DESC").fetchall()),
        "coverage": dict(
            zip(
                ("title", "subtitle", "author", "year", "year_from_008", "publisher", "language", "pages", "series"),
                conn.execute(
                    "SELECT COUNT(title), COUNT(subtitle), SUM(author_count > 0), COUNT(year), "
                    "SUM(year_source = '008'), COUNT(publisher), COUNT(language), COUNT(pages), COUNT(series) "
                    "FROM documents"
                ).fetchone(),
            )
        ),
    }
