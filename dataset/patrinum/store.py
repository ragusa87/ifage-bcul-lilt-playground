import json
import sqlite3

from ifage_common import sourcedb

SCHEMA = """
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
CREATE TABLE IF NOT EXISTS record_files (
  recid     TEXT NOT NULL REFERENCES documents(recid),
  name      TEXT NOT NULL,
  format    TEXT,
  checksum  TEXT,
  size      INTEGER,
  listed_at TEXT NOT NULL,
  PRIMARY KEY (recid, name)
);
CREATE TABLE IF NOT EXISTS pdf_links (
  recid      TEXT NOT NULL,
  n          INTEGER NOT NULL,
  url        TEXT NOT NULL,
  uuid       TEXT,
  size_hint  INTEGER,
  PRIMARY KEY (recid, n)
);
CREATE INDEX IF NOT EXISTS documents_year ON documents(year);
"""

FILE_ID = "l.recid || '-' || l.n"
VIEWS = [
    f"""CREATE VIEW download_candidates AS
  SELECT {FILE_ID} AS id, l.recid AS record_id, l.url AS pdf_url, d.language, d.born_digital, l.size_hint,
         CAST(l.recid AS INTEGER) * 1000 + l.n AS sort_key
  FROM pdf_links l JOIN documents d ON d.recid = l.recid""",
    """CREATE VIEW ocr_documents AS
  SELECT v.id, d.pdf_url, d.language, d.content_type AS kind, d.recid
  FROM pdf_documents v JOIN documents d ON d.recid = v.record_id""",
    """CREATE VIEW label_documents AS
  SELECT p.id, d.content_type AS kind, d.language, d.title, d.subtitle, d.authors, d.year
  FROM pdf_files p JOIN documents d ON d.recid = p.record_id WHERE p.error IS NULL""",
    """CREATE VIEW split_metadata AS
  SELECT p.id, d.publisher, NULL AS institution, d.series, d.year, p.sha256
  FROM pdf_files p JOIN documents d ON d.recid = p.record_id WHERE p.error IS NULL""",
    """CREATE VIEW browse_documents AS
  SELECT d.recid AS id, d.content_type AS kind, d.content_type AS kind_label, d.title, d.subtitle, d.authors,
         d.author_count, d.language, d.year, d.publisher, json_array(d.publisher) AS groups, d.pages, d.pdf_url,
         NULL AS license,
         (SELECT CASE WHEN COUNT(*) = 0 THEN NULL WHEN SUM(f.error IS NULL) > 0 THEN 'ok' ELSE 'error' END
          FROM pdf_files f WHERE f.record_id = d.recid) AS pdf_status,
         NULL AS is_article, NULL AS has_marc, CAST(d.recid AS INTEGER) AS sort_key
  FROM documents d""",
]

PORTS = [
    sourcedb.Port("raw_records", "SELECT recid, CASE source WHEN 'oai_marcxml' THEN 'marcxml' ELSE source END, payload, "
                                 "NULL, datestamp, fetched_at FROM raw_records_old", lambda cols: "recid" in cols),
    sourcedb.Port("rejects", "SELECT recid, reason, datestamp, rejected_at FROM rejects_old", lambda cols: "recid" in cols),
    sourcedb.Port("harvest_log", "SELECT set_spec, NULL, complete_size, NULL, pages, NULL, started_at, finished_at "
                                 "FROM harvest_log_old", lambda cols: "set_spec" in cols),
    sourcedb.Port("pdf_files", "SELECT sha256, recid, file_name, sha256, size, pages, checksum_ok, error, downloaded_at "
                               "FROM pdf_files_old", lambda cols: "recid" in cols),
]

DOCUMENT_COLUMNS = (
    "recid", "record_type", "content_type", "born_digital", "title", "subtitle", "author_statement",
    "authors", "author_count", "date_raw", "year", "year_source", "publisher", "place", "language", "isbn",
    "series", "series_number", "extent", "pages", "pdf_url", "file_uuid", "size_hint", "pdf_count",
    "marc_datestamp", "harvested_at",
)
JSON_COLUMNS = {"authors", "isbn"}


