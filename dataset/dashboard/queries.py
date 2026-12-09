import json
import sqlite3
from collections import Counter

FIELDS = ("title", "author", "date")
WINDOW_FIELDS = ("all", *FIELDS)
HEATMAP_CELLS = 10


def has_table(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone() is not None


def columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def ocr_summary(conn: sqlite3.Connection, source: str, table: str) -> dict:
    total = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] if has_table(conn, table) else 0
    summary = {"documents": total, "statuses": Counter(), "classes": Counter(), "pages": 0, "pages_ocred": 0,
               "rotated_documents": 0, "rotated_pages": 0, "rotation_unknown": 0, "duration_s": 0.0}
    if not has_table(conn, "ocr_runs"):
        summary["statuses"]["pending"] = total
        return summary
    rows = conn.execute("SELECT status, COUNT(*) FROM ocr_runs WHERE source = ? GROUP BY status", (source,))
    summary["statuses"].update(dict(rows.fetchall()))
    summary["statuses"]["pending"] = max(0, total - sum(summary["statuses"].values()))
    rows = conn.execute(
        "SELECT classification, COUNT(*) FROM ocr_runs WHERE source = ? AND classification IS NOT NULL "
        "GROUP BY classification", (source,))
    summary["classes"].update(dict(rows.fetchall()))
    rotation = "pages_rotated" if "pages_rotated" in columns(conn, "ocr_runs") else "NULL"
    row = conn.execute(
        f"SELECT COALESCE(SUM(pages), 0), COALESCE(SUM(pages_ocred), 0), COALESCE(SUM({rotation} > 0), 0), "
        f"COALESCE(SUM({rotation}), 0), COALESCE(SUM(status = 'done' AND {rotation} IS NULL), 0), "
        "COALESCE(SUM(duration_s), 0) FROM ocr_runs WHERE source = ?", (source,)).fetchone()
    keys = ("pages", "pages_ocred", "rotated_documents", "rotated_pages", "rotation_unknown", "duration_s")
    summary.update(dict(zip(keys, row)))
    return summary


def rotated_documents(conn: sqlite3.Connection, source: str, limit: int = 200) -> list[dict]:
    if not has_table(conn, "ocr_runs") or "pages_rotated" not in columns(conn, "ocr_runs"):
        return []
    rows = conn.execute(
        "SELECT id, classification, pages, pages_rotated, rotated_pages FROM ocr_runs "
        "WHERE source = ? AND pages_rotated > 0 ORDER BY pages_rotated DESC, id LIMIT ?", (source, limit))
    return [{**dict(r), "source": source, "rotated_pages": json.loads(r["rotated_pages"] or "[]")} for r in rows]


def failures(conn: sqlite3.Connection, source: str, limit: int = 200) -> list[dict]:
    if not has_table(conn, "ocr_runs"):
        return []
    blacklisted = has_table(conn, "blacklist")
    reason = "b.reason" if blacklisted else "NULL"
    join = "LEFT JOIN blacklist b ON b.source = r.source AND b.id = r.id " if blacklisted else ""
    rows = conn.execute(
        f"SELECT r.id, r.classification, r.pages, r.error, r.finished_at, {reason} AS blacklisted FROM ocr_runs r "
        f"{join}WHERE r.source = ? AND r.status = 'failed' ORDER BY r.finished_at DESC, r.id LIMIT ?", (source, limit))
    return [{**dict(r), "source": source} for r in rows]


def blacklist_reasons(conn: sqlite3.Connection, source: str) -> Counter:
    if not has_table(conn, "blacklist"):
        return Counter()
    rows = conn.execute("SELECT reason, COUNT(*) FROM blacklist WHERE source = ? GROUP BY reason", (source,))
    return Counter(dict(rows.fetchall()))


VIEWS = {
    "best": ("Model input (OCR when available)", {"best": 1}),
    "raw": ("Original PDF", {"layer": "raw"}),
    "enriched": ("OCR PDF", {"layer": "enriched"}),
    "raw_ocred": ("Original PDF, OCRed documents only", {"layer": "raw", "has_ocr": 1}),
}
DEFAULT_VIEW = "best"


