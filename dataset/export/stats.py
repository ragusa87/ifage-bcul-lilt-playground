import sqlite3

FIRST_PAGES = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 15, 20)
LAST_PAGES = (0, 1, 2, 3)


def views(meta_sql: str) -> str:
    first = ", ".join(f"({n})" for n in FIRST_PAGES)
    last = ", ".join(f"({m})" for m in LAST_PAGES)
    return f"""
DROP VIEW IF EXISTS label_first;
CREATE VIEW label_first AS
WITH fields(field) AS (VALUES ('title'), ('author'), ('date')), meta AS ({meta_sql}),
ocr AS (SELECT source, id FROM label_docs WHERE layer = 'enriched' AND status = 'located')
SELECT d.source, d.id, f.field, d.layer, d.pages, meta.kind, meta.language,
       o.id IS NOT NULL AS has_ocr, (d.layer = 'enriched' OR o.id IS NULL) AS best,
       CASE f.field WHEN 'title' THEN meta.has_title WHEN 'author' THEN meta.has_author ELSE meta.has_date END
         AS labelled,
       MIN(l.page) AS first_page, MIN(l.page_from_end) AS first_from_end, COUNT(l.page) AS matches
FROM label_docs d CROSS JOIN fields f
LEFT JOIN meta ON meta.id = d.id
LEFT JOIN ocr o ON o.source = d.source AND o.id = d.id
LEFT JOIN label_locations l ON l.source = d.source AND l.id = d.id AND l.layer = d.layer AND l.field = f.field
WHERE d.status = 'located'
GROUP BY d.source, d.id, d.layer, f.field;

DROP VIEW IF EXISTS label_found;
CREATE VIEW label_found AS
SELECT source, field, layer, best, has_ocr, kind, language, SUM(labelled) AS labelled,
       SUM(labelled AND first_page IS NOT NULL) AS found
FROM label_first GROUP BY source, field, layer, best, has_ocr, kind, language;

DROP VIEW IF EXISTS label_first_page;
CREATE VIEW label_first_page AS
SELECT source, field, layer, best, has_ocr, MIN(first_page, 11) AS page, COUNT(*) AS docs
FROM label_first WHERE labelled AND first_page IS NOT NULL
GROUP BY source, field, layer, best, has_ocr, MIN(first_page, 11);

DROP VIEW IF EXISTS label_last_page;
CREATE VIEW label_last_page AS
SELECT source, field, layer, best, has_ocr, MIN(first_from_end, 6) AS from_end, COUNT(*) AS docs
FROM label_first WHERE labelled AND first_from_end IS NOT NULL
GROUP BY source, field, layer, best, has_ocr, MIN(first_from_end, 6);

DROP VIEW IF EXISTS label_window;
CREATE VIEW label_window AS
WITH firsts(n) AS (VALUES {first}), lasts(m) AS (VALUES {last}),
per_doc AS (
  SELECT f.source, f.id, f.layer, f.best, f.has_ocr, f.field, w.n, w.m, f.labelled, f.first_page IS NOT NULL AS found,
         (f.first_page <= w.n OR f.first_from_end <= w.m) AS covered
  FROM label_first f CROSS JOIN (SELECT n, m FROM firsts CROSS JOIN lasts) w
),
all_fields AS (
  SELECT source, id, layer, best, has_ocr, 'all' AS field, n, m, 1 AS labelled, MAX(found) AS found,
         MIN(CASE WHEN found THEN covered ELSE 1 END) AS covered
  FROM per_doc WHERE labelled GROUP BY source, id, layer, n, m
)
SELECT source, field, layer, best, has_ocr, n AS first_n, m AS last_m, SUM(labelled) AS labelled,
       SUM(labelled AND found) AS found, SUM(labelled AND found AND covered) AS covered
FROM (SELECT * FROM per_doc UNION ALL SELECT * FROM all_fields)
GROUP BY source, field, layer, best, has_ocr, n, m;

DROP VIEW IF EXISTS label_first_position;
CREATE VIEW label_first_position AS
WITH first_box AS (
  SELECT l.source, l.id, l.field, f.layer, f.best, f.has_ocr, MIN(l.y0) AS y0
  FROM label_locations l JOIN label_first f
    ON f.source = l.source AND f.id = l.id AND f.layer = l.layer AND f.field = l.field AND f.first_page = l.page
  GROUP BY l.source, l.id, l.layer, l.field
)
SELECT source, field, layer, best, has_ocr,
       CASE WHEN y0 < 333 THEN 'top' WHEN y0 < 667 THEN 'middle' ELSE 'bottom' END AS band, COUNT(*) AS docs
FROM first_box GROUP BY source, field, layer, best, has_ocr, band;

DROP VIEW IF EXISTS label_match_counts;
CREATE VIEW label_match_counts AS
SELECT source, field, layer, best, has_ocr,
       CASE WHEN matches = 1 THEN '1' WHEN matches = 2 THEN '2' WHEN matches <= 5 THEN '3-5'
            WHEN matches <= 20 THEN '6-20' ELSE '>20' END AS matches, COUNT(*) AS docs
FROM label_first WHERE labelled AND matches > 0 GROUP BY source, field, layer, best, has_ocr, 6;
"""


def ensure_views(conn: sqlite3.Connection, meta_sql: str) -> None:
    conn.executescript(views(meta_sql))


def found_rates(conn, source: str, by: str | None = None) -> list[dict]:
    group = f", {by}" if by else ""
    best = "" if by == "layer" else " AND best"
    sql = (f"SELECT field{group}, SUM(labelled) AS labelled, SUM(found) AS found FROM label_found "
           f"WHERE source = ?{best} GROUP BY field{group} ORDER BY field{group}")
    return [dict(r) for r in conn.execute(sql, (source,))]


def histogram(conn, view: str, column: str, source: str) -> dict[str, dict[int, int]]:
    result: dict[str, dict[int, int]] = {}
    rows = conn.execute(
        f"SELECT field, {column}, SUM(docs) FROM {view} WHERE source = ? AND best GROUP BY field, {column}", (source,))
    for field, bucket, docs in rows:
        result.setdefault(field, {})[bucket] = docs
    return result


def window(conn, source: str, field: str) -> dict[tuple[int, int], tuple[int, int]]:
    rows = conn.execute(
        "SELECT first_n, last_m, SUM(found), SUM(covered) FROM label_window WHERE source = ? AND field = ? AND best "
        "GROUP BY first_n, last_m", (source, field))
    return {(n, m): (found, covered) for n, m, found, covered in rows}
