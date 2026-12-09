import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from labels import Labels

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Source:
    name: str
    db: Path
    raw_dir: str
    meta_sql: str


@dataclass(frozen=True)
class Doc:
    id: str
    labels: Labels
    pdf: Path | None
    layer: str | None
    reason: str | None


SONAR_META = (
    "SELECT pid AS id, kind_label AS kind, language, title IS NOT NULL AS has_title, "
    "COALESCE(authors, '[]') != '[]' AS has_author, year IS NOT NULL AS has_date FROM documents"
)
SOURCES = {"sonar": Source("sonar", HERE.parent / "sonar.ch" / "sonar.db", "sonar.ch/pdf", SONAR_META)}


def resolve_pdf(ocr_status: str | None, output_path: str | None, raw: Path, data_dir: Path):
    if ocr_status == "done" and output_path:
        path, layer = data_dir / output_path, "enriched"
    elif ocr_status == "skipped":
        path, layer = raw, "raw"
    else:
        return None, None, "ocr_failed" if ocr_status == "failed" else "ocr_pending"
    return (path, layer, None) if path.exists() else (None, layer, "missing_pdf")


def sonar_docs(conn: sqlite3.Connection, source: Source, data_dir: Path) -> list[Doc]:
    sql = (
        "SELECT d.pid, d.title, d.subtitle, d.authors, d.year, r.status, r.output_path FROM documents d "
        "LEFT JOIN ocr_runs r ON r.source = ? AND r.id = d.pid ORDER BY CAST(d.pid AS INTEGER)"
    )
    docs = []
    for row in conn.execute(sql, (source.name,)):
        labels = Labels(row["title"], row["subtitle"], tuple(json.loads(row["authors"] or "[]")), row["year"])
        raw = data_dir / source.raw_dir / f"{row['pid']}.pdf"
        pdf, layer, reason = resolve_pdf(row["status"], row["output_path"], raw, data_dir)
        docs.append(Doc(row["pid"], labels, pdf, layer, reason))
    return docs
