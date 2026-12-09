import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from swisscovery import COVERAGE_FIELDS, field_presence

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  pid            TEXT PRIMARY KEY,
  kind           TEXT NOT NULL,
  kind_label     TEXT NOT NULL,
  is_article     INTEGER NOT NULL,
  title          TEXT,
  subtitle       TEXT,
  authors        TEXT,
  author_count   INTEGER,
  language       TEXT,
  languages      TEXT,
  year           INTEGER,
  date_raw       TEXT,
  publisher      TEXT,
  place          TEXT,
  series         TEXT,
  series_number  TEXT,
  extent         TEXT,
  pages          INTEGER,
  organisations  TEXT,
  license        TEXT,
  pdf_key        TEXT NOT NULL,
  pdf_url        TEXT NOT NULL,
  thumbnail_url  TEXT,
  swisscovery_id TEXT,
  harvested_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS raw_records (
  pid        TEXT NOT NULL REFERENCES documents(pid),
  source     TEXT NOT NULL CHECK (source IN ('sonar_json', 'swisscovery_marcxml')),
  payload    TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  PRIMARY KEY (pid, source)
);
CREATE TABLE IF NOT EXISTS pdf_files (
  pid           TEXT PRIMARY KEY REFERENCES documents(pid),
  size          INTEGER,
  sha256        TEXT,
  pages         INTEGER,
  error         TEXT,
  downloaded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS harvest_log (
  slice       TEXT PRIMARY KEY,
  query       TEXT NOT NULL,
  total       INTEGER NOT NULL,
  kept        INTEGER NOT NULL,
  skipped     TEXT NOT NULL,
  finished_at TEXT
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS documents_kind ON documents(kind);
CREATE INDEX IF NOT EXISTS documents_language ON documents(language);
CREATE INDEX IF NOT EXISTS documents_year ON documents(year);
CREATE VIEW IF NOT EXISTS label_documents AS
  SELECT pid AS id, kind_label AS kind, language, title, subtitle, authors, year FROM documents;
CREATE VIEW IF NOT EXISTS split_metadata AS
  SELECT pid AS id, publisher, json_extract(organisations, '$[0]') AS institution, series, year FROM documents;
"""

DOCUMENT_COLUMNS = (
    "pid", "kind", "kind_label", "is_article", "title", "subtitle", "authors", "author_count",
    "language", "languages", "year", "date_raw", "publisher", "place", "series", "series_number", "extent", "pages",
    "organisations", "license", "pdf_key", "pdf_url", "thumbnail_url", "swisscovery_id", "harvested_at",
)
JSON_COLUMNS = {"authors", "languages", "organisations"}
HAS_MARC = "EXISTS (SELECT 1 FROM raw_records r WHERE r.pid = documents.pid AND r.source = 'swisscovery_marcxml')"


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    add_missing_columns(conn)
    conn.executescript(INDEXES)
    return conn


def add_missing_columns(conn: sqlite3.Connection) -> None:
    existing = {r[1] for r in conn.execute("PRAGMA table_info(documents)")}
    for column in DOCUMENT_COLUMNS:
        if column not in existing:
            conn.execute(f"ALTER TABLE documents ADD COLUMN {column} TEXT")


def upsert_document(conn: sqlite3.Connection, doc: dict, harvested_at: str) -> None:
    values = {**doc, "harvested_at": harvested_at}
    row = [json.dumps(values[c], ensure_ascii=False) if c in JSON_COLUMNS else values[c] for c in DOCUMENT_COLUMNS]
    updates = ", ".join(f"{c}=excluded.{c}" for c in DOCUMENT_COLUMNS[1:])
    conn.execute(
        f"INSERT INTO documents ({', '.join(DOCUMENT_COLUMNS)}) VALUES ({', '.join('?' * len(row))}) "
        f"ON CONFLICT(pid) DO UPDATE SET {updates}",
        row,
    )


def upsert_raw(conn: sqlite3.Connection, pid: str, source: str, payload: str, fetched_at: str) -> None:
    conn.execute(
        "INSERT INTO raw_records (pid, source, payload, fetched_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(pid, source) DO UPDATE SET payload=excluded.payload, fetched_at=excluded.fetched_at",
        (pid, source, payload, fetched_at),
    )


def set_pages_if_missing(conn: sqlite3.Connection, pid: str, pages: int | None) -> None:
    if pages:
        conn.execute("UPDATE documents SET pages = ? WHERE pid = ? AND pages IS NULL", (pages, pid))


def fill_pages_from_pdfs(conn) -> int:
    cursor = conn.execute(
        "UPDATE documents SET pages = (SELECT f.pages FROM pdf_files f WHERE f.pid = documents.pid) "
        "WHERE pages IS NULL AND EXISTS (SELECT 1 FROM pdf_files f WHERE f.pid = documents.pid "
        "AND f.error IS NULL AND f.pages > 0)"
    )
    return cursor.rowcount


def upsert_pdf_file(conn, pid: str, size, sha256, pages, error, downloaded_at: str) -> None:
    conn.execute(
        "INSERT INTO pdf_files (pid, size, sha256, pages, error, downloaded_at) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(pid) DO UPDATE SET size=excluded.size, sha256=excluded.sha256, pages=excluded.pages, "
        "error=excluded.error, downloaded_at=excluded.downloaded_at",
        (pid, size, sha256, pages, error, downloaded_at),
    )


def pdf_candidates(conn) -> list[dict]:
    sql = (
        "SELECT d.pid, d.kind, d.pdf_url FROM documents d LEFT JOIN pdf_files f ON f.pid = d.pid "
        "WHERE f.pid IS NULL OR f.error IS NOT NULL ORDER BY CAST(d.pid AS INTEGER)"
    )
    return [dict(r) for r in conn.execute(sql)]


def log_slice(conn, name: str, query: str, total: int, kept: int, skipped: dict, finished: bool) -> None:
    conn.execute(
        "INSERT INTO harvest_log (slice, query, total, kept, skipped, finished_at) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(slice) DO UPDATE SET query=excluded.query, total=excluded.total, kept=excluded.kept, "
        "skipped=excluded.skipped, finished_at=excluded.finished_at",
        (name, query, total, kept, json.dumps(skipped, sort_keys=True), now() if finished else None),
    )


def finished_slice(conn, name: str, total: int) -> bool:
    row = conn.execute("SELECT total, finished_at FROM harvest_log WHERE slice = ?", (name,)).fetchone()
    return bool(row and row["finished_at"] and row["total"] == total)


def missing_marc(conn) -> list[tuple[str, str]]:
    return [
        (r["pid"], r["swisscovery_id"])
        for r in conn.execute(
            f"SELECT pid, swisscovery_id FROM documents WHERE swisscovery_id IS NOT NULL AND NOT {HAS_MARC} ORDER BY pid"
        )
    ]


def raw_records(conn, source: str):
    return conn.execute("SELECT pid, payload, fetched_at FROM raw_records WHERE source = ? ORDER BY pid", (source,))


def get_raw(conn, pid: str) -> dict[str, str]:
    return {r["source"]: r["payload"] for r in conn.execute("SELECT source, payload FROM raw_records WHERE pid = ?", (pid,))}


@dataclass
class Filters:
    kind: str | None = None
    language: str | None = None
    organisation: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    has_marc: bool | None = None
    article: bool | None = None
    q: str | None = None

    def where(self) -> tuple[str, list]:
        clauses, params = [], []
        if self.kind:
            clauses.append("kind = ?")
            params.append(self.kind)
        if self.language:
            clauses.append("language = ?")
            params.append(self.language)
        if self.organisation:
            clauses.append("EXISTS (SELECT 1 FROM json_each(documents.organisations) WHERE value = ?)")
            params.append(self.organisation)
        if self.year_from is not None:
            clauses.append("year >= ?")
            params.append(self.year_from)
        if self.year_to is not None:
            clauses.append("year <= ?")
            params.append(self.year_to)
        if self.has_marc is not None:
            clauses.append(HAS_MARC if self.has_marc else f"NOT {HAS_MARC}")
        if self.article is not None:
            clauses.append("is_article = ?")
            params.append(int(self.article))
        if self.q:
            clauses.append("(title LIKE ? OR subtitle LIKE ? OR authors LIKE ? OR pid = ?)")
            like = f"%{self.q}%"
            params.extend([like, like, like, self.q])
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def count(conn, filters: Filters) -> int:
    where, params = filters.where()
    return conn.execute(f"SELECT COUNT(*) FROM documents{where}", params).fetchone()[0]


def group_counts(conn, filters: Filters, column: str, limit: int | None = None) -> list[tuple]:
    where, params = filters.where()
    order = "year" if column == "year" else "n DESC"
    sql = f"SELECT {column} AS key, COUNT(*) AS n FROM documents{where} GROUP BY {column} ORDER BY {order}"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return [(r["key"], r["n"]) for r in conn.execute(sql, params)]


def kind_counts(conn, filters: Filters) -> list[tuple]:
    where, params = filters.where()
    sql = f"SELECT kind, kind_label, COUNT(*) AS n FROM documents{where} GROUP BY kind ORDER BY n DESC"
    return [(r["kind"], r["kind_label"], r["n"]) for r in conn.execute(sql, params)]


def organisation_counts(conn, filters: Filters, limit: int = 25) -> list[tuple]:
    where, params = filters.where()
    sql = (
        f"SELECT o.value AS key, COUNT(*) AS n FROM documents, json_each(documents.organisations) o{where} "
        f"GROUP BY o.value ORDER BY n DESC LIMIT {int(limit)}"
    )
    return [(r["key"], r["n"]) for r in conn.execute(sql, params)]


def column_values(conn, filters: Filters, expression: str) -> list[int]:
    where, params = filters.where()
    return [r[0] for r in conn.execute(f"SELECT {expression} FROM documents{where}", params) if r[0] is not None]


def histogram(values: list[int], edges: list[int]) -> list[tuple[str, int]]:
    buckets = []
    for low, high in zip(edges, edges[1:] + [None]):
        label = f"{low}+" if high is None else (str(low) if high == low + 1 else f"{low}-{high - 1}")
        n = sum(1 for v in values if v >= low and (high is None or v < high))
        buckets.append((label, n))
    return buckets


def field_coverage(conn, filters: Filters) -> list[dict]:
    where, params = filters.where()
    row = conn.execute(
        "SELECT COUNT(*) AS total, COUNT(title) AS title, COUNT(subtitle) AS subtitle, "
        "SUM(author_count > 0) AS author, COUNT(year) AS date, COUNT(pages) AS pages, "
        f"SUM({HAS_MARC}) AS marc FROM documents{where}",
        params,
    ).fetchone()
    total = row["total"]
    rows = [
        {"field": name, "count": row[name] or 0, "base": total}
        for name in ("title", "subtitle", "author", "date", "pages", "marc")
    ]
    marc_where = f"{where} AND {HAS_MARC}" if where else f" WHERE {HAS_MARC}"
    payloads = conn.execute(
        "SELECT r.payload FROM raw_records r WHERE r.source = 'swisscovery_marcxml' AND r.pid IN "
        f"(SELECT pid FROM documents{marc_where})",
        params,
    ).fetchall()
    tally = dict.fromkeys(COVERAGE_FIELDS, 0)
    for (payload,) in payloads:
        for spec, present in field_presence(payload).items():
            tally[spec] += present
    rows += [{"field": f"MARC {spec}", "count": n, "base": len(payloads)} for spec, n in tally.items()]
    for r in rows:
        r["pct"] = round(100 * r["count"] / r["base"], 1) if r["base"] else 0.0
    return rows


def list_documents(conn, filters: Filters, page: int, per_page: int) -> list[sqlite3.Row]:
    where, params = filters.where()
    sql = (
        "SELECT pid, kind_label, title, authors, language, year, pages, organisations, "
        f"{HAS_MARC} AS has_marc FROM documents{where} ORDER BY CAST(pid AS INTEGER) DESC LIMIT ? OFFSET ?"
    )
    return conn.execute(sql, params + [per_page, (page - 1) * per_page]).fetchall()


def get_document(conn, pid: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM documents WHERE pid = ?", (pid,)).fetchone()


def filter_options(conn) -> dict:
    return {
        "kinds": [(r[0], r[1]) for r in conn.execute("SELECT DISTINCT kind, kind_label FROM documents ORDER BY kind_label")],
        "languages": [r[0] for r in conn.execute("SELECT DISTINCT language FROM documents WHERE language IS NOT NULL ORDER BY language")],
        "organisations": [
            r[0] for r in conn.execute("SELECT DISTINCT o.value FROM documents, json_each(documents.organisations) o ORDER BY o.value")
        ],
    }


def harvest_summary(conn) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM harvest_log ORDER BY slice").fetchall()
