import json
import sqlite3

from ifage_common import sourcedb

from swisscovery import COVERAGE_FIELDS, field_presence

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  pid            TEXT PRIMARY KEY,
  kind           TEXT NOT NULL,
  kind_label     TEXT NOT NULL,
  is_article     INTEGER NOT NULL,
  title          TEXT,
  subtitle       TEXT,
  authors        TEXT,
  author_count   INTEGER,
  language       TEXT,
  languages      TEXT,
  year           INTEGER,
  date_raw       TEXT,
  publisher      TEXT,
  place          TEXT,
  series         TEXT,
  series_number  TEXT,
  extent         TEXT,
  pages          INTEGER,
  organisations  TEXT,
  license        TEXT,
  pdf_key        TEXT NOT NULL,
  pdf_url        TEXT NOT NULL,
  thumbnail_url  TEXT,
  swisscovery_id TEXT,
  harvested_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS documents_kind ON documents(kind);
CREATE INDEX IF NOT EXISTS documents_language ON documents(language);
CREATE INDEX IF NOT EXISTS documents_year ON documents(year);
"""

VIEWS = [
    """CREATE VIEW download_candidates AS
  SELECT pid AS id, pid AS record_id, pdf_url, kind, language, CAST(pid AS INTEGER) AS sort_key FROM documents""",
    """CREATE VIEW ocr_documents AS
  SELECT v.id, d.pdf_url, d.language, d.kind, d.pid AS record_id
  FROM pdf_documents v JOIN documents d ON d.pid = v.record_id""",
    """CREATE VIEW label_documents AS
  SELECT pid AS id, kind_label AS kind, language, title, subtitle, authors, year FROM documents""",
    """CREATE VIEW split_metadata AS
  SELECT d.pid AS id, d.publisher, json_extract(d.organisations, '$[0]') AS institution, d.series, d.year, f.sha256
  FROM documents d LEFT JOIN pdf_files f ON f.id = d.pid AND f.error IS NULL""",
    """CREATE VIEW browse_documents AS
  SELECT d.pid AS id, d.kind, d.kind_label, d.title, d.subtitle, d.authors, d.author_count, d.language, d.year,
         d.publisher, COALESCE(d.organisations, '[]') AS groups, d.pages, d.pdf_url, d.license,
         CASE WHEN f.id IS NULL THEN NULL WHEN f.error IS NULL THEN 'ok' ELSE 'error' END AS pdf_status,
         d.is_article,
         EXISTS (SELECT 1 FROM raw_records r WHERE r.id = d.pid AND r.source = 'swisscovery_marcxml') AS has_marc,
         CAST(d.pid AS INTEGER) AS sort_key
  FROM documents d LEFT JOIN pdf_files f ON f.id = d.pid""",
]

PORTS = [
    sourcedb.Port("raw_records", "SELECT pid, source, payload, NULL, NULL, fetched_at FROM raw_records_old",
                  lambda cols: "pid" in cols),
    sourcedb.Port("harvest_log", "SELECT slice, query, total, kept, NULL, skipped, NULL, finished_at FROM harvest_log_old",
                  lambda cols: "slice" in cols),
    sourcedb.Port("pdf_files", "SELECT pid, pid, NULL, sha256, size, pages, NULL, error, downloaded_at FROM pdf_files_old",
                  lambda cols: "pid" in cols),
]

DOCUMENT_COLUMNS = (
    "pid", "kind", "kind_label", "is_article", "title", "subtitle", "authors", "author_count",
    "language", "languages", "year", "date_raw", "publisher", "place", "series", "series_number", "extent", "pages",
    "organisations", "license", "pdf_key", "pdf_url", "thumbnail_url", "swisscovery_id", "harvested_at",
)
JSON_COLUMNS = {"authors", "languages", "organisations"}
HAS_MARC = "EXISTS (SELECT 1 FROM raw_records r WHERE r.id = documents.pid AND r.source = 'swisscovery_marcxml')"


now = sourcedb.now


def connect(path: str) -> sqlite3.Connection:
    return sourcedb.open_db(path, "sonar", SCHEMA, VIEWS, check_same_thread=False)


def add_missing_columns(conn: sqlite3.Connection) -> None:
    existing = {r[1] for r in conn.execute("PRAGMA table_info(documents)")}
    for column in DOCUMENT_COLUMNS:
        if existing and column not in existing:
            conn.execute(f"ALTER TABLE documents ADD COLUMN {column} TEXT")


def migrate(path: str, snapshot: bool = True) -> dict:
    return sourcedb.migrate(path, SCHEMA, VIEWS, PORTS, add_missing_columns, snapshot)


def upsert_document(conn: sqlite3.Connection, doc: dict, harvested_at: str) -> None:
    values = {**doc, "harvested_at": harvested_at}
    row = [json.dumps(values[c], ensure_ascii=False) if c in JSON_COLUMNS else values[c] for c in DOCUMENT_COLUMNS]
    updates = ", ".join(f"{c}=excluded.{c}" for c in DOCUMENT_COLUMNS[1:])
    conn.execute(
        f"INSERT INTO documents ({', '.join(DOCUMENT_COLUMNS)}) VALUES ({', '.join('?' * len(row))}) "
        f"ON CONFLICT(pid) DO UPDATE SET {updates}",
        row,
    )
    sourcedb.clear_reject(conn, doc["pid"])


def set_pages_if_missing(conn: sqlite3.Connection, pid: str, pages: int | None) -> None:
    if pages:
        conn.execute("UPDATE documents SET pages = ? WHERE pid = ? AND pages IS NULL", (pages, pid))


def fill_pages_from_pdfs(conn) -> int:
    cursor = conn.execute(
        "UPDATE documents SET pages = (SELECT f.pages FROM pdf_files f WHERE f.id = documents.pid) "
        "WHERE pages IS NULL AND EXISTS (SELECT 1 FROM pdf_files f WHERE f.id = documents.pid "
        "AND f.error IS NULL AND f.pages > 0)"
    )
    return cursor.rowcount


def missing_marc(conn) -> list[tuple[str, str]]:
    return [
        (r["pid"], r["swisscovery_id"])
        for r in conn.execute(
            f"SELECT pid, swisscovery_id FROM documents WHERE swisscovery_id IS NOT NULL AND NOT {HAS_MARC} ORDER BY pid"
        )
    ]


def get_document(conn, pid: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM documents WHERE pid = ?", (pid,)).fetchone()


def marc_coverage(conn) -> dict[str, int]:
    tally = dict.fromkeys(COVERAGE_FIELDS, 0)
    for (payload,) in conn.execute("SELECT payload FROM raw_records WHERE source = 'swisscovery_marcxml'"):
        for spec, present in field_presence(payload).items():
            tally[spec] += present
    return tally


def stats(conn) -> dict:
    group = lambda sql: [tuple(r) for r in conn.execute(sql)]
    return {
        **sourcedb.summary(conn),
        "kinds": group("SELECT kind_label, COUNT(*) FROM documents GROUP BY kind_label ORDER BY 2 DESC"),
        "languages": group("SELECT language, COUNT(*) FROM documents GROUP BY language ORDER BY 2 DESC LIMIT 10"),
        "marc_coverage": marc_coverage(conn),
    }
