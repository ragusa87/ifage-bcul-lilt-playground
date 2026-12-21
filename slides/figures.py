import argparse
from decimal import ROUND_HALF_UP, Decimal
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
    "train": ("#1e7b34", "", [(1, 0.0238), (2, 0.0184), (3, 0.0123), (4, 0.0084), (5, 0.0049)]),
    "val": ("#b3261e", "", [(1, 0.0265), (2, 0.0277), (3, 0.0278), (4, 0.0328), (5, 0.0360)]),
}
SCORE_CURVES = {
    "f1": ("#0b5cad", "", [(1, 0.727), (2, 0.746), (3, 0.771), (4, 0.779), (5, 0.787)]),
    "year": ("#b3261e", "6 4", [(1, 0.833), (5, 0.787)]),
}


def curves_svg(curves: dict, y_min: float, y_max: float, y_ticks: list[float], fmt: str = "{:.3f}",
               width: int = 480, height: int = 280, stop: float | None = None, x_label: str | None = None,
               y_label: str | None = None) -> str:
    left, right, top, bottom = 62 + (24 if y_label else 0), 16, 12, 36 + (24 if x_label else 0)
    plot_w, plot_h = width - left - right, height - top - bottom

    def x(epoch: float) -> float:
        return left + (epoch - 1) / 4 * plot_w

    def y(value: float) -> float:
        return top + (y_max - value) / (y_max - y_min) * plot_h

    parts = [f'<rect width="{width}" height="{height}" fill="#ffffff"/>']
    for tick in y_ticks:
        parts.append(f'<line x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="#e3e7ee"/>')
        parts.append(f'<text x="{left - 8}" y="{y(tick) + 5:.1f}" text-anchor="end">{fmt.format(tick).replace(".", ",")}</text>')
    for epoch in range(1, 6):
        parts.append(f'<text x="{x(epoch):.1f}" y="{top + plot_h + 24}" text-anchor="middle">{epoch}</text>')
    if x_label:
        parts.append(f'<text x="{left + plot_w / 2:.1f}" y="{height - 8}" text-anchor="middle" fill="#14213d">{x_label}</text>')
    if y_label:
        parts.append(f'<text transform="translate(18 {top + plot_h / 2:.1f}) rotate(-90)" text-anchor="middle" '
                     f'fill="#14213d">{y_label}</text>')
    if stop is not None:
        parts.append(f'<line x1="{x(stop):.1f}" x2="{x(stop):.1f}" y1="{top}" y2="{top + plot_h}" stroke="#5f6b7a" '
                     'stroke-dasharray="3 3"/>')
    for colour, dash, points in curves.values():
        path = " ".join(f"{x(e):.1f},{y(v):.1f}" for e, v in points)
        parts.append(f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="3" '
                     f'stroke-dasharray=""/>')
        parts.extend(f'<circle cx="{x(e):.1f}" cy="{y(v):.1f}" r="4.5" fill="{colour}"/>' for e, v in points)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'font-family="Source Sans Pro, Helvetica, sans-serif" font-size="15" fill="#5f6b7a">'
            f'{"".join(parts)}</svg>\n')


TRANSFER_DOCS = [50, 100, 200, 435]
TRANSFER = {
    "title": {"ft": [0.754, 0.856, 0.873, 0.898], "scratch": [0.076, 0.593, 0.771, 0.822]},
    "author": {"ft": [0.652, 0.652, 0.652, 0.712], "scratch": [0.0, 0.152, 0.424, 0.636]},
}
FT, SCRATCH = "#0b5cad", "#c46d14"


def tick_label(value: float) -> str:
    return f"{value:.2f}".rstrip("0").replace(".", ",") if round(value * 100) % 50 else f"{value:.1f}".replace(".", ",")


