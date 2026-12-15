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


LOSS_CURVES = {
    "train": ("#1e7b34", "", [(1, 0.023), (2, 0.016), (3, 0.011), (3.8, 0.0087)]),
    "val": ("#b3261e", "", [(1, 0.0265), (2, 0.0277), (3, 0.0278), (4, 0.0328), (5, 0.0360)]),
}
SCORE_CURVES = {
    "f1": ("#0b5cad", "", [(1, 0.727), (2, 0.746), (3, 0.771), (4, 0.779), (5, 0.787)]),
    "year": ("#b3261e", "6 4", [(1, 0.833), (5, 0.787)]),
}


def curves_svg(curves: dict, y_min: float, y_max: float, y_ticks: list[float], fmt: str = "{:.3f}",
               width: int = 480, height: int = 280, stop: float | None = None) -> str:
    left, right, top, bottom = 62, 16, 12, 36
    plot_w, plot_h = width - left - right, height - top - bottom

    def x(epoch: float) -> float:
        return left + (epoch - 1) / 4 * plot_w

    def y(value: float) -> float:
        return top + (y_max - value) / (y_max - y_min) * plot_h

    parts = [f'<rect width="{width}" height="{height}" fill="#ffffff"/>']
    for tick in y_ticks:
        parts.append(f'<line x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="#e3e7ee"/>')
        parts.append(f'<text x="{left - 8}" y="{y(tick) + 5:.1f}" text-anchor="end">{fmt.format(tick)}</text>')
    for epoch in range(1, 6):
        parts.append(f'<text x="{x(epoch):.1f}" y="{height - 12}" text-anchor="middle">{epoch}</text>')
    if stop is not None:
        parts.append(f'<line x1="{x(stop):.1f}" x2="{x(stop):.1f}" y1="{top}" y2="{top + plot_h}" stroke="#5f6b7a" '
                     'stroke-dasharray="3 3"/>')
    for colour, dash, points in curves.values():
        path = " ".join(f"{x(e):.1f},{y(v):.1f}" for e, v in points)
        parts.append(f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="3" '
                     f'stroke-dasharray="{dash}"/>')
        parts.extend(f'<circle cx="{x(e):.1f}" cy="{y(v):.1f}" r="4.5" fill="{colour}"/>' for e, v in points)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'font-family="Source Sans Pro, Helvetica, sans-serif" font-size="15" fill="#5f6b7a">'
            f'{"".join(parts)}</svg>\n')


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
    (out / "loss.svg").write_text(curves_svg(LOSS_CURVES, 0.0, 0.04, [0, 0.01, 0.02, 0.03, 0.04], stop=3))
    (out / "scores.svg").write_text(curves_svg(SCORE_CURVES, 0.70, 0.85, [0.70, 0.75, 0.80, 0.85], "{:.2f}", stop=3))


if __name__ == "__main__":
    main()
