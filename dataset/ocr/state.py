import re
import sqlite3
from datetime import UTC, datetime
from dataclasses import asdict, dataclass, fields

SCHEMA = """
CREATE TABLE IF NOT EXISTS ocr_runs (
  source TEXT NOT NULL, id TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('done','failed','skipped')),
  classification TEXT, mode TEXT, langs TEXT,
  pages INTEGER, pages_ocred INTEGER, chars_before INTEGER, chars_after INTEGER,
  duration_s REAL, cpu_s REAL, peak_rss_mb REAL,
  ocrmypdf_version TEXT, tesseract_version TEXT, args TEXT,
  output_path TEXT, output_sha256 TEXT, error TEXT,
  started_at TEXT, finished_at TEXT, pages_rotated INTEGER, rotated_pages TEXT,
  PRIMARY KEY (source, id)
);
CREATE TABLE IF NOT EXISTS objects (
  source TEXT NOT NULL, id TEXT NOT NULL, layer TEXT NOT NULL, kind TEXT NOT NULL,
  key TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
  generator TEXT, uploaded_at TEXT,
  PRIMARY KEY (source, id, layer, kind)
);
CREATE TABLE IF NOT EXISTS blacklist (
  source TEXT NOT NULL, id TEXT NOT NULL, reason TEXT NOT NULL, detail TEXT, added_at TEXT NOT NULL,
  PRIMARY KEY (source, id)
);
"""
FAILURE_REASONS = {4: "ocr_output_invalid", 15: "ocr_worker_crashed"}
ADDED_COLUMNS = {"ocr_runs": {"pages_rotated": "INTEGER", "rotated_pages": "TEXT"}}


@dataclass
class Run:
    source: str
    id: str
    status: str
    classification: str | None = None
    mode: str | None = None
    langs: str | None = None
    pages: int | None = None
    pages_ocred: int | None = None
    chars_before: int | None = None
    chars_after: int | None = None
    duration_s: float | None = None
    cpu_s: float | None = None
    peak_rss_mb: float | None = None
    ocrmypdf_version: str | None = None
    tesseract_version: str | None = None
    args: str | None = None
    output_path: str | None = None
    output_sha256: str | None = None
    error: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    pages_rotated: int | None = None
    rotated_pages: str | None = None


@dataclass
class StoredObject:
    source: str
    id: str
    layer: str
    kind: str
    key: str
    sha256: str
    size: int
    generator: str | None = None
    uploaded_at: str | None = None


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    for table, columns in ADDED_COLUMNS.items():
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, kind in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    conn.commit()


def runs_missing_rotation(conn: sqlite3.Connection, source: str, force: bool = False) -> list[tuple[str, str]]:
    missing = "" if force else " AND pages_rotated IS NULL"
    rows = conn.execute(
        f"SELECT id, output_path FROM ocr_runs WHERE source = ? AND status = 'done'{missing} ORDER BY id", (source,)
    )
    return rows.fetchall()


def record_rotation(conn: sqlite3.Connection, source: str, id: str, pages_rotated: int, rotated_pages: str) -> None:
    conn.execute(
        "UPDATE ocr_runs SET pages_rotated = ?, rotated_pages = ? WHERE source = ? AND id = ?",
        (pages_rotated, rotated_pages, source, id),
    )
    conn.commit()


def _upsert(conn: sqlite3.Connection, table: str, row) -> None:
    names = [f.name for f in fields(row)]
    conn.execute(
        f"INSERT OR REPLACE INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)})",
        list(asdict(row).values()),
    )
    conn.commit()


def record_run(conn: sqlite3.Connection, run: Run) -> None:
    _upsert(conn, "ocr_runs", run)


def record_object(conn: sqlite3.Connection, obj: StoredObject) -> None:
    _upsert(conn, "objects", obj)


def finished_ids(conn: sqlite3.Connection, source: str, include_skipped: bool, include_failed: bool = False) -> set[str]:
    statuses = ("done",) + (("skipped",) if include_skipped else ()) + (("failed",) if include_failed else ())
    rows = conn.execute(
        f"SELECT id FROM ocr_runs WHERE source = ? AND status IN ({', '.join('?' for _ in statuses)})",
        (source, *statuses),
    )
    return {r[0] for r in rows}


def failure_reason(error: str | None) -> str:
    match = re.search(r"exited with (\d+)", error or "")
    if match:
        return FAILURE_REASONS.get(int(match[1]), f"ocr_exit_{match[1]}")
    return "ocr_failed"


def failed_runs(conn: sqlite3.Connection, source: str) -> list[tuple[str, str | None]]:
    rows = conn.execute("SELECT id, error FROM ocr_runs WHERE source = ? AND status = 'failed' ORDER BY id", (source,))
    return rows.fetchall()


def blacklist(conn: sqlite3.Connection, source: str, entries: list[tuple[str, str, str | None]]) -> None:
    added_at = datetime.now(UTC).isoformat(timespec="seconds")
    conn.executemany(
        "INSERT OR REPLACE INTO blacklist (source, id, reason, detail, added_at) VALUES (?, ?, ?, ?, ?)",
        [(source, id, reason, detail, added_at) for id, reason, detail in entries],
    )
    conn.commit()


def blacklisted_ids(conn: sqlite3.Connection, source: str) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM blacklist WHERE source = ?", (source,))}


def unblacklist(conn: sqlite3.Connection, source: str, ids: list[str]) -> int:
    removed = conn.executemany("DELETE FROM blacklist WHERE source = ? AND id = ?", [(source, id) for id in ids]).rowcount
    conn.commit()
    return removed
