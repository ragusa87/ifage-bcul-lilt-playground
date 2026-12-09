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
    layer: str | None
    reason: str | None


def load_sources(config: Path = CONFIG, root: Path = ROOT) -> dict[str, Source]:
    sources = {}
    for name, entry in tomllib.loads(config.read_text()).items():
        if "labels_table" not in entry:
            continue
        if not IDENTIFIER.match(entry["labels_table"]):
            raise ValueError(f"invalid labels_table for {name}: {entry['labels_table']!r}")
        sources[name] = Source(name, root / entry["db"], entry["raw_dir"], entry["labels_table"])
    return sources


def resolve_pdf(ocr_status: str | None, output_path: str | None, raw: Path, data_dir: Path):
    if ocr_status == "done" and output_path:
        path, layer = data_dir / output_path, "enriched"
    elif ocr_status == "skipped":
        path, layer = raw, "raw"
    else:
        return None, None, "ocr_failed" if ocr_status == "failed" else "ocr_pending"
    return (path, layer, None) if path.exists() else (None, layer, "missing_pdf")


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
        if row["blacklisted"]:
            docs.append(Doc(str(row["id"]), labels, None, None, f"blacklisted:{row['blacklisted']}"))
            continue
        raw = data_dir / source.raw_dir / f"{row['id']}.pdf"
        pdf, layer, reason = resolve_pdf(row["status"], row["output_path"], raw, data_dir)
        docs.append(Doc(str(row["id"]), labels, pdf, layer, reason))
    return docs
