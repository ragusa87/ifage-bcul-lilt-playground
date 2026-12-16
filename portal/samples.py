"""Documents of an export split, with their expected labels and local PDF, for the model test page."""
import json
import re
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

SPLITS = ("val", "test", "train")
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class SampleSource:
    name: str
    db: Path
    raw_dir: str
    enriched_dir: str
    labels_table: str = "label_documents"


def connect(db: Path) -> sqlite3.Connection | None:
    if not db.exists():
        return None
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)


def has_table(conn: sqlite3.Connection, name: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone())


def exports(conn: sqlite3.Connection, source: str) -> list[str]:
    if not has_table(conn, "exports"):
        return []
    rows = conn.execute("SELECT name FROM exports WHERE source = ? ORDER BY created_at DESC, name DESC", (source,))
    return [r[0] for r in rows]


def reviewed(conn: sqlite3.Connection, source: str) -> dict[str, dict]:
    if not has_table(conn, "review_labels"):
        return {}
    rows = conn.execute("SELECT id, title, subtitle, authors, year FROM review_labels WHERE source = ?", (source,))
    return {r[0]: labels(*r[1:]) for r in rows}


def labels(title: str | None, subtitle: str | None, authors: str | None, year: int | None) -> dict:
    full = " : ".join(t for t in (title, subtitle) if t) or None
    return {"title": full, "authors": json.loads(authors or "[]"), "year": year}


def split_documents(conn: sqlite3.Connection, source: SampleSource, export: str, split: str) -> list[dict]:
    rows = conn.execute(
        f"SELECT e.id, e.layer, l.title, l.subtitle, l.authors, l.year FROM export_documents e "
        f"JOIN {source.labels_table} l ON l.id = e.id WHERE e.source = ? AND e.export = ? AND e.split = ? "
        f"AND e.status = 'built' ORDER BY e.id", (source.name, export, split)).fetchall()
    checked = reviewed(conn, source.name)
    return [{"id": r[0], "layer": r[1], "expected": checked.get(r[0]) or labels(*r[2:]),
             "reviewed": r[0] in checked} for r in rows]


class SplitSamples:
    def __init__(self, sources: Mapping[str, SampleSource], data_dir: Path | None,
                 open_db: Callable[[Path], sqlite3.Connection | None] = connect):
        self.sources = sources
        self.data_dir = data_dir
        self.open_db = open_db

    def _with_db(self, name: str, read):
        if name not in self.sources:
            return None
        conn = self.open_db(self.sources[name].db)
        if conn is None:
            return None
        try:
            return read(conn)
        except sqlite3.OperationalError:
            return None
        finally:
            conn.close()

    def options(self) -> dict:
        found = {name: self._with_db(name, lambda conn: exports(conn, name)) for name in self.sources}
        return {"sources": {name: e for name, e in found.items() if e}, "splits": list(SPLITS)}

    def _path(self, source: SampleSource, doc_id: str, layer: str) -> tuple[Path, str] | None:
        if self.data_dir is None or not SAFE_ID.match(doc_id):
            return None
        layers = (("enriched", source.enriched_dir), ("raw", source.raw_dir)) if layer == "enriched" else (
            ("raw", source.raw_dir),)
        return next(((p, name) for name, folder in layers if (p := self.data_dir / folder / f"{doc_id}.pdf").exists()),
                    None)

    def documents(self, name: str, export: str, split: str) -> list[dict] | None:
        if split not in SPLITS:
            return None
        found = self._with_db(name, lambda conn: split_documents(conn, self.sources[name], export, split))
        if found is None:
            return None
        return [{**d, "available": self._path(self.sources[name], d["id"], d["layer"]) is not None} for d in found]

    def pdf(self, name: str, export: str, doc_id: str) -> tuple[Path, str] | None:
        if name not in self.sources or not SAFE_ID.match(doc_id):
            return None
        row = self._with_db(name, lambda conn: conn.execute(
            "SELECT layer FROM export_documents WHERE source = ? AND export = ? AND id = ?",
            (name, export, doc_id)).fetchone())
        return None if row is None else self._path(self.sources[name], doc_id, row[0])
