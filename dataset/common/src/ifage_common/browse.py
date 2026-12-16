import json
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass

VIEW = "browse_documents"
OPTIONAL = ("is_article", "has_marc")


@dataclass
class Filters:
    kind: str | None = None
    language: str | None = None
    group: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    pdf: str | None = None
    has_marc: bool | None = None
    article: bool | None = None
    q: str | None = None
    ids: Collection[str] | None = None

    def where(self) -> tuple[str, list]:
        clauses, params = [], []
        for column, value in (("kind", self.kind), ("language", self.language)):
            if value:
                clauses.append(f"{column} = ?")
                params.append(value)
        if self.group:
            clauses.append(f"EXISTS (SELECT 1 FROM json_each({VIEW}.groups) WHERE value = ?)")
            params.append(self.group)
        if self.year_from is not None:
            clauses.append("year >= ?")
            params.append(self.year_from)
        if self.year_to is not None:
            clauses.append("year <= ?")
            params.append(self.year_to)
        if self.pdf == "none":
            clauses.append("pdf_status IS NULL")
        elif self.pdf in ("ok", "error"):
            clauses.append("pdf_status = ?")
            params.append(self.pdf)
        for column, value in (("has_marc", self.has_marc), ("is_article", self.article)):
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(int(value))
        if self.q:
            like = f"%{self.q}%"
            clauses.append("(title LIKE ? OR subtitle LIKE ? OR authors LIKE ? OR id = ?)")
            params.extend([like, like, like, self.q])
        if self.ids is not None:
            clauses.append("id IN (SELECT value FROM json_each(?))")
            params.append(json.dumps(sorted(self.ids)))
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def has_view(conn) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'view' AND name = ?", (VIEW,)).fetchone())


def features(conn) -> set[str]:
    return {c for c in OPTIONAL if conn.execute(f"SELECT 1 FROM {VIEW} WHERE {c} IS NOT NULL LIMIT 1").fetchone()}


def count(conn, filters: Filters) -> int:
    where, params = filters.where()
    return conn.execute(f"SELECT COUNT(*) FROM {VIEW}{where}", params).fetchone()[0]


def group_counts(conn, filters: Filters, column: str, limit: int | None = None) -> list[tuple]:
    if column not in ("language", "year", "pdf_status"):
        raise ValueError(f"cannot group by {column}")
    where, params = filters.where()
    order = column if column == "year" else "n DESC"
    sql = f"SELECT {column} AS key, COUNT(*) AS n FROM {VIEW}{where} GROUP BY {column} ORDER BY {order}"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return [(r[0], r[1]) for r in conn.execute(sql, params)]


def kind_counts(conn, filters: Filters) -> list[tuple]:
    where, params = filters.where()
    sql = f"SELECT kind, kind_label, COUNT(*) AS n FROM {VIEW}{where} GROUP BY kind ORDER BY n DESC"
    return [(r[0], r[1], r[2]) for r in conn.execute(sql, params)]


def groups_counts(conn, filters: Filters, limit: int = 25) -> list[tuple]:
    where, params = filters.where()
    sql = (f"SELECT g.value AS key, COUNT(*) AS n FROM {VIEW}, json_each({VIEW}.groups) g{where} "
           f"GROUP BY g.value ORDER BY n DESC LIMIT {int(limit)}")
    return [(r[0], r[1]) for r in conn.execute(sql, params) if r[0] is not None]


def column_values(conn, filters: Filters, expression: str) -> list[int]:
    if expression not in ("pages", "length(title)", "author_count"):
        raise ValueError(f"unsupported expression {expression}")
    where, params = filters.where()
    return [r[0] for r in conn.execute(f"SELECT {expression} FROM {VIEW}{where}", params) if r[0] is not None]


def histogram(values: list[int], edges: list[int]) -> list[tuple[str, int]]:
    buckets = []
    for low, high in zip(edges, edges[1:] + [None]):
        label = f"{low}+" if high is None else (str(low) if high == low + 1 else f"{low}-{high - 1}")
        buckets.append((label, sum(1 for v in values if v >= low and (high is None or v < high))))
    return buckets


def field_coverage(conn, filters: Filters, extra: set[str] = frozenset()) -> list[dict]:
    where, params = filters.where()
    fields = {"title": "COUNT(title)", "subtitle": "COUNT(subtitle)", "author": "SUM(author_count > 0)",
              "date": "COUNT(year)", "pages": "COUNT(pages)", "pdf": "SUM(pdf_status = 'ok')"}
    if "has_marc" in extra:
        fields["marc"] = "SUM(has_marc)"
    sql = f"SELECT COUNT(*), {', '.join(fields.values())} FROM {VIEW}{where}"
    row = conn.execute(sql, params).fetchone()
    total = row[0]
    return [{"field": name, "count": value or 0, "base": total,
             "pct": round(100 * (value or 0) / total, 1) if total else 0.0}
            for name, value in zip(fields, row[1:])]


def list_documents(conn, filters: Filters, page: int, per_page: int) -> list[sqlite3.Row]:
    where, params = filters.where()
    sql = f"SELECT * FROM {VIEW}{where} ORDER BY sort_key DESC, id DESC LIMIT ? OFFSET ?"
    return conn.execute(sql, params + [per_page, (page - 1) * per_page]).fetchall()


def get_document(conn, id: str) -> sqlite3.Row | None:
    return conn.execute(f"SELECT * FROM {VIEW} WHERE id = ?", (id,)).fetchone()


def pdf_files(conn, record_id: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM pdf_files WHERE record_id = ? ORDER BY id", (record_id,)).fetchall()


def raw_records(conn, id: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT source, payload, fetched_at FROM raw_records WHERE id = ? ORDER BY source", (id,)).fetchall()


def filter_options(conn) -> dict:
    return {
        "kinds": [(r[0], r[1]) for r in conn.execute(f"SELECT DISTINCT kind, kind_label FROM {VIEW} ORDER BY kind_label")],
        "languages": [r[0] for r in conn.execute(
            f"SELECT DISTINCT language FROM {VIEW} WHERE language IS NOT NULL ORDER BY language")],
        "groups": [r[0] for r in conn.execute(
            f"SELECT DISTINCT g.value FROM {VIEW}, json_each({VIEW}.groups) g WHERE g.value IS NOT NULL ORDER BY 1")],
    }


def rejects(conn) -> list[tuple]:
    return [tuple(r) for r in conn.execute("SELECT reason, COUNT(*) FROM rejects GROUP BY reason ORDER BY 2 DESC")]


def harvest_log(conn) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM harvest_log ORDER BY batch").fetchall()
