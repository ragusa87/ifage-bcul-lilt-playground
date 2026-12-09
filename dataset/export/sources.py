import json
import re
import sqlite3
import tomllib
from dataclasses import dataclass
from pathlib import Path

from labels import Labels

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parent / "sources.toml"
ROOT = HERE.parents[1]
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class Source:
    name: str
    db: Path
    raw_dir: str
    labels_table: str
    remote: str | None = None

    @property
    def data_root(self) -> str:
        return Path(self.raw_dir).parent.as_posix()

    @property
    def meta_sql(self) -> str:
        return (
            "SELECT id, kind, language, title IS NOT NULL AS has_title, "
            f"COALESCE(authors, '[]') != '[]' AS has_author, year IS NOT NULL AS has_date FROM {self.labels_table}"
        )


@dataclass(frozen=True)
class Doc:
    id: str
    labels: Labels
    pdf: Path | None
    layer: str
    reason: str | None

    @property
    def key(self) -> tuple[str, str]:
        return self.id, self.layer


def load_sources(config: Path = CONFIG, root: Path = ROOT) -> dict[str, Source]:
    sources = {}
    for name, entry in tomllib.loads(config.read_text()).items():
        if "labels_table" not in entry:
            continue
        if not IDENTIFIER.match(entry["labels_table"]):
            raise ValueError(f"invalid labels_table for {name}: {entry['labels_table']!r}")
        sources[name] = Source(name, root / entry["db"], entry["raw_dir"], entry["labels_table"], entry.get("remote"))
    return sources


def layers_for(ocr_status: str | None, output_path: str | None, raw: Path, data_dir: Path) -> list[tuple]:
    entries = [("raw", raw, None) if raw.exists() else ("raw", None, "missing_pdf")]
    if ocr_status == "skipped":
        return entries
    if ocr_status == "done" and output_path:
        enriched = data_dir / output_path
        entries.append(("enriched", enriched, None) if enriched.exists() else ("enriched", None, "missing_pdf"))
    else:
        entries.append(("enriched", None, "ocr_failed" if ocr_status == "failed" else "ocr_pending"))
    return entries


def has_table(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone() is not None


def source_docs(conn: sqlite3.Connection, source: Source, data_dir: Path) -> list[Doc]:
    columns, joins, params = [], [], []
    if has_table(conn, "ocr_runs"):
        columns.append("r.status, r.output_path")
        joins.append("LEFT JOIN ocr_runs r ON r.source = ? AND r.id = l.id")
        params.append(source.name)
    else:
        columns.append("NULL AS status, NULL AS output_path")
    if has_table(conn, "blacklist"):
        columns.append("b.reason AS blacklisted")
        joins.append("LEFT JOIN blacklist b ON b.source = ? AND b.id = l.id")
        params.append(source.name)
    else:
        columns.append("NULL AS blacklisted")
    sql = (
        f"SELECT l.id, l.title, l.subtitle, l.authors, l.year, {', '.join(columns)} FROM {source.labels_table} l "
        f"{' '.join(joins)} ORDER BY length(l.id), l.id"
    )
    docs = []
    for row in conn.execute(sql, params):
        labels = Labels(row["title"], row["subtitle"], tuple(json.loads(row["authors"] or "[]")), row["year"])
        doc_id = str(row["id"])
        if row["blacklisted"]:
            docs.append(Doc(doc_id, labels, None, "raw", f"blacklisted:{row['blacklisted']}"))
            continue
        raw = data_dir / source.raw_dir / f"{doc_id}.pdf"
        for layer, pdf, reason in layers_for(row["status"], row["output_path"], raw, data_dir):
            docs.append(Doc(doc_id, labels, pdf, layer, reason))
    return docs


def best_layers(docs: list[Doc]) -> tuple[list[Doc], dict[str, str]]:
    by_id: dict[str, dict[str, Doc]] = {}
    for doc in docs:
        by_id.setdefault(doc.id, {})[doc.layer] = doc
    chosen, skipped = [], {}
    for doc_id, layers in by_id.items():
        best = next((layers[name] for name in ("enriched", "raw") if name in layers and layers[name].pdf), None)
        if best:
            chosen.append(best)
        else:
            skipped[doc_id] = next(d.reason for d in layers.values() if d.reason)
    return chosen, skipped


def doc_meta(conn: sqlite3.Connection, source: Source) -> dict[str, tuple[str | None, str | None]]:
    rows = conn.execute(f"SELECT id, kind, language FROM {source.labels_table}")
    return {str(r[0]): (r[1], r[2]) for r in rows}
