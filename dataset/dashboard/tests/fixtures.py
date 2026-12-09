import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE documents (pid TEXT PRIMARY KEY);
CREATE TABLE ocr_runs (source TEXT, id TEXT, status TEXT, classification TEXT, pages INTEGER, pages_ocred INTEGER,
  duration_s REAL, error TEXT, finished_at TEXT, pages_rotated INTEGER, rotated_pages TEXT);
CREATE TABLE label_docs (source TEXT, id TEXT, status TEXT, located_at TEXT);
CREATE TABLE blacklist (source TEXT, id TEXT, reason TEXT, detail TEXT, added_at TEXT);
CREATE TABLE label_locations (source TEXT, id TEXT, field TEXT, x0 INTEGER, y0 INTEGER, x1 INTEGER, y1 INTEGER);
"""

VIEWS = """
CREATE TABLE label_found (source TEXT, field TEXT, labelled INTEGER, found INTEGER);
CREATE TABLE label_first_page (source TEXT, field TEXT, page INTEGER, docs INTEGER);
CREATE TABLE label_last_page (source TEXT, field TEXT, from_end INTEGER, docs INTEGER);
CREATE TABLE label_first_position (source TEXT, field TEXT, band TEXT, docs INTEGER);
CREATE TABLE label_window (source TEXT, field TEXT, first_n INTEGER, last_m INTEGER, found INTEGER, covered INTEGER);
"""


def make_db(path: Path, source: str = "sonar", views: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO documents VALUES (?)", [(str(i),) for i in range(1, 6)])
    conn.executemany("INSERT INTO ocr_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (source, "1", "done", "scanned", 10, 10, 60.0, None, "2026-12-09T01:00:00+00:00", 2,
         json.dumps([[1, 90], [4, 270]])),
        (source, "2", "done", "mixed", 20, 3, 30.0, None, "2026-12-09T02:00:00+00:00", 0, "[]"),
        (source, "3", "done", "mixed", 5, 5, 10.0, None, "2026-12-09T03:00:00+00:00", None, None),
        (source, "4", "failed", "scanned", 8, None, 1.0, "OcrError: boom", "2026-12-09T04:00:00+00:00", None, None),
    ])
    conn.execute("INSERT INTO blacklist VALUES (?, '4', 'ocr_output_invalid', 'exited with 4', 't')", (source,))
    conn.executemany("INSERT INTO label_docs VALUES (?, ?, ?, ?)",
                     [(source, "1", "located", "t1"), (source, "2", "located", "t2"), (source, "4", "skipped", "t3")])
    conn.executemany("INSERT INTO label_locations VALUES (?, ?, ?, ?, ?, ?, ?)", [
        (source, "1", "title", 100, 100, 900, 140), (source, "1", "date", 400, 950, 500, 970),
        (source, "2", "title", 100, 120, 800, 160),
    ])
    if views:
        conn.executescript(VIEWS)
        conn.executemany("INSERT INTO label_found VALUES (?, ?, ?, ?)",
                         [(source, "title", 2, 2), (source, "date", 2, 1), (source, "author", 1, 0)])
        conn.executemany("INSERT INTO label_first_page VALUES (?, ?, ?, ?)", [(source, "title", 1, 2), (source, "date", 3, 1)])
        conn.executemany("INSERT INTO label_last_page VALUES (?, ?, ?, ?)", [(source, "date", 1, 1)])
        conn.executemany("INSERT INTO label_first_position VALUES (?, ?, ?, ?)", [(source, "title", "top", 2)])
        conn.executemany("INSERT INTO label_window VALUES (?, ?, ?, ?, ?, ?)",
                         [(source, "all", 1, 0, 2, 1), (source, "all", 1, 1, 2, 2), (source, "title", 1, 0, 2, 2)])
    conn.commit()
    return conn


def write_config(path: Path, sources: dict[str, str], private: set[str] = frozenset()) -> Path:
    path.write_text("".join(
        f'[{name}]\ndb = "{db}"\ntable = "documents"\nraw_dir = "{name}/pdf"\nenriched_dir = "{name}/enriched/pdf"\n'
        f'private = {"true" if name in private else "false"}\n'
        for name, db in sources.items()))
    return path