def lines_svg(xs: list, series: dict, width: int = 480, height: int = 280, x_label: str | None = None,
              y_min: float = 0.0) -> str:
    left, right, top, bottom = 52, 24, 22, 36 + (24 if x_label else 0)
    plot_w, plot_h = width - left - right, height - top - bottom

    def x(i: int) -> float:
        return left + i / (len(xs) - 1) * plot_w

    def y(value: float) -> float:
        return top + (1 - value) / (1 - y_min) * plot_h

    parts = [f'<rect width="{width}" height="{height}" fill="#ffffff"/>']
    for tick in (y_min, (y_min + 1) / 2, 1):
        parts.append(f'<line x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="#e3e7ee"/>')
        parts.append(f'<text x="{left - 8}" y="{y(tick) + 5:.1f}" text-anchor="end">{tick_label(tick)}</text>')
    for i, value in enumerate(xs):
        parts.append(f'<text x="{x(i):.1f}" y="{top + plot_h + 24}" text-anchor="middle">{value}</text>')
    if x_label:
        parts.append(f'<text x="{left + plot_w / 2:.1f}" y="{height - 8}" text-anchor="middle" fill="#14213d">{x_label}</text>')
    for colour, values, below in series.values():
        path = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(values))
        parts.append(f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="2.5"/>')
        for i, v in enumerate(values):
            label = f"{v:.2f}".replace(".", ",")
            parts.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="5" fill="{colour}" stroke="#ffffff" '
                         f'stroke-width="2"/>')
            if below is None:
                continue
            parts.append(f'<text x="{x(i):.1f}" y="{y(v) + (22 if below and v > 0.15 else -10):.1f}" text-anchor="middle" fill="#14213d" '
                         f'font-size="13">{label}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'font-family="Source Sans Pro, Helvetica, sans-serif" font-size="15" fill="#5f6b7a">'
            f'{"".join(parts)}</svg>\n')


RUNS = ["fast", "fast-freeze", "fast-lr", "fast-empty", "baseline"]
RUN_SCORES = {
    "sonar": {"titre": [0.834, 0.833, 0.806, 0.792, 0.871], "auteur": [0.813, 0.822, 0.832, 0.777, 0.858],
              "année": [0.647, 0.667, 0.655, 0.671, 0.725]},
    "doab": {"titre": [0.599, 0.289, 0.602, 0.298, 0.365], "auteur": [0.889, 0.563, 0.939, 0.700, 0.527],
             "année": [0.633, 0.516, 0.506, 0.408, 0.847]},
}
FIELD_COLOURS = {"titre": "#0b5cad", "auteur": "#eb6834", "année": "#1baf7a"}


