import json
import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

TABLES = {
    "raw_records": """CREATE TABLE raw_records (
  id         TEXT NOT NULL,
  source     TEXT NOT NULL,
  payload    TEXT NOT NULL,
  batch      TEXT,
  datestamp  TEXT,
  fetched_at TEXT NOT NULL,
  PRIMARY KEY (id, source)
)""",
    "rejects": """CREATE TABLE rejects (
  id          TEXT PRIMARY KEY,
  reason      TEXT NOT NULL,
  datestamp   TEXT,
  rejected_at TEXT NOT NULL
)""",
    "harvest_log": """CREATE TABLE harvest_log (
  batch       TEXT PRIMARY KEY,
  query       TEXT,
  total       INTEGER,
  kept        INTEGER,
  pages       INTEGER,
  skipped     TEXT,
  started_at  TEXT,
  finished_at TEXT
)""",
    "pdf_files": """CREATE TABLE pdf_files (
  id            TEXT PRIMARY KEY,
  record_id     TEXT NOT NULL,
  file_name     TEXT,
  sha256        TEXT,
  size          INTEGER,
  pages         INTEGER,
  checksum_ok   INTEGER,
  error         TEXT,
  downloaded_at TEXT NOT NULL
)""",
}
COLUMNS = {
    "raw_records": ("id", "source", "payload", "batch", "datestamp", "fetched_at"),
    "rejects": ("id", "reason", "datestamp", "rejected_at"),
    "harvest_log": ("batch", "query", "total", "kept", "pages", "skipped", "started_at", "finished_at"),
    "pdf_files": ("id", "record_id", "file_name", "sha256", "size", "pages", "checksum_ok", "error", "downloaded_at"),
}
INDEXES = (
    "CREATE INDEX IF NOT EXISTS pdf_files_sha256 ON pdf_files(sha256)",
    "CREATE INDEX IF NOT EXISTS pdf_files_record_id ON pdf_files(record_id)",
    "CREATE INDEX IF NOT EXISTS rejects_reason ON rejects(reason)",
)
PDF_DOCUMENTS = """CREATE VIEW pdf_documents AS
  SELECT p.id, p.record_id, p.sha256 FROM pdf_files p
  WHERE p.error IS NULL AND p.id = (SELECT MIN(q.id) FROM pdf_files q WHERE q.sha256 = p.sha256 AND q.error IS NULL)"""
VIEW_NAME = re.compile(r"CREATE\s+VIEW\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)", re.IGNORECASE)


class OutdatedSchema(RuntimeError):
    pass


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Port:
    table: str
    select: str
    applies: Callable[[set[str]], bool]


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def columns_of(conn: sqlite3.Connection, table: str) -> tuple[str, ...]:
    return tuple(r[1] for r in conn.execute(f"PRAGMA table_info({table})"))


def outdated_tables(conn: sqlite3.Connection) -> list[str]:
    return [t for t, cols in COLUMNS.items() if columns_of(conn, t) and columns_of(conn, t) != cols]


def is_empty(conn: sqlite3.Connection) -> bool:
    return not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchone()


def view_names(sql: str) -> list[str]:
    return VIEW_NAME.findall(sql)


def statements(sql: str) -> list[str]:
    return [s.strip() for s in sql.split(";") if s.strip()]


def create_shared(conn: sqlite3.Connection) -> None:
    for table, ddl in TABLES.items():
        if not columns_of(conn, table):
            conn.execute(ddl)
    for ddl in INDEXES:
        conn.execute(ddl)


def create_views(conn: sqlite3.Connection, views: Iterable[str]) -> None:
    for ddl in (PDF_DOCUMENTS, *views):
        name = view_names(ddl)[0]
        conn.execute(f"DROP VIEW IF EXISTS {name}")
        conn.execute(ddl)


