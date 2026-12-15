import argparse
import sqlite3
from pathlib import Path

FIELDS = ("title", "author", "date")
CELLS = 10
ACCENT = (11, 92, 173)

FIRST_MATCH_CELLS = f"""
WITH best AS (SELECT DISTINCT source, id, layer FROM label_first WHERE best AND source = :source),
ranked AS (
  SELECT l.field, l.x0, l.y0, l.x1, l.y1,
         ROW_NUMBER() OVER (PARTITION BY l.id, l.field ORDER BY l.page, l.y0, l.x0) AS rn
  FROM label_locations l JOIN best b ON b.source = l.source AND b.id = l.id AND b.layer = l.layer
)
SELECT field, MIN((y0 + y1) * {CELLS} / 2000, {CELLS - 1}), MIN((x0 + x1) * {CELLS} / 2000, {CELLS - 1}), COUNT(*)
FROM ranked WHERE rn = 1 GROUP BY 1, 2, 3
"""

FIRST_PAGE = """
SELECT field, page, SUM(docs) FROM label_first_page WHERE source = :source AND best GROUP BY 1, 2
"""


def first_match_cells(conn: sqlite3.Connection, source: str) -> dict[str, dict[tuple[int, int], int]]:
    result: dict[str, dict[tuple[int, int], int]] = {f: {} for f in FIELDS}
    for field, row, col, count in conn.execute(FIRST_MATCH_CELLS, {"source": source}):
        result[field][(row, col)] = count
    return result


def first_page_counts(conn: sqlite3.Connection, source: str) -> dict[str, dict[int, int]]:
    result: dict[str, dict[int, int]] = {f: {} for f in FIELDS}
    for field, page, docs in conn.execute(FIRST_PAGE, {"source": source}):
        result[field][page] = docs
    return result


def heatmap_svg(counts: dict[tuple[int, int], int], cell_w: int = 21, cell_h: int = 30) -> str:
    total = sum(counts.values())
    peak = max(counts.values(), default=0)
    width, height = CELLS * cell_w, CELLS * cell_h
    rects = []
    for row in range(CELLS):
        for col in range(CELLS):
            n = counts.get((row, col), 0)
            opacity = (n / peak) ** 0.5 if peak else 0
            share = 100 * n / total if total else 0
            rects.append(
                f'<rect x="{col * cell_w}" y="{row * cell_h}" width="{cell_w}" height="{cell_h}" '
                f'fill="rgb{ACCENT}" fill-opacity="{opacity:.3f}"><title>{n} ({share:.1f} %)</title></rect>')
    frame = f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" fill="none" stroke="#5f6b7a"/>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">'
            f'<rect width="{width}" height="{height}" fill="#ffffff"/>{"".join(rects)}{frame}</svg>\n')


def first_page_table(counts: dict[str, dict[int, int]]) -> str:
    buckets = [("1", {1}), ("2", {2}), ("3", {3}), ("4-5", {4, 5}), ("6-10", set(range(6, 11))), ("> 10", {11})]
    lines = ["| Field | Found | " + " | ".join(f"p. {b}" for b, _ in buckets) + " |",
             "| --- | ---: |" + " ---: |" * len(buckets)]
    for field in FIELDS:
        pages = counts[field]
        total = sum(pages.values())
        shares = [100 * sum(pages.get(p, 0) for p in members) / total for _, members in buckets]
        lines.append(f"| {field} | {total:,} | " + " | ".join(f"{s:.1f}%" for s in shares) + " |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Label-location heatmaps and first-page table from a source DB")
    parser.add_argument("--db", default="dataset/sonar.ch/sonar.db")
    parser.add_argument("--source", default="sonar")
    parser.add_argument("--out", default="slides/assets")
    args = parser.parse_args()
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for field, counts in first_match_cells(conn, args.source).items():
        (out / f"heatmap-{field}.svg").write_text(heatmap_svg(counts))
        print(f"{field}: {sum(counts.values()):,} documents")
    print(first_page_table(first_page_counts(conn, args.source)))


if __name__ == "__main__":
    main()
