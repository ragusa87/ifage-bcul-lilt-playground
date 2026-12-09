import argparse
import os
import re
from collections import Counter
from pathlib import Path

from flask import Flask, abort, render_template, request, send_file
from ifage_common import datadir, window

import queries
from sources import Source, connect, load_sources

SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")
FIRST_PAGE_BUCKETS = [(b, ">10" if b == 11 else str(b)) for b in range(1, 12)]
LAST_PAGE_BUCKETS = [(b, "last" if b == 1 else ">5 from end" if b == 6 else f"last-{b - 1}") for b in range(1, 7)]
BANDS = [(b, b) for b in ("top", "middle", "bottom")]


def pct(part, whole) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "-"


def shade(part, whole, floor: float = 0.8) -> float:
    return round(max(0.0, (part / whole - floor) / (1 - floor)) * 0.45, 3) if whole else 0.0


def selected(sources: dict[str, Source], name: str | None) -> list[Source]:
    if name and name in sources:
        return [sources[name]]
    return list(sources.values())


def each_db(sources: list[Source]):
    for source in sources:
        conn = connect(source)
        try:
            yield source, conn
        finally:
            if conn is not None:
                conn.close()


def pipeline_data(sources: list[Source]) -> dict:
    rows, rotated, failed, blacklisted = [], [], [], []
    for source, conn in each_db(sources):
        if conn is None:
            rows.append({"source": source.name, "missing": True})
            continue
        summary = queries.ocr_summary(conn, source.name, source.table)
        rows.append({"source": source.name, "missing": False, **summary,
                     "labels": queries.label_statuses(conn, source.name),
                     "blacklist": queries.blacklist_reasons(conn, source.name)})
        rotated += queries.rotated_documents(conn, source.name)
        failed += queries.failures(conn, source.name)
        blacklisted += queries.blacklisted_documents(conn, source.name)
    present = [r for r in rows if not r["missing"]]
    totals = {
        "documents": sum(r["documents"] for r in present),
        **{k: sum((r[k] for r in present), Counter()) for k in ("statuses", "classes", "labels", "blacklist")},
        **{k: sum(r[k] for r in present) for k in ("pages", "pages_ocred", "rotated_documents", "rotated_pages",
                                                   "rotation_unknown", "duration_s")},
    }
    rotated.sort(key=lambda r: (-r["pages_rotated"], r["source"], r["id"]))
    failed.sort(key=lambda r: r["finished_at"] or "", reverse=True)
    return {"rows": rows, "totals": totals, "rotated": rotated, "failures": failed, "blacklisted": blacklisted}


def source_label_parts(conn, source: str, view: str = queries.DEFAULT_VIEW) -> dict:
    return {
        "found": queries.found_rates(conn, source, view),
        "first_page": queries.histogram(conn, "label_first_page", "page", source, view),
        "last_page": queries.histogram(conn, "label_last_page", "from_end", source, view),
        "position": queries.histogram(conn, "label_first_position", "band", source, view),
        "window": queries.window(conn, source, view),
        "heatmap": queries.heatmap(conn, source, view),
    }


def labels_data(sources: list[Source], cache: dict | None = None, view: str = queries.DEFAULT_VIEW) -> dict:
    cache = {} if cache is None else cache
    parts = {k: [] for k in ("found", "first_page", "last_page", "window", "position", "heatmap")}
    without_views, statuses = [], Counter()
    for source, conn in each_db(sources):
        if conn is None:
            continue
        statuses += queries.label_statuses(conn, source.name, view)
        if not queries.has_label_views(conn):
            without_views.append(source.name)
            continue
        key = (source.name, view, queries.label_stamp(conn, source.name))
        if key not in cache:
            cache[key] = source_label_parts(conn, source.name, view)
        for name, value in cache[key].items():
            parts[name].append(value)
    merged = {k: queries.merge(v) for k, v in parts.items()}
    heat_max = max((c for counts in merged["heatmap"].values() for c in counts.values()), default=0)
    return {
        **merged, "statuses": statuses, "without_views": without_views, "heat_max": heat_max,
        "first_n": sorted({n for _, n, _ in merged["window"]}), "last_m": sorted({m for _, _, m in merged["window"]}),
    }


def create_app(sources: dict[str, Source], data_dir: Path | None, page_window: window.PageWindow = window.PageWindow()) -> Flask:
    app = Flask(__name__)
    label_cache: dict = {}

    @app.context_processor
    def helpers():
        current = request.args.get("source")
        return {"pct": pct, "shade": shade, "window_fields": queries.WINDOW_FIELDS, "sources": sources, "current": current if current in sources else None,
                "fields": queries.FIELDS, "data_dir": data_dir, "page_window": page_window}

    @app.route("/")
    def pipeline():
        return render_template("pipeline.html", **pipeline_data(selected(sources, request.args.get("source"))))

    @app.route("/labels")
    def labels():
        view = request.args.get("view")
        view = view if view in queries.VIEWS else queries.DEFAULT_VIEW
        return render_template(
            "labels.html", **labels_data(selected(sources, request.args.get("source")), label_cache, view),
            view=view, views={k: v[0] for k, v in queries.VIEWS.items()},
            first_buckets=FIRST_PAGE_BUCKETS, last_buckets=LAST_PAGE_BUCKETS, bands=BANDS,
            cells=range(queries.HEATMAP_CELLS),
        )

    @app.route("/pdf/<source>/<layer>/<doc_id>")
    def pdf(source, layer, doc_id):
        if data_dir is None or source not in sources or sources[source].private:
            abort(404)
        if layer not in ("raw", "enriched") or not SAFE_ID.match(doc_id):
            abort(404)
        folder = sources[source].raw_dir if layer == "raw" else sources[source].enriched_dir
        path = data_dir / folder / f"{doc_id}.pdf"
        if not path.exists():
            abort(404)
        return send_file(path, mimetype="application/pdf")

    return app


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Cross-source pipeline dashboard")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5001)
    p.add_argument("--debug", action="store_true")
    args = p.parse_args(argv)
    try:
        data_dir = datadir.resolve(os.environ.get(datadir.ENV_VAR))
    except datadir.DataDirError as error:
        print(f"PDF links disabled: {error}")
        data_dir = None
    create_app(load_sources(), data_dir, window.from_env()).run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