def open_db(path: str | Path, source: str, schema: str, views: Iterable[str], check_same_thread: bool = True):
    conn = sqlite3.connect(path, check_same_thread=check_same_thread, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    if is_empty(conn):
        for ddl in statements(schema):
            conn.execute(ddl)
        create_shared(conn)
        create_views(conn, views)
        conn.commit()
    elif outdated := outdated_tables(conn):
        conn.close()
        raise OutdatedSchema(f"{path}: old shape for {', '.join(outdated)}; run `just {source} migrate`")
    elif any(not columns_of(conn, t) for t in TABLES):
        create_shared(conn)
        conn.commit()
    return conn


def snapshot_path(path: Path) -> Path:
    candidate = path.with_name(f"{path.stem}-pre-migrate.db")
    n = 1
    while candidate.exists():
        n += 1
        candidate = path.with_name(f"{path.stem}-pre-migrate-{n}.db")
    return candidate


def count(conn, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def migrate(
    path: str | Path,
    schema: str,
    views: list[str],
    ports: list[Port],
    fix_documents: Callable[[sqlite3.Connection], None] = lambda conn: None,
    snapshot: bool = True,
) -> dict[str, tuple[int, int]]:
    path = Path(path)
    conn = sqlite3.connect(path, isolation_level=None, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        if snapshot and outdated_tables(conn):
            conn.execute("VACUUM INTO ?", (str(snapshot_path(path)),))
        conn.execute("BEGIN IMMEDIATE")
        try:
            report = _port(conn, schema, views, ports, fix_documents)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        if report:
            conn.execute("VACUUM")
        return report
    finally:
        conn.close()


def _port(conn, schema, views, ports, fix_documents) -> dict[str, tuple[int, int]]:
    saved = conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'view'").fetchall()
    for row in saved:
        conn.execute(f"DROP VIEW {row['name']}")
    tables = [s for s in statements(schema) if s.upper().startswith("CREATE TABLE")]
    for ddl in tables:
        conn.execute(ddl)
    fix_documents(conn)
    for ddl in statements(schema):
        if ddl not in tables:
            conn.execute(ddl)
    report = {}
    for table in COLUMNS:
        existing = set(columns_of(conn, table))
        if not existing or tuple(columns_of(conn, table)) == COLUMNS[table]:
            continue
        port = next((p for p in ports if p.table == table and p.applies(existing)), None)
        if port is None:
            raise MigrationError(f"no port for {table} with columns {sorted(existing)}")
        before = count(conn, table)
        conn.execute(f"ALTER TABLE {table} RENAME TO {table}_old")
        for index in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = ? "
                                  "AND sql IS NOT NULL", (f"{table}_old",)).fetchall():
            conn.execute(f"DROP INDEX {index['name']}")
        conn.execute(TABLES[table])
        conn.execute(f"INSERT INTO {table} ({', '.join(COLUMNS[table])}) {port.select}")
        conn.execute(f"DROP TABLE {table}_old")
        after = count(conn, table)
        if after != before:
            raise MigrationError(f"{table}: {before} rows before, {after} after")
        report[table] = (before, after)
    create_shared(conn)
    own = {name for ddl in (PDF_DOCUMENTS, *views) for name in view_names(ddl)}
    create_views(conn, views)
    for row in saved:
        if row["name"] not in own and row["sql"]:
            conn.execute(row["sql"])
    return report


def upsert_raw(conn, id: str, source: str, payload: str, fetched_at: str, batch: str | None = None,
               datestamp: str | None = None) -> None:
    conn.execute(
        "INSERT INTO raw_records (id, source, payload, batch, datestamp, fetched_at) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(id, source) DO UPDATE SET payload=excluded.payload, batch=excluded.batch, "
        "datestamp=excluded.datestamp, fetched_at=excluded.fetched_at",
        (id, source, payload, batch, datestamp, fetched_at),
    )


def raw_records(conn, source: str):
    return conn.execute("SELECT id, payload, datestamp, fetched_at FROM raw_records WHERE source = ? ORDER BY id",
                        (source,))


def get_raw(conn, id: str) -> dict[str, str]:
    return {r[0]: r[1] for r in conn.execute("SELECT source, payload FROM raw_records WHERE id = ?", (id,))}


def reject(conn, id: str, reason: str, datestamp: str | None = None, rejected_at: str | None = None) -> None:
    conn.execute(
        "INSERT INTO rejects (id, reason, datestamp, rejected_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET reason=excluded.reason, datestamp=excluded.datestamp, "
        "rejected_at=excluded.rejected_at",
        (id, reason, datestamp, rejected_at or now()),
    )


def clear_reject(conn, id: str) -> None:
    conn.execute("DELETE FROM rejects WHERE id = ?", (id,))


def start_batch(conn, batch: str, query: str | None = None) -> None:
    conn.execute(
        "INSERT INTO harvest_log (batch, query, pages, started_at) VALUES (?, ?, 0, ?) "
        "ON CONFLICT(batch) DO UPDATE SET query=COALESCE(excluded.query, query), total=NULL, kept=NULL, pages=0, "
        "skipped=NULL, started_at=excluded.started_at, finished_at=NULL",
        (batch, query, now()),
    )


def log_batch(conn, batch: str, *, query: str | None = None, total: int | None = None, kept: int | None = None,
              pages: int | None = None, skipped: dict | None = None, finished: bool = True) -> None:
    conn.execute(
        "INSERT INTO harvest_log (batch, query, total, kept, pages, skipped, started_at, finished_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(batch) DO UPDATE SET query=COALESCE(excluded.query, query), "
        "total=COALESCE(excluded.total, total), kept=COALESCE(excluded.kept, kept), "
        "pages=COALESCE(excluded.pages, pages), skipped=COALESCE(excluded.skipped, skipped), "
        "started_at=COALESCE(started_at, excluded.started_at), finished_at=excluded.finished_at",
        (batch, query, total, kept, pages, json.dumps(skipped, sort_keys=True) if skipped is not None else None,
         now(), now() if finished else None),
    )


def finished_batches(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT batch FROM harvest_log WHERE finished_at IS NOT NULL")}


def finished_batch(conn, batch: str, total: int | None = None) -> bool:
    row = conn.execute("SELECT total, finished_at FROM harvest_log WHERE batch = ?", (batch,)).fetchone()
    return bool(row and row[1] and (total is None or row[0] == total))


def harvest_log(conn) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM harvest_log ORDER BY batch").fetchall()


def upsert_pdf_file(conn, id: str, record_id: str, downloaded_at: str, *, sha256=None, size=None, pages=None,
                    error=None, file_name=None, checksum_ok=None) -> None:
    conn.execute(
        "INSERT INTO pdf_files (id, record_id, file_name, sha256, size, pages, checksum_ok, error, downloaded_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET record_id=excluded.record_id, file_name=excluded.file_name, "
        "sha256=excluded.sha256, size=excluded.size, pages=excluded.pages, checksum_ok=excluded.checksum_ok, "
        "error=excluded.error, downloaded_at=excluded.downloaded_at",
        (id, record_id, file_name, sha256, size, pages, checksum_ok, error, downloaded_at),
    )


def done_ids(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM pdf_files WHERE error IS NULL")}


def failed_ids(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM pdf_files WHERE error IS NOT NULL")}


def top_errors(conn, limit: int = 10) -> list[tuple[str, int]]:
    return [tuple(r) for r in conn.execute(
        "SELECT error, COUNT(*) n FROM pdf_files WHERE error IS NOT NULL GROUP BY error ORDER BY n DESC LIMIT ?",
        (limit,))]


def summary(conn, documents_table: str = "documents") -> dict:
    one = lambda sql: conn.execute(sql).fetchone()[0]
    return {
        "documents": one(f"SELECT COUNT(*) FROM {documents_table}"),
        "rejects": dict(conn.execute("SELECT reason, COUNT(*) FROM rejects GROUP BY reason ORDER BY 2 DESC").fetchall()),
        "raw_records": dict(conn.execute("SELECT source, COUNT(*) FROM raw_records GROUP BY source").fetchall()),
        "batches": one("SELECT COUNT(*) FROM harvest_log"),
        "batches_finished": one("SELECT COUNT(*) FROM harvest_log WHERE finished_at IS NOT NULL"),
        "pdfs_ok": one("SELECT COUNT(*) FROM pdf_files WHERE error IS NULL"),
        "pdfs_unique": one("SELECT COUNT(*) FROM pdf_documents"),
        "pdfs_error": one("SELECT COUNT(*) FROM pdf_files WHERE error IS NOT NULL"),
        "pdf_bytes": one("SELECT COALESCE(SUM(size), 0) FROM pdf_files WHERE error IS NULL"),
    }
