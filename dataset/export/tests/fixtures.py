import json
import sqlite3

import pymupdf

from sources import Source

DOCS_SQL = """
CREATE TABLE documents (pid TEXT PRIMARY KEY, title TEXT, subtitle TEXT, authors TEXT, year INTEGER,
                        kind_label TEXT, language TEXT);
CREATE TABLE ocr_runs (source TEXT, id TEXT, status TEXT, classification TEXT, output_path TEXT);
CREATE VIEW label_documents AS
  SELECT pid AS id, kind_label AS kind, language, title, subtitle, authors, year FROM documents;
"""


def sonar(db) -> Source:
    return Source("sonar", db, "sonar.ch/pdf", "label_documents")


def make_db(path: str, rows: list[dict]) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(DOCS_SQL)
    for row in rows:
        conn.execute(
            "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?)",
            (row["pid"], row.get("title"), row.get("subtitle"), json.dumps(row.get("authors", [])), row.get("year"),
             row.get("kind", "book"), row.get("language", "fre")),
        )
        if "ocr" in row:
            status, output = row["ocr"]
            conn.execute("INSERT INTO ocr_runs VALUES ('sonar', ?, ?, ?, ?)",
                         (row["pid"], status, "born_digital" if status == "skipped" else "scanned", output))
    conn.commit()
    return conn


def make_pdf(path, pages: list[list[tuple[float, str]]]) -> None:
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=600, height=800)
        for y, text in lines:
            page.insert_text((50, y), text)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
