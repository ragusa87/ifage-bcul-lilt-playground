"""Label stats of the /labels page stored in the source DB, keyed by the locate stamp, so the page opens at once."""
import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone

TABLE = "dashboard_label_stats"

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    source TEXT NOT NULL,
    view TEXT NOT NULL,
    stamp TEXT NOT NULL,
    parts TEXT NOT NULL,
    built_at TEXT NOT NULL,
    PRIMARY KEY (source, view)
)
"""


def _key(value):
    return tuple(value) if isinstance(value, list) else value


def encode(parts: dict[str, dict]) -> str:
    return json.dumps({name: [[key, list(counts.items())] for key, counts in part.items()]
                       for name, part in parts.items()})


def decode(text: str) -> dict[str, dict]:
    return {name: {_key(key): Counter({_key(k): v for k, v in items}) for key, items in pairs}
            for name, pairs in json.loads(text).items()}


def stamp_text(stamp: tuple) -> str:
    return json.dumps(list(stamp))


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(SCHEMA)


def store(conn: sqlite3.Connection, source: str, view: str, stamp: tuple, parts: dict) -> None:
    ensure_table(conn)
    conn.execute(f"INSERT OR REPLACE INTO {TABLE} VALUES (?, ?, ?, ?, ?)",
                 (source, view, stamp_text(stamp), encode(parts), datetime.now(timezone.utc).isoformat(timespec="seconds")))


def load(conn: sqlite3.Connection, source: str, view: str, stamp: tuple) -> dict | None:
    try:
        row = conn.execute(f"SELECT stamp, parts FROM {TABLE} WHERE source = ? AND view = ?", (source, view)).fetchone()
    except sqlite3.OperationalError:
        return None
    if row is None or row[0] != stamp_text(stamp):
        return None
    return decode(row[1])
