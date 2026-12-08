import sqlite3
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
  started_at TEXT, finished_at TEXT,
  PRIMARY KEY (source, id)
);
CREATE TABLE IF NOT EXISTS objects (
  source TEXT NOT NULL, id TEXT NOT NULL, layer TEXT NOT NULL, kind TEXT NOT NULL,
  key TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
  generator TEXT, uploaded_at TEXT,
  PRIMARY KEY (source, id, layer, kind)
);
"""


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


def finished_ids(conn: sqlite3.Connection, source: str, include_skipped: bool) -> set[str]:
    statuses = ("done", "skipped") if include_skipped else ("done",)
    rows = conn.execute(
        f"SELECT id FROM ocr_runs WHERE source = ? AND status IN ({', '.join('?' for _ in statuses)})",
        (source, *statuses),
    )
    return {r[0] for r in rows}
