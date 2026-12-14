import json
import sqlite3

from ifage_common import sourcedb

SCHEMA = """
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
CREATE INDEX IF NOT EXISTS documents_language ON documents(language);
CREATE INDEX IF NOT EXISTS documents_license ON documents(license);
"""

VIEWS = [
    """CREATE VIEW download_candidates AS
  SELECT record_id AS id, record_id, pdf_url, language, publisher, commercial, record_id AS sort_key FROM documents""",
    """CREATE VIEW ocr_documents AS
  SELECT v.id, d.pdf_url, d.language, 'book' AS kind, d.record_id
  FROM pdf_documents v JOIN documents d ON d.record_id = v.record_id""",
    """CREATE VIEW label_documents AS
  SELECT p.id, 'book' AS kind, d.language, d.title, d.subtitle, d.authors, d.year
  FROM pdf_files p JOIN documents d ON d.record_id = p.record_id WHERE p.error IS NULL""",
    """CREATE VIEW split_metadata AS
  SELECT p.id, d.publisher, NULL AS institution, d.series, d.year, p.sha256
  FROM pdf_files p JOIN documents d ON d.record_id = p.record_id WHERE p.error IS NULL""",
    """CREATE VIEW browse_documents AS
  SELECT d.record_id AS id, 'book' AS kind, 'book' AS kind_label, d.title, d.subtitle, d.authors, d.author_count,
         d.language, d.year, d.publisher, json_array(d.publisher) AS groups, d.pages, d.pdf_url, d.license,
         CASE WHEN f.id IS NULL THEN NULL WHEN f.error IS NULL THEN 'ok' ELSE 'error' END AS pdf_status,
         NULL AS is_article, NULL AS has_marc, d.record_id AS sort_key
  FROM documents d LEFT JOIN pdf_files f ON f.id = d.record_id""",
]

PORTS = [
    sourcedb.Port("raw_records", "SELECT record_id, 'marc_json', marc_json, shard, NULL, fetched_at FROM raw_records_old",
                  lambda cols: "marc_json" in cols),
    sourcedb.Port("rejects", "SELECT record_id, reason, NULL, rejected_at FROM rejects_old",
                  lambda cols: "record_id" in cols),
    sourcedb.Port("harvest_log", "SELECT shard, NULL, rows, kept, NULL, NULL, NULL, finished_at FROM harvest_log_old",
                  lambda cols: "shard" in cols),
    sourcedb.Port("pdf_files", "SELECT record_id, record_id, NULL, sha256, size, pages, NULL, error, downloaded_at "
                               "FROM pdf_files_old", lambda cols: "id" not in cols),
]

DOCUMENT_COLUMNS = (
    "record_id", "title", "subtitle", "author_statement", "authors", "author_count", "author_role", "date_raw", "year",
    "publisher", "language", "series", "extent", "pages", "license", "commercial", "pdf_url", "harvested_at",
)


now = sourcedb.now


def connect(path: str) -> sqlite3.Connection:
    return sourcedb.open_db(path, "doab", SCHEMA, VIEWS, check_same_thread=False)


def fix_documents(conn) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(documents)")}
    if columns and "author_role" not in columns:
        conn.execute("ALTER TABLE documents ADD COLUMN author_role TEXT")


def migrate(path: str, snapshot: bool = True) -> dict:
    return sourcedb.migrate(path, SCHEMA, VIEWS, PORTS, fix_documents, snapshot)


def upsert_document(conn, doc: dict, harvested_at: str) -> None:
    values = {**doc, "authors": json.dumps(doc["authors"], ensure_ascii=False), "harvested_at": harvested_at}
    updates = ", ".join(f"{c}=excluded.{c}" for c in DOCUMENT_COLUMNS[1:])
    conn.execute(
        f"INSERT INTO documents ({', '.join(DOCUMENT_COLUMNS)}) VALUES ({', '.join('?' * len(DOCUMENT_COLUMNS))}) "
        f"ON CONFLICT(record_id) DO UPDATE SET {updates}",
        [values[c] for c in DOCUMENT_COLUMNS],
    )
    sourcedb.clear_reject(conn, doc["record_id"])


def stats(conn) -> dict:
    group = lambda sql: [tuple(r) for r in conn.execute(sql)]
    return {
        **sourcedb.summary(conn),
        "commercial": conn.execute("SELECT COUNT(*) FROM documents WHERE commercial = 1").fetchone()[0],
        "licenses": group("SELECT license, COUNT(*) FROM documents GROUP BY license ORDER BY 2 DESC"),
        "languages": group("SELECT language, COUNT(*) FROM documents GROUP BY language ORDER BY 2 DESC LIMIT 10"),
    }
