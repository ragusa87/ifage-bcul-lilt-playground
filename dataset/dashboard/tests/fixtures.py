import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE documents (pid TEXT PRIMARY KEY);
CREATE TABLE ocr_runs (source TEXT, id TEXT, status TEXT, classification TEXT, pages INTEGER, pages_ocred INTEGER,
  duration_s REAL, error TEXT, finished_at TEXT, pages_rotated INTEGER, rotated_pages TEXT);
CREATE TABLE label_docs (source TEXT, id TEXT, layer TEXT, status TEXT, located_at TEXT);
CREATE TABLE blacklist (source TEXT, id TEXT, reason TEXT, detail TEXT, added_at TEXT);
CREATE TABLE label_locations (source TEXT, id TEXT, layer TEXT, field TEXT, x0 INTEGER, y0 INTEGER, x1 INTEGER, y1 INTEGER);
"""

FLAGS = "layer TEXT, best INTEGER, has_ocr INTEGER"
VIEWS = f"""
CREATE TABLE label_first (source TEXT, id TEXT, field TEXT, {FLAGS});
CREATE TABLE label_found (source TEXT, field TEXT, {FLAGS}, labelled INTEGER, found INTEGER);
CREATE TABLE label_first_page (source TEXT, field TEXT, {FLAGS}, page INTEGER, docs INTEGER);
CREATE TABLE label_last_page (source TEXT, field TEXT, {FLAGS}, from_end INTEGER, docs INTEGER);
CREATE TABLE label_first_position (source TEXT, field TEXT, {FLAGS}, band TEXT, docs INTEGER);
CREATE TABLE label_window (source TEXT, field TEXT, {FLAGS}, first_n INTEGER, last_m INTEGER, found INTEGER,
  covered INTEGER);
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
    conn.executemany("INSERT INTO label_docs VALUES (?, ?, ?, ?, ?)", [
        (source, "1", "raw", "located", "t1"), (source, "2", "raw", "located", "t2"),
        (source, "2", "enriched", "located", "t2"), (source, "4", "raw", "skipped", "t3")])
    conn.executemany("INSERT INTO label_locations VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
        (source, "1", "raw", "title", 100, 100, 900, 140), (source, "1", "raw", "date", 400, 950, 500, 970),
        (source, "2", "enriched", "title", 100, 120, 800, 160),
    ])
    if views:
        conn.executescript(VIEWS)
        raw, ocr, raw_ocred = ("raw", 1, 0), ("enriched", 1, 1), ("raw", 0, 1)
        conn.executemany("INSERT INTO label_first VALUES (?, ?, ?, ?, ?, ?)", [
            (source, "1", "title", *raw), (source, "1", "date", *raw), (source, "2", "title", *ocr),
            (source, "2", "date", *ocr), (source, "2", "title", *raw_ocred), (source, "2", "date", *raw_ocred)])
        conn.executemany("INSERT INTO label_found VALUES (?, ?, ?, ?, ?, ?, ?)", [
            (source, "title", *raw, 1, 1), (source, "title", *ocr, 1, 1), (source, "date", *raw, 1, 1),
            (source, "date", *ocr, 1, 0), (source, "author", *raw, 1, 0),
            (source, "title", *raw_ocred, 1, 0), (source, "date", *raw_ocred, 1, 0)])
        conn.executemany("INSERT INTO label_first_page VALUES (?, ?, ?, ?, ?, ?, ?)", [
            (source, "title", *raw, 1, 1), (source, "title", *ocr, 1, 1), (source, "date", *raw, 3, 1)])
        conn.executemany("INSERT INTO label_last_page VALUES (?, ?, ?, ?, ?, ?, ?)", [(source, "date", *raw, 1, 1)])
        conn.executemany("INSERT INTO label_first_position VALUES (?, ?, ?, ?, ?, ?, ?)", [
            (source, "title", *raw, "top", 1), (source, "title", *ocr, "top", 1)])
        conn.executemany("INSERT INTO label_window VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (source, "all", *raw, 1, 0, 1, 0), (source, "all", *ocr, 1, 0, 1, 1),
            (source, "all", *raw, 1, 1, 1, 1), (source, "all", *ocr, 1, 1, 1, 1),
            (source, "title", *raw, 1, 0, 1, 1), (source, "title", *ocr, 1, 0, 1, 1),
            (source, "all", *raw_ocred, 1, 0, 0, 0)])
    conn.commit()
    return conn


def write_config(path: Path, sources: dict[str, str], private: set[str] = frozenset()) -> Path:
    path.write_text("".join(
        f'[{name}]\ndb = "{db}"\ntable = "documents"\nraw_dir = "{name}/pdf"\nenriched_dir = "{name}/enriched/pdf"\n'
        f'private = {"true" if name in private else "false"}\n'
        for name, db in sources.items()))
    return path