def percent(value: float) -> int:
    return int((Decimal(str(value)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def bars_svg(groups: list[str], series: dict, width: int = 600, height: int = 210) -> str:
    left, right, top, bottom = 44, 8, 34, 30
    plot_w, plot_h = width - left - right, height - top - bottom
    slot = plot_w / len(groups)
    bar = (slot - 14) / len(series)

    def y(value: float) -> float:
        return top + (1 - value) * plot_h

    parts = [f'<rect width="{width}" height="{height}" fill="#ffffff"/>']
    for tick in (0, 0.5, 1):
        parts.append(f'<line x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="#e3e7ee"/>')
        parts.append(f'<text x="{left - 6}" y="{y(tick) + 5:.1f}" text-anchor="end">{tick:.0%}</text>')
    legend_x = left
    for name, (colour, _) in series.items():
        parts.append(f'<rect x="{legend_x}" y="6" width="12" height="12" rx="2" fill="{colour}"/>')
        parts.append(f'<text x="{legend_x + 17}" y="17" fill="#14213d">{name}</text>')
        legend_x += 17 + 9 * len(name) + 22
    for g, group in enumerate(groups):
        x0 = left + g * slot + 7
        parts.append(f'<text x="{x0 + (slot - 14) / 2:.1f}" y="{height - 10}" text-anchor="middle" fill="#14213d">{group}</text>')
        for s, (colour, values) in enumerate(series.values()):
            v, x = values[g], x0 + s * bar
            parts.append(f'<rect x="{x + 1:.1f}" y="{y(v):.1f}" width="{bar - 2:.1f}" height="{y(0) - y(v):.1f}" '
                         f'rx="2" fill="{colour}"/>')
            parts.append(f'<text x="{x + bar / 2:.1f}" y="{y(v) - 4:.1f}" text-anchor="middle" fill="#14213d" '
                         f'font-size="12">{percent(v)}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'font-family="Source Sans Pro, Helvetica, sans-serif" font-size="14" fill="#5f6b7a">'
            f'{"".join(parts)}</svg>\n')


def run_charts(out: Path) -> None:
    for source, scores in RUN_SCORES.items():
        series = {field: (FIELD_COLOURS[field], values) for field, values in scores.items()}
        (out / f"runs-{source}.svg").write_text(bars_svg(RUNS, series))


MODEL_AXIS = ["titre", "auteur", "année"]
MODEL_LINES = {
    "regex": ("#8a94a3", "règle, sans entraînement", [None, None, 0.725], [None, None, 0.676]),
    "stage1": ("#7b61c9", "LiLT · SONAR · 5 epochs · 10 h 25", [0.886, 0.907, 0.807], [0.527, 0.672, 0.830]),
    "baseline": ("#0b5cad", "LiLT · SONAR · 3 epochs · 2 h", [0.871, 0.858, 0.725], [0.390, 0.682, 0.822]),
    "doab-scratch": ("#c46d14", "LiLT · DOAB · 5 epochs · 7 min", [0.105, 0.117, 0.351], [0.822, 0.636, 0.822]),
    "doab-ft": ("#1e7b34", "baseline · DOAB · 5 epochs · 7 min", [0.859, 0.838, 0.725], [0.898, 0.712, 0.839]),
}


def segments(values: list) -> list[list[tuple[int, float]]]:
    runs, current = [], []
    for i, v in enumerate(values):
        if v is None:
            if current:
                runs.append(current)
            current = []
        else:
            current.append((i, v))
    if current:
        runs.append(current)
    return runs


def model_lines_svg(axis: list[str], panels: list[str], models: dict, width: int = 1180, height: int = 400,
                    y_min: float = 0.0) -> str:
    left, legend_w, top, bottom, gap = 52, 330, 40, 30, 70
    plot_w = width - left - legend_w
    panel_w = (plot_w - gap) / len(panels)
    plot_h = height - top - bottom

    def x(p: int, i: int) -> float:
        return left + p * (panel_w + gap) + 20 + i * (panel_w - 40) / (len(axis) - 1)

    def y(value: float) -> float:
        return top + (1 - value) / (1 - y_min) * plot_h

    parts = [f'<rect width="{width}" height="{height}" fill="#ffffff"/>']
    for p, title in enumerate(panels):
        x0 = left + p * (panel_w + gap)
        parts.append(f'<text x="{x0 + panel_w / 2:.1f}" y="20" text-anchor="middle" fill="#14213d" font-weight="600">{title}</text>')
        for tick in [t / 10 for t in range(0, 11, 2) if t / 10 >= y_min]:
            parts.append(f'<line x1="{x0:.1f}" x2="{x0 + panel_w:.1f}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="#e3e7ee"/>')
            parts.append(f'<text x="{x0 - 8:.1f}" y="{y(tick) + 5:.1f}" text-anchor="end">{percent(tick)}%</text>')
        for i, name in enumerate(axis):
            parts.append(f'<text x="{x(p, i):.1f}" y="{height - 8}" text-anchor="middle" fill="#14213d">{name}</text>')
    for m, (name, (colour, info, *panel_values)) in enumerate(models.items()):
        if name == "regex":
            parts.extend(f'<circle cx="{x(p, i):.1f}" cy="{y(v):.1f}" r="10" fill="none" stroke="{colour}" '
                         f'stroke-width="3"><title>{name} {percent(v)} %</title></circle>'
                         for p, values in enumerate(panel_values) for i, v in enumerate(values) if v is not None)
            ly, lx = top + 18, width - legend_w + 24
            parts.append(f'<circle cx="{lx + 15}" cy="{ly}" r="8" fill="none" stroke="{colour}" stroke-width="3"/>')
            parts.append(f'<text x="{lx + 42}" y="{ly + 5}" fill="#14213d" font-weight="600" font-size="17">{name}</text>')
            parts.append(f'<text x="{lx + 42}" y="{ly + 25}" font-size="14">{info}</text>')
            continue
        for p, values in enumerate(panel_values):
            for run in segments(values):
                if len(run) > 1:
                    path = " ".join(f"{x(p, i):.1f},{y(v):.1f}" for i, v in run)
                    parts.append(f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="3"/>')
                parts.extend(f'<circle cx="{x(p, i):.1f}" cy="{y(v):.1f}" r="5.5" fill="{colour}" stroke="#ffffff" '
                             f'stroke-width="2"><title>{name} {percent(v)} %</title></circle>' for i, v in run)
        ly = top + 18 + m * 52
        lx = width - legend_w + 24
        parts.append(f'<line x1="{lx}" x2="{lx + 30}" y1="{ly}" y2="{ly}" stroke="{colour}" stroke-width="3"/>')
        parts.append(f'<circle cx="{lx + 15}" cy="{ly}" r="5.5" fill="{colour}" stroke="#ffffff" stroke-width="2"/>')
        parts.append(f'<text x="{lx + 42}" y="{ly + 5}" fill="#14213d" font-weight="600" font-size="17">{name}</text>')
        parts.append(f'<text x="{lx + 42}" y="{ly + 25}" font-size="14">{info}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'font-family="Source Sans Pro, Helvetica, sans-serif" font-size="15" fill="#5f6b7a">'
            f'{"".join(parts)}</svg>\n')


def model_chart(out: Path) -> None:
    (out / "models.svg").write_text(model_lines_svg(MODEL_AXIS, ["Test SONAR", "Test DOAB"], MODEL_LINES))

def transfer_charts(out: Path) -> None:
    for field, runs in TRANSFER.items():
        series = {"ft": (FT, runs["ft"], False), "scratch": (SCRATCH, runs["scratch"], True)}
        (out / f"transfer-{field}.svg").write_text(lines_svg(TRANSFER_DOCS, series, x_label="Documents DOAB d'entraînement"))


SIZE_DOCS = ["1 000", "3 000", "6 000", "11 655"]
SIZE_SCORES = {"titre": [0.724, 0.834, 0.852, 0.871], "auteur": [0.765, 0.813, 0.826, 0.858],
               "année": [0.555, 0.647, 0.704, 0.725]}


def size_chart(out: Path) -> None:
    series = {field: (FIELD_COLOURS[field], values, None) for field, values in SIZE_SCORES.items()}
    (out / "size-sonar.svg").write_text(lines_svg(SIZE_DOCS, series, y_min=0.5,
                                                  x_label="Documents SONAR d'entraînement (11 655 : 3 epochs)"))


SEEDS = {"SONAR": {"titre": [0.834, 0.828, 0.820], "auteur": [0.813, 0.806, 0.802], "année": [0.647, 0.680, 0.644]},
         "DOAB": {"titre": [0.599, 0.754, 0.635], "auteur": [0.889, 0.794, 0.857], "année": [0.633, 0.740, 0.608]}}


def spread_svg(rows: list[tuple[str, str, list[float]]], x_min: float, x_max: float, width: int = 520,
               row_h: int = 30) -> str:
    left, right, top, bottom = 120, 70, 12, 46
    height = top + row_h * len(rows) + bottom
    plot_w = width - left - right

    def x(value: float) -> float:
        return left + (value - x_min) / (x_max - x_min) * plot_w

    parts = [f'<rect width="{width}" height="{height}" fill="#ffffff"/>']
    for tick in (x_min, (x_min + x_max) / 2, x_max):
        parts.append(f'<line x1="{x(tick):.1f}" x2="{x(tick):.1f}" y1="{top}" y2="{top + row_h * len(rows)}" stroke="#e3e7ee"/>')
        parts.append(f'<text x="{x(tick):.1f}" y="{top + row_h * len(rows) + 18}" text-anchor="middle">{percent(tick)}%</text>')
    parts.append(f'<text x="{left + plot_w / 2:.1f}" y="{height - 6}" text-anchor="middle" fill="#14213d">'
                 f'% de documents justes, une seed par point</text>')
    for r, (label, colour, values) in enumerate(rows):
        cy = top + row_h * r + row_h / 2
        lo, hi = min(values), max(values)
        parts.append(f'<text x="{left - 10}" y="{cy + 5:.1f}" text-anchor="end" fill="#14213d">{label}</text>')
        parts.append(f'<line x1="{x(lo):.1f}" x2="{x(hi):.1f}" y1="{cy:.1f}" y2="{cy:.1f}" stroke="#c9d2dd" '
                     f'stroke-width="8" stroke-linecap="round"/>')
        parts.extend(f'<circle cx="{x(v):.1f}" cy="{cy:.1f}" r="6" fill="{colour}" stroke="#ffffff" stroke-width="2"/>'
                     for v in values)
        gap = f"{(hi - lo) * 100:.1f}".replace(".", ",")
        parts.append(f'<text x="{width - right + 10}" y="{cy + 5:.1f}" fill="#14213d">{gap} pts</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'font-family="Source Sans Pro, Helvetica, sans-serif" font-size="15" fill="#5f6b7a">'
            f'{"".join(parts)}</svg>\n')


def seed_chart(out: Path) -> None:
    rows = [(f"{source} {field}", FIELD_COLOURS[field], values)
            for source, fields in SEEDS.items() for field, values in fields.items()]
    (out / "seeds.svg").write_text(spread_svg(rows, 0.5, 1.0))


EPOCH_AXIS = "Epoch (passage sur les données)"


def epoch_charts(out: Path) -> None:
    (out / "loss.svg").write_text(curves_svg(LOSS_CURVES, 0.0, 0.04, [0, 0.01, 0.02, 0.03, 0.04], stop=3,
                                             x_label=EPOCH_AXIS, y_label="Perte (erreur moyenne)"))
    (out / "scores.svg").write_text(curves_svg(SCORE_CURVES, 0.70, 0.85, [0.70, 0.75, 0.80, 0.85], "{:.2f}", stop=3,
                                               x_label=EPOCH_AXIS, y_label="Score en validation"))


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
    transfer_charts(out)
    size_chart(out)
    seed_chart(out)
    epoch_charts(out)
    run_charts(out)
    model_chart(out)


if __name__ == "__main__":
    main()
