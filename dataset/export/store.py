import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from labels import Location

SCHEMA = """
CREATE TABLE IF NOT EXISTS label_docs (
  source     TEXT NOT NULL,
  id         TEXT NOT NULL,
  layer      TEXT NOT NULL CHECK (layer IN ('raw', 'enriched')),
  status     TEXT NOT NULL CHECK (status IN ('located', 'skipped', 'failed')),
  reason     TEXT,
  pages      INTEGER,
  params     TEXT,
  located_at TEXT NOT NULL,
  PRIMARY KEY (source, id, layer)
);
CREATE TABLE IF NOT EXISTS label_locations (
  source        TEXT NOT NULL,
  id            TEXT NOT NULL,
  layer         TEXT NOT NULL,
  field         TEXT NOT NULL CHECK (field IN ('title', 'author', 'date')),
  target        TEXT NOT NULL,
  page          INTEGER NOT NULL,
  page_from_end INTEGER NOT NULL,
  x0 INTEGER NOT NULL, y0 INTEGER NOT NULL, x1 INTEGER NOT NULL, y1 INTEGER NOT NULL,
  score         REAL NOT NULL,
  word_start    INTEGER NOT NULL,
  word_end      INTEGER NOT NULL
);
"""
EXPORTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS exports (
  source        TEXT NOT NULL,
  name          TEXT NOT NULL,
  input_version TEXT NOT NULL,
  strategy      TEXT NOT NULL,
  params        TEXT NOT NULL,
  seed          INTEGER NOT NULL,
  created_at    TEXT NOT NULL,
  built_at      TEXT,
  uploaded_at   TEXT,
  PRIMARY KEY (source, name)
);
CREATE TABLE IF NOT EXISTS export_documents (
  source      TEXT NOT NULL,
  export      TEXT NOT NULL,
  id          TEXT NOT NULL,
  split       TEXT NOT NULL CHECK (split IN ('train', 'val', 'test')),
  group_id    TEXT NOT NULL,
  cluster     INTEGER,
  pinned      INTEGER NOT NULL DEFAULT 0,
  layer       TEXT NOT NULL CHECK (layer IN ('raw', 'enriched')),
  status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'built', 'failed')),
  reason      TEXT,
  file        TEXT,
  sha256      TEXT,
  pages       INTEGER,
  windows     INTEGER,
  uploaded_at TEXT,
  PRIMARY KEY (source, export, id)
);
CREATE TABLE IF NOT EXISTS test_pins (
  source   TEXT NOT NULL,
  id       TEXT NOT NULL,
  note     TEXT,
  added_at TEXT NOT NULL,
  PRIMARY KEY (source, id)
);
"""
INDEXES = "CREATE INDEX IF NOT EXISTS label_locations_doc ON label_locations(source, id, layer, field);"
VIEWS = ("label_first", "label_found", "label_first_page", "label_last_page", "label_window", "label_first_position",
         "label_match_counts")
LOCATION_COLUMNS = ("field, target, page, page_from_end, x0, y0, x1, y1, score, word_start, word_end")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    migrate_to_layers(conn)
    drop_single_file_exports(conn)
    conn.executescript(SCHEMA)
    conn.executescript(EXPORTS_SCHEMA)
    conn.executescript(INDEXES)
    return conn


def primary_key(conn: sqlite3.Connection, table: str) -> list[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return [r[1] for r in sorted(rows, key=lambda r: r[5]) if r[5]]


def migrate_to_layers(conn: sqlite3.Connection) -> None:
    if not primary_key(conn, "label_docs") or "layer" in primary_key(conn, "label_docs"):
        return
    script = "".join(f"DROP VIEW IF EXISTS {view};" for view in VIEWS)
    script += """
    ALTER TABLE label_docs RENAME TO label_docs_old;
    ALTER TABLE label_locations RENAME TO label_locations_old;
    DROP INDEX IF EXISTS label_locations_doc;
    """ + SCHEMA + f"""
    INSERT INTO label_docs (source, id, layer, status, reason, pages, params, located_at)
      SELECT source, id, COALESCE(layer, 'enriched'), status, reason, pages, params, located_at FROM label_docs_old;
    INSERT INTO label_locations (source, id, layer, {LOCATION_COLUMNS})
      SELECT l.source, l.id, COALESCE(d.layer, 'enriched'), {', '.join('l.' + c.strip() for c in LOCATION_COLUMNS.split(','))}
      FROM label_locations_old l LEFT JOIN label_docs_old d ON d.source = l.source AND d.id = l.id;
    DROP TABLE label_locations_old;
    DROP TABLE label_docs_old;
    """
    try:
        conn.executescript(f"BEGIN; {script} COMMIT;")
    except sqlite3.Error:
        conn.rollback()
        raise


def drop_single_file_exports(conn: sqlite3.Connection) -> None:
    columns = {r[1] for r in conn.execute("PRAGMA table_info(exports)")}
    if columns and "input_version" not in columns:
        conn.execute("DROP TABLE exports")


def located_ids(conn: sqlite3.Connection, source: str) -> set[tuple[str, str]]:
    rows = conn.execute("SELECT id, layer FROM label_docs WHERE source = ? AND status = 'located'", (source,))
    return {(r[0], r[1]) for r in rows}


def save(
    conn: sqlite3.Connection, source: str, doc_id: str, status: str, *, layer: str, reason: str | None = None,
    pages: int | None = None, params: dict | None = None, locations: list[Location] = (),
) -> None:
    conn.execute("DELETE FROM label_locations WHERE source = ? AND id = ? AND layer = ?", (source, doc_id, layer))
    conn.execute(
        "INSERT OR REPLACE INTO label_docs (source, id, layer, status, reason, pages, params, located_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (source, doc_id, layer, status, reason, pages, json.dumps(params, sort_keys=True) if params else None, now()),
    )
    conn.executemany(
        f"INSERT INTO label_locations (source, id, layer, {LOCATION_COLUMNS}) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(source, doc_id, layer, loc.field, loc.target, loc.page, pages - loc.page + 1, *loc.box, round(loc.score, 1),
          loc.word_start, loc.word_end) for loc in locations],
    )


def prune(conn: sqlite3.Connection, source: str, keep: set[tuple[str, str]]) -> int:
    stored = conn.execute("SELECT id, layer FROM label_docs WHERE source = ?", (source,)).fetchall()
    stale = [(source, r[0], r[1]) for r in stored if (r[0], r[1]) not in keep]
    conn.executemany("DELETE FROM label_locations WHERE source = ? AND id = ? AND layer = ?", stale)
    conn.executemany("DELETE FROM label_docs WHERE source = ? AND id = ? AND layer = ?", stale)
    conn.commit()
    return len(stale)


@dataclass(frozen=True)
class Assignment:
    id: str
    split: str
    group_id: str
    layer: str
    cluster: int | None = None
    pinned: bool = False


def create_export(conn: sqlite3.Connection, source: str, name: str, *, input_version: str, strategy: str,
                  params: dict, seed: int, assignments: list[Assignment]) -> None:
    conn.execute("INSERT INTO exports (source, name, input_version, strategy, params, seed, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (source, name, input_version, strategy, json.dumps(params, sort_keys=True), seed, now()))
    conn.executemany(
        "INSERT INTO export_documents (source, export, id, split, group_id, cluster, pinned, layer) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(source, name, a.id, a.split, a.group_id, a.cluster, int(a.pinned), a.layer) for a in assignments],
    )


def get_export(conn: sqlite3.Connection, source: str, name: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM exports WHERE source = ? AND name = ?", (source, name)).fetchone()


def export_documents(conn: sqlite3.Connection, source: str, name: str, status: str | None = None) -> list[sqlite3.Row]:
    sql = "SELECT * FROM export_documents WHERE source = ? AND export = ?"
    params = [source, name]
    if status:
        sql += " AND status = ?"
        params.append(status)
    return conn.execute(sql + " ORDER BY length(id), id", params).fetchall()


def mark_built(conn: sqlite3.Connection, source: str, name: str, doc_id: str, *, file: str, sha256: str,
               pages: int, windows: int) -> None:
    conn.execute("UPDATE export_documents SET status = 'built', reason = NULL, file = ?, sha256 = ?, pages = ?, "
                 "windows = ? WHERE source = ? AND export = ? AND id = ?",
                 (file, sha256, pages, windows, source, name, doc_id))


def mark_failed(conn: sqlite3.Connection, source: str, name: str, doc_id: str, reason: str) -> None:
    conn.execute("UPDATE export_documents SET status = 'failed', reason = ? WHERE source = ? AND export = ? AND id = ?",
                 (reason[:300], source, name, doc_id))


def mark_export_built(conn: sqlite3.Connection, source: str, name: str) -> None:
    conn.execute("UPDATE exports SET built_at = ? WHERE source = ? AND name = ?", (now(), source, name))


def mark_export_uploaded(conn: sqlite3.Connection, source: str, name: str) -> None:
    stamp = now()
    conn.execute("UPDATE exports SET uploaded_at = ? WHERE source = ? AND name = ?", (stamp, source, name))
    conn.execute("UPDATE export_documents SET uploaded_at = ? WHERE source = ? AND export = ? AND status = 'built'",
                 (stamp, source, name))


def add_pins(conn: sqlite3.Connection, source: str, ids: list[str], note: str | None = None) -> None:
    conn.executemany("INSERT OR REPLACE INTO test_pins (source, id, note, added_at) VALUES (?, ?, ?, ?)",
                     [(source, i, note, now()) for i in ids])


def remove_pins(conn: sqlite3.Connection, source: str, ids: list[str]) -> None:
    conn.executemany("DELETE FROM test_pins WHERE source = ? AND id = ?", [(source, i) for i in ids])


def pinned_ids(conn: sqlite3.Connection, source: str) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM test_pins WHERE source = ?", (source,))}
