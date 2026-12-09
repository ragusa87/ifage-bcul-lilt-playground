import json
import sqlite3
from datetime import UTC, datetime

from labels import Location

SCHEMA = """
CREATE TABLE IF NOT EXISTS label_docs (
  source     TEXT NOT NULL,
  id         TEXT NOT NULL,
  status     TEXT NOT NULL CHECK (status IN ('located', 'skipped', 'failed')),
  reason     TEXT,
  pages      INTEGER,
  layer      TEXT,
  params     TEXT,
  located_at TEXT NOT NULL,
  PRIMARY KEY (source, id)
);
CREATE TABLE IF NOT EXISTS label_locations (
  source        TEXT NOT NULL,
  id            TEXT NOT NULL,
  field         TEXT NOT NULL CHECK (field IN ('title', 'author', 'date')),
  target        TEXT NOT NULL,
  page          INTEGER NOT NULL,
  page_from_end INTEGER NOT NULL,
  x0 INTEGER NOT NULL, y0 INTEGER NOT NULL, x1 INTEGER NOT NULL, y1 INTEGER NOT NULL,
  score         REAL NOT NULL,
  word_start    INTEGER NOT NULL,
  word_end      INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS label_locations_doc ON label_locations(source, id, field);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def located_ids(conn: sqlite3.Connection, source: str) -> set[str]:
    rows = conn.execute("SELECT id FROM label_docs WHERE source = ? AND status = 'located'", (source,))
    return {r[0] for r in rows}


def save(
    conn: sqlite3.Connection, source: str, doc_id: str, status: str, *, reason: str | None = None,
    pages: int | None = None, layer: str | None = None, params: dict | None = None,
    locations: list[Location] = (),
) -> None:
    conn.execute("DELETE FROM label_locations WHERE source = ? AND id = ?", (source, doc_id))
    conn.execute(
        "INSERT OR REPLACE INTO label_docs (source, id, status, reason, pages, layer, params, located_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (source, doc_id, status, reason, pages, layer, json.dumps(params, sort_keys=True) if params else None, now()),
    )
    conn.executemany(
        "INSERT INTO label_locations (source, id, field, target, page, page_from_end, x0, y0, x1, y1, score, "
        "word_start, word_end) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(source, doc_id, loc.field, loc.target, loc.page, pages - loc.page + 1, *loc.box, round(loc.score, 1),
          loc.word_start, loc.word_end) for loc in locations],
    )
