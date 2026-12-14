import json
import sqlite3
from datetime import UTC, datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_records (
  record_id  TEXT PRIMARY KEY,
  marc_json  TEXT NOT NULL,
  shard      TEXT NOT NULL,
  fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
  record_id        TEXT PRIMARY KEY,
  title            TEXT NOT NULL,
  subtitle         TEXT,
  author_statement TEXT,
  authors          TEXT NOT NULL,
  author_count     INTEGER NOT NULL,
  author_role      TEXT,
  date_raw         TEXT,
  year             INTEGER,
  publisher        TEXT,
  language         TEXT,
  series           TEXT,
  extent           TEXT,
  pages            INTEGER,
  license          TEXT,
  commercial       INTEGER NOT NULL,
  pdf_url          TEXT NOT NULL,
  harvested_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rejects (
  record_id   TEXT PRIMARY KEY,
  reason      TEXT NOT NULL,
  rejected_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pdf_files (
  record_id     TEXT PRIMARY KEY REFERENCES documents(record_id),
  sha256        TEXT,
  size          INTEGER,
  pages         INTEGER,
  error         TEXT,
  downloaded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS harvest_log (
  shard       TEXT PRIMARY KEY,
  rows        INTEGER NOT NULL,
  kept        INTEGER NOT NULL,
  finished_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS documents_language ON documents(language);
CREATE INDEX IF NOT EXISTS documents_license ON documents(license);
CREATE INDEX IF NOT EXISTS pdf_files_sha256 ON pdf_files(sha256);
CREATE VIEW IF NOT EXISTS pdf_documents AS
  SELECT p.sha256 AS id, MIN(d.record_id) AS record_id
  FROM pdf_files p JOIN documents d ON d.record_id = p.record_id
  WHERE p.error IS NULL GROUP BY p.sha256;
CREATE VIEW IF NOT EXISTS ocr_documents AS
  SELECT v.id, d.pdf_url, d.language, 'book' AS kind, d.record_id
  FROM pdf_documents v JOIN documents d ON d.record_id = v.record_id;
CREATE VIEW IF NOT EXISTS label_documents AS
  SELECT v.id, 'book' AS kind, d.language, d.title, d.subtitle, d.authors, d.year
  FROM pdf_documents v JOIN documents d ON d.record_id = v.record_id;
CREATE VIEW IF NOT EXISTS split_metadata AS
  SELECT v.id, d.publisher, NULL AS institution, d.series, d.year
  FROM pdf_documents v JOIN documents d ON d.record_id = v.record_id;
"""

DOCUMENT_COLUMNS = (
    "record_id", "title", "subtitle", "author_statement", "authors", "author_count", "author_role", "date_raw", "year",
    "publisher", "language", "series", "extent", "pages", "license", "commercial", "pdf_url", "harvested_at",
)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    migrate(conn)
    return conn


def migrate(conn) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(documents)")}
    if "author_role" not in columns:
        conn.execute("ALTER TABLE documents ADD COLUMN author_role TEXT")


def upsert_document(conn, doc: dict, harvested_at: str) -> None:
    values = {**doc, "authors": json.dumps(doc["authors"], ensure_ascii=False), "harvested_at": harvested_at}
    updates = ", ".join(f"{c}=excluded.{c}" for c in DOCUMENT_COLUMNS[1:])
    conn.execute(
        f"INSERT INTO documents ({', '.join(DOCUMENT_COLUMNS)}) VALUES ({', '.join('?' * len(DOCUMENT_COLUMNS))}) "
        f"ON CONFLICT(record_id) DO UPDATE SET {updates}",
        [values[c] for c in DOCUMENT_COLUMNS],
    )
    conn.execute("DELETE FROM rejects WHERE record_id = ?", (doc["record_id"],))


def upsert_raw(conn, record_id: str, marc_json: str, shard: str, fetched_at: str) -> None:
    conn.execute(
        "INSERT INTO raw_records (record_id, marc_json, shard, fetched_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(record_id) DO UPDATE SET marc_json=excluded.marc_json, shard=excluded.shard, "
        "fetched_at=excluded.fetched_at",
        (record_id, marc_json, shard, fetched_at),
    )


def reject(conn, record_id: str, reason: str) -> None:
    conn.execute(
        "INSERT INTO rejects (record_id, reason, rejected_at) VALUES (?, ?, ?) "
        "ON CONFLICT(record_id) DO UPDATE SET reason=excluded.reason, rejected_at=excluded.rejected_at",
        (record_id, reason, now()),
    )


def log_shard(conn, shard: str, rows: int, kept: int) -> None:
    conn.execute(
        "INSERT INTO harvest_log (shard, rows, kept, finished_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(shard) DO UPDATE SET rows=excluded.rows, kept=excluded.kept, finished_at=excluded.finished_at",
        (shard, rows, kept, now()),
    )


def finished_shards(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT shard FROM harvest_log")}


def pdf_candidates(conn, commercial_only: bool, languages: list[str] | None) -> list[dict]:
    clauses = ["(f.record_id IS NULL OR f.error IS NOT NULL)"]
    params: list = []
    if commercial_only:
        clauses.append("d.commercial = 1")
    if languages:
        clauses.append(f"d.language IN ({', '.join('?' * len(languages))})")
        params.extend(languages)
    sql = (
        "SELECT d.record_id, d.language, d.publisher, d.pdf_url FROM documents d "
        "LEFT JOIN pdf_files f ON f.record_id = d.record_id "
        f"WHERE {' AND '.join(clauses)} ORDER BY d.record_id"
    )
    return [dict(r) for r in conn.execute(sql, params)]


def failed_downloads(conn) -> list[dict]:
    sql = (
        "SELECT d.record_id, d.language, d.publisher, d.pdf_url FROM pdf_files f "
        "JOIN documents d ON d.record_id = f.record_id WHERE f.error IS NOT NULL ORDER BY d.record_id"
    )
    return [dict(r) for r in conn.execute(sql)]


def downloaded_by(conn, column: str) -> dict[str, int]:
    if column not in DOCUMENT_COLUMNS:
        raise ValueError(f"unknown column {column}")
    sql = (
        f"SELECT d.{column}, COUNT(*) FROM pdf_files f JOIN documents d ON d.record_id = f.record_id "
        f"WHERE f.error IS NULL GROUP BY d.{column}"
    )
    return {r[0]: r[1] for r in conn.execute(sql)}


def upsert_pdf_file(conn, record_id: str, sha256, size, pages, error, downloaded_at: str) -> None:
    conn.execute(
        "INSERT INTO pdf_files (record_id, sha256, size, pages, error, downloaded_at) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(record_id) DO UPDATE SET sha256=excluded.sha256, size=excluded.size, pages=excluded.pages, "
        "error=excluded.error, downloaded_at=excluded.downloaded_at",
        (record_id, sha256, size, pages, error, downloaded_at),
    )


def stats(conn) -> dict:
    one = lambda sql: conn.execute(sql).fetchone()[0]
    group = lambda sql: [tuple(r) for r in conn.execute(sql)]
    return {
        "documents": one("SELECT COUNT(*) FROM documents"),
        "commercial": one("SELECT COUNT(*) FROM documents WHERE commercial = 1"),
        "rejects": group("SELECT reason, COUNT(*) FROM rejects GROUP BY reason ORDER BY 2 DESC"),
        "licenses": group("SELECT license, COUNT(*) FROM documents GROUP BY license ORDER BY 2 DESC"),
        "languages": group("SELECT language, COUNT(*) FROM documents GROUP BY language ORDER BY 2 DESC LIMIT 10"),
        "pdfs_ok": one("SELECT COUNT(*) FROM pdf_documents"),
        "pdfs_error": one("SELECT COUNT(*) FROM pdf_files WHERE error IS NOT NULL"),
        "pdf_bytes": one("SELECT COALESCE(SUM(size), 0) FROM pdf_files WHERE error IS NULL"),
    }