def view_filter(view: str, prefix: str = "") -> tuple[str, list]:
    conditions = VIEWS[view][1]
    return "".join(f" AND {prefix}{column} = ?" for column in conditions), list(conditions.values())


def label_statuses(conn: sqlite3.Connection, source: str, view: str = DEFAULT_VIEW) -> Counter:
    if not has_table(conn, "label_docs"):
        return Counter()
    layer = VIEWS[view][1].get("layer")
    where, params = (" AND layer = ?", [layer]) if layer else ("", [])
    rows = conn.execute(f"SELECT status, COUNT(*) FROM label_docs WHERE source = ?{where} GROUP BY status",
                        (source, *params))
    return Counter(dict(rows.fetchall()))


def label_stamp(conn: sqlite3.Connection, source: str) -> tuple:
    if not has_table(conn, "label_docs"):
        return ()
    return tuple(conn.execute("SELECT COUNT(*), MAX(located_at) FROM label_docs WHERE source = ?", (source,)).fetchone())


LABEL_VIEWS = ("label_found", "label_first_page", "label_last_page", "label_window", "label_first_position")


def has_label_views(conn: sqlite3.Connection) -> bool:
    return all(has_table(conn, v) and {"layer", "best", "has_ocr"} <= columns(conn, v) for v in LABEL_VIEWS)


def found_rates(conn: sqlite3.Connection, source: str, view: str = DEFAULT_VIEW) -> dict[str, Counter]:
    where, params = view_filter(view)
    rows = conn.execute(
        f"SELECT field, SUM(labelled), SUM(found) FROM label_found WHERE source = ?{where} GROUP BY field",
        (source, *params))
    return {field: Counter(labelled=labelled or 0, found=found or 0) for field, labelled, found in rows}


def histogram(
    conn: sqlite3.Connection, table: str, column: str, source: str, view: str = DEFAULT_VIEW
) -> dict[str, Counter]:
    result: dict[str, Counter] = {}
    where, params = view_filter(view)
    rows = conn.execute(f"SELECT field, {column}, docs FROM {table} WHERE source = ?{where}", (source, *params))
    for field, bucket, docs in rows:
        result.setdefault(field, Counter())[bucket] += docs
    return result


def window(conn: sqlite3.Connection, source: str, view: str = DEFAULT_VIEW) -> dict[tuple[str, int, int], Counter]:
    where, params = view_filter(view)
    rows = conn.execute(
        f"SELECT field, first_n, last_m, found, covered FROM label_window WHERE source = ?{where}", (source, *params))
    result: dict[tuple[str, int, int], Counter] = {}
    for f, n, m, found, covered in rows:
        result.setdefault((f, n, m), Counter()).update(found=found or 0, covered=covered or 0)
    return result


def heatmap(
    conn: sqlite3.Connection, source: str, view: str = DEFAULT_VIEW, cells: int = HEATMAP_CELLS
) -> dict[str, Counter]:
    if not has_table(conn, "label_locations"):
        return {}
    where, params = view_filter(view, "f.")
    rows = conn.execute(
        "SELECT l.field, MIN((l.y0 + l.y1) * ? / 2000, ? - 1), MIN((l.x0 + l.x1) * ? / 2000, ? - 1), COUNT(*) "
        "FROM label_locations l JOIN label_first f ON f.source = l.source AND f.id = l.id AND f.layer = l.layer "
        f"AND f.field = l.field WHERE l.source = ?{where} GROUP BY 1, 2, 3",
        (cells, cells, cells, cells, source, *params))
    result: dict[str, Counter] = {}
    for field, row, col, count in rows:
        result.setdefault(field, Counter())[(row, col)] += count
    return result


def merge(parts: list[dict[str, Counter]]) -> dict[str, Counter]:
    merged: dict[str, Counter] = {}
    for part in parts:
        for key, counts in part.items():
            merged.setdefault(key, Counter()).update(counts)
    return merged


def blacklisted_documents(conn: sqlite3.Connection, source: str, limit: int = 500) -> list[dict]:
    if not has_table(conn, "blacklist"):
        return []
    rows = conn.execute(
        "SELECT id, reason, detail, added_at FROM blacklist WHERE source = ? ORDER BY reason, id LIMIT ?", (source, limit))
    return [{**dict(r), "source": source} for r in rows]
