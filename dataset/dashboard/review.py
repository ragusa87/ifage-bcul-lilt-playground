"""Hand-checked labels: the title, subtitle, authors and year printed in the PDF, kept beside the catalogue labels."""
import json
import sqlite3
from collections import Counter
from collections.abc import Collection, Mapping
from datetime import datetime, timezone

from ifage_common.normalize import norm

TABLE = "review_labels"
FIELDS = ("title", "author", "year")
SPLITS = ("test", "val", "train")

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    source TEXT NOT NULL,
    id TEXT NOT NULL,
    title TEXT,
    subtitle TEXT,
    authors TEXT NOT NULL DEFAULT '[]',
    year INTEGER,
    title_status TEXT NOT NULL CHECK (title_status IN ('same', 'corrected', 'absent')),
    author_status TEXT NOT NULL CHECK (author_status IN ('same', 'corrected', 'absent')),
    year_status TEXT NOT NULL CHECK (year_status IN ('same', 'corrected', 'absent')),
    note TEXT,
    export TEXT,
    split TEXT,
    reviewed_at TEXT NOT NULL,
    PRIMARY KEY (source, id)
)
"""


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(SCHEMA)


def has_table(conn: sqlite3.Connection) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (TABLE,)).fetchone())


def exports(conn: sqlite3.Connection, source: str) -> list[str]:
    try:
        rows = conn.execute("SELECT name FROM exports WHERE source = ? ORDER BY created_at DESC, name DESC",
                            (source,)).fetchall()
    except sqlite3.OperationalError:
        return []
    return [r[0] for r in rows]


def split_ids(conn: sqlite3.Connection, source: str, export: str, split: str) -> list[str]:
    rows = conn.execute("SELECT id FROM export_documents WHERE source = ? AND export = ? AND split = ? "
                        "AND status = 'built' ORDER BY id", (source, export, split)).fetchall()
    return [r[0] for r in rows]


def layer(conn: sqlite3.Connection, source: str, export: str, doc_id: str) -> str | None:
    row = conn.execute("SELECT layer FROM export_documents WHERE source = ? AND export = ? AND id = ?",
                       (source, export, doc_id)).fetchone()
    return row[0] if row else None


def catalogue(conn: sqlite3.Connection, labels_table: str, doc_id: str) -> dict | None:
    row = conn.execute(f"SELECT title, subtitle, authors, year FROM {labels_table} WHERE id = ?", (doc_id,)).fetchone()
    if row is None:
        return None
    return {"title": row[0], "subtitle": row[1], "authors": json.loads(row[2] or "[]"), "year": row[3]}


def reviewed_ids(conn: sqlite3.Connection, source: str) -> set[str]:
    if not has_table(conn):
        return set()
    return {r[0] for r in conn.execute(f"SELECT id FROM {TABLE} WHERE source = ?", (source,))}


def get(conn: sqlite3.Connection, source: str, doc_id: str) -> dict | None:
    if not has_table(conn):
        return None
    row = conn.execute(f"SELECT title, subtitle, authors, year, title_status, author_status, year_status, note, "
                       f"export, split, reviewed_at FROM {TABLE} WHERE source = ? AND id = ?", (source, doc_id)).fetchone()
    if row is None:
        return None
    keys = ("title", "subtitle", "authors", "year", "title_status", "author_status", "year_status", "note", "export",
            "split", "reviewed_at")
    review = dict(zip(keys, row))
    review["authors"] = json.loads(review["authors"])
    return review


def _same_text(a: str | None, b: str | None) -> bool:
    return norm(a or "") == norm(b or "")


def statuses(catalogue: Mapping, values: Mapping, absent: Collection[str]) -> dict[str, str]:
    same = {
        "title": _same_text(values["title"], catalogue["title"]) and _same_text(values["subtitle"], catalogue["subtitle"]),
        "author": [norm(a) for a in values["authors"]] == [norm(a) for a in catalogue["authors"]],
        "year": values["year"] == catalogue["year"],
    }
    return {f: "absent" if f in absent else "same" if same[f] else "corrected" for f in FIELDS}


def clean(title: str, subtitle: str, authors: str, year: str) -> dict:
    year = year.strip()
    return {"title": title.strip() or None, "subtitle": subtitle.strip() or None,
            "authors": [a.strip() for a in authors.splitlines() if a.strip()],
            "year": int(year) if year.isdigit() else None}


def save(conn: sqlite3.Connection, source: str, doc_id: str, values: Mapping, status: Mapping[str, str],
         note: str | None = None, export: str | None = None, split: str | None = None,
         reviewed_at: str | None = None) -> None:
    ensure_table(conn)
    conn.execute(
        f"INSERT OR REPLACE INTO {TABLE} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (source, doc_id, values["title"], values["subtitle"], json.dumps(values["authors"], ensure_ascii=False),
         values["year"], status["title"], status["author"], status["year"], note or None, export, split,
         reviewed_at or datetime.now(timezone.utc).isoformat(timespec="seconds")))


def delete(conn: sqlite3.Connection, source: str, doc_id: str) -> None:
    if has_table(conn):
        conn.execute(f"DELETE FROM {TABLE} WHERE source = ? AND id = ?", (source, doc_id))


def summary(conn: sqlite3.Connection, source: str, export: str, split: str) -> dict:
    ids = split_ids(conn, source, export, split)
    counts = {f: Counter() for f in FIELDS}
    reviewed = 0
    if has_table(conn):
        wanted = set(ids)
        for row in conn.execute(f"SELECT id, title_status, author_status, year_status FROM {TABLE} WHERE source = ?",
                                (source,)):
            if row[0] in wanted:
                reviewed += 1
                for f, s in zip(FIELDS, row[1:]):
                    counts[f][s] += 1
    return {"total": len(ids), "reviewed": reviewed, "fields": counts}


def next_unreviewed(ordered_ids: list[str], current: str, reviewed: Collection[str]) -> str | None:
    start = ordered_ids.index(current) + 1 if current in ordered_ids else 0
    for doc_id in ordered_ids[start:] + ordered_ids[:start]:
        if doc_id != current and doc_id not in reviewed:
            return doc_id
    return None