now = sourcedb.now


def connect(path: str) -> sqlite3.Connection:
    return sourcedb.open_db(path, "patrinum", SCHEMA, VIEWS, check_same_thread=False)


def migrate(path: str, snapshot: bool = True) -> dict:
    return sourcedb.migrate(path, SCHEMA, VIEWS, PORTS, snapshot=snapshot)


def upsert_document(conn: sqlite3.Connection, doc: dict, harvested_at: str) -> None:
    values = {**doc, "harvested_at": harvested_at}
    row = [json.dumps(values[c], ensure_ascii=False) if c in JSON_COLUMNS else values[c] for c in DOCUMENT_COLUMNS]
    updates = ", ".join(f"{c}=excluded.{c}" for c in DOCUMENT_COLUMNS[1:])
    conn.execute(
        f"INSERT INTO documents ({', '.join(DOCUMENT_COLUMNS)}) VALUES ({', '.join('?' * len(row))}) "
        f"ON CONFLICT(recid) DO UPDATE SET {updates}",
        row,
    )
    set_links(conn, doc["recid"], doc.get("links", []))
    sourcedb.clear_reject(conn, doc["recid"])


def set_links(conn, recid: str, links: list[dict]) -> None:
    conn.execute("DELETE FROM pdf_links WHERE recid = ?", (recid,))
    conn.executemany(
        "INSERT INTO pdf_links (recid, n, url, uuid, size_hint) VALUES (?, ?, ?, ?, ?)",
        [(recid, n, link["url"], link.get("uuid"), link.get("size")) for n, link in enumerate(links, 1)],
    )


def reject(conn: sqlite3.Connection, recid: str, reason: str, datestamp: str | None, rejected_at: str) -> None:
    conn.execute("DELETE FROM documents WHERE recid = ?", (recid,))
    conn.execute("DELETE FROM pdf_links WHERE recid = ?", (recid,))
    sourcedb.reject(conn, recid, reason, datestamp, rejected_at)


def harvest_state(conn, collection: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM harvest_log WHERE batch = ?", (collection,)).fetchone()


def save_progress(conn, collection: str, total: int | None, complete: bool) -> None:
    conn.execute(
        "UPDATE harvest_log SET pages = pages + 1, total = COALESCE(?, total), "
        "finished_at = CASE WHEN ? THEN ? END WHERE batch = ?",
        (total, complete, now(), collection),
    )


def prune(conn, keep: set[str]) -> int:
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS keep_ids (recid TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM keep_ids")
    conn.executemany("INSERT INTO keep_ids VALUES (?)", ((r,) for r in keep))
    dropped = conn.execute(
        "SELECT COUNT(*) FROM (SELECT recid AS id FROM documents UNION SELECT id FROM rejects "
        "UNION SELECT id FROM raw_records) WHERE id NOT IN (SELECT recid FROM keep_ids)"
    ).fetchone()[0]
    for table, column in (("documents", "recid"), ("pdf_links", "recid"), ("rejects", "id"), ("raw_records", "id")):
        conn.execute(f"DELETE FROM {table} WHERE {column} NOT IN (SELECT recid FROM keep_ids)")
    return dropped


def summary(conn) -> dict:
    one = lambda sql: conn.execute(sql).fetchone()[0]
    return {
        **sourcedb.summary(conn),
        "born_digital": one("SELECT COALESCE(SUM(born_digital), 0) FROM documents"),
        "size_hint_bytes": one("SELECT COALESCE(SUM(size_hint), 0) FROM documents"),
        "multi_pdf": one("SELECT COUNT(*) FROM documents WHERE pdf_count > 1"),
        "pdf_links": one("SELECT COUNT(*) FROM pdf_links"),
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
