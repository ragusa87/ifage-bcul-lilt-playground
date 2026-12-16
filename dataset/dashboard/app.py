import argparse
import dataclasses
import os
import re
import sqlite3
import urllib.error
from collections import Counter
from pathlib import Path

from collections.abc import Sequence

from flask import Flask, Response, abort, redirect, render_template, request, send_file, url_for
from ifage_common import browse, datadir, ui, window
from ifage_common.download import write_atomic
from ifage_common.http import Fetcher

import browser
import labelcache
import queries
import review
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


def source_summary(source: Source, label_cache: dict) -> dict:
    conn = connect(source)
    if conn is None:
        return {"source": source.name, "missing": True}
    try:
        if not browse.has_view(conn):
            return {"source": source.name, "missing": False, "browse": False}
        filters = browser.parse_filters({})
        years = [y for y, _ in browse.group_counts(conn, filters, "year") if y is not None]
        summary = {
            "source": source.name, "missing": False, "browse": True, "total": browse.count(conn, filters),
            "kinds": browse.kind_counts(conn, filters)[:4], "languages": browse.group_counts(conn, filters, "language", 4),
            "years": (min(years), max(years)) if years else None, "pdf": browse.group_counts(conn, filters, "pdf_status"),
        }
    finally:
        conn.close()
    return {**summary, "found": labels_data([source], label_cache)["found"]}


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
    without_views, uncached, statuses = [], [], Counter()
    for source, conn in each_db(sources):
        if conn is None:
            continue
        statuses += queries.label_statuses(conn, source.name, view)
        if not queries.has_label_views(conn):
            without_views.append(source.name)
            continue
        stamp = queries.label_stamp(conn, source.name)
        key = (source.name, view, stamp)
        if key not in cache:
            stored = labelcache.load(conn, source.name, view, stamp)
            if stored is None:
                uncached.append(source.name)
            cache[key] = stored if stored is not None else source_label_parts(conn, source.name, view)
        for name, value in cache[key].items():
            parts[name].append(value)
    merged = {k: queries.merge(v) for k, v in parts.items()}
    heat_max = max((c for counts in merged["heatmap"].values() for c in counts.values()), default=0)
    return {
        **merged, "statuses": statuses, "without_views": without_views, "uncached": uncached, "heat_max": heat_max,
        "first_n": sorted({n for _, n, _ in merged["window"]}), "last_m": sorted({m for _, _, m in merged["window"]}),
    }


def download_pdf(url: str) -> bytes:
    return Fetcher("bcul-ifage-dashboard/0.1", delay=0, retries=2).get_bytes(url)


def pdf_url(source: Source, doc_id: str) -> str | None:
    conn = connect(source)
    if conn is None:
        return None
    try:
        row = conn.execute("SELECT pdf_url FROM download_candidates WHERE id = ?", (doc_id,)).fetchone()
    finally:
        conn.close()
    return row[0] if row else None


def review_ids(conn, source: str, export: str, split: str, args) -> list[str]:
    ids = set(review.split_ids(conn, source, export, split))
    done = review.reviewed_ids(conn, source)
    state = args.get("reviewed")
    ids = ids & done if state == "1" else ids - done if state == "0" else ids
    filters = dataclasses.replace(browser.parse_filters(args), ids=ids)
    return [r["id"] for r in browse.list_documents(conn, filters, 1, max(1, len(ids)))]


def create_app(sources: dict[str, Source], data_dir: Path | None, page_window: window.PageWindow = window.PageWindow(),
               fetch_pdf=download_pdf, nav: Sequence[ui.Link] | None = None, home: str | None = None) -> Flask:
    app = Flask(__name__)
    css = ui.theme_css()
    label_cache: dict = {}
    app.add_template_filter(browser.json_list, "json_list")

    def source_db(name: str):
        if name not in sources:
            abort(404)
        conn = connect(sources[name])
        if conn is None:
            abort(404)
        if not browse.has_view(conn):
            conn.close()
            abort(409, f"{name} has no browse_documents view; run `just db-pull {name}`")
        return sources[name], conn

    def pdf_state(source: Source, doc_id: str, status: str | None = None) -> str | None:
        if data_dir is None:
            return None
        on_disk = bool(SAFE_ID.match(doc_id) and (data_dir / source.raw_dir / f"{doc_id}.pdf").exists())
        return browser.pdf_state(on_disk, source.fetch, status)

    def site_header() -> str:
        links = nav if nav is not None else (ui.Link("data", "Dataset", url_for("overview")),)
        return ui.header(links, "data", home or url_for("overview"))

    @app.route("/theme.css")
    def theme():
        return Response(css, mimetype="text/css")

    @app.context_processor
    def helpers():
        current = request.args.get("source")
        return {"site_header": site_header(), "query_with": lambda **changes: browser.query_with(request.args.to_dict(), **changes),
                "pct": pct, "shade": shade, "window_fields": queries.WINDOW_FIELDS, "sources": sources, "current": current if current in sources else None,
                "fields": queries.FIELDS, "data_dir": data_dir, "page_window": page_window, "pdf_state": pdf_state}

    @app.route("/")
    def overview():
        chosen = selected(sources, request.args.get("source"))
        return render_template("overview.html", summaries=[source_summary(s, label_cache) for s in chosen])

    @app.route("/pipeline")
    def pipeline():
        return render_template("pipeline.html", **pipeline_data(selected(sources, request.args.get("source"))))

    @app.route("/pipeline/rotated")
    def rotated():
        return render_template("rotated.html", rotated=pipeline_data(selected(sources, request.args.get("source")))["rotated"])

    @app.route("/browse")
    def browse_source():
        name = request.args.get("source")
        return redirect(url_for("source_overview", name=name if name in sources else next(iter(sources))))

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

    @app.route("/sources/<name>")
    def source_overview(name):
        source, conn = source_db(name)
        try:
            filters = browser.parse_filters(request.args)
            return render_template("browse_overview.html", source=source, data=browser.overview_data(conn, filters),
                                   options=browse.filter_options(conn), args=request.args)
        finally:
            conn.close()

    @app.route("/sources/<name>/documents")
    def source_documents(name):
        source, conn = source_db(name)
        try:
            filters = browser.parse_filters(request.args)
            data = browser.list_data(conn, filters, request.args.get("page", 1, type=int))
            return render_template("browse_documents.html", source=source, options=browse.filter_options(conn),
                                   args=request.args, **data)
        finally:
            conn.close()

    @app.route("/sources/<name>/documents/<doc_id>")
    def source_document(name, doc_id):
        source, conn = source_db(name)
        try:
            data = browser.detail_data(conn, doc_id)
        finally:
            conn.close()
        if data is None:
            abort(404)
        return render_template("browse_document.html", source=source, **data)

    @app.route("/pdf/<source>/<layer>/<doc_id>")
    def pdf(source, layer, doc_id):
        if data_dir is None or source not in sources:
            abort(404)
        if layer not in ("raw", "enriched") or not SAFE_ID.match(doc_id):
            abort(404)
        folder = sources[source].raw_dir if layer == "raw" else sources[source].enriched_dir
        path = data_dir / folder / f"{doc_id}.pdf"
        if not path.exists() and layer == "raw" and sources[source].fetch:
            url = pdf_url(sources[source], doc_id)
            if url:
                try:
                    write_atomic(path, fetch_pdf(url))
                except urllib.error.HTTPError as error:
                    abort(502, f"the publisher answered HTTP {error.code} for {url}")
                except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                    abort(502, f"could not reach {url}: {error}")
        if not path.exists():
            abort(404)
        download = request.args.get("download") == "1"
        return send_file(path, mimetype="application/pdf", as_attachment=download, download_name=f"{doc_id}.pdf")

    def review_target(name: str, export: str, split: str):
        source, conn = source_db(name)
        if split not in review.SPLITS or export not in review.exports(conn, name):
            conn.close()
            abort(404)
        return source, conn

    @app.route("/review")
    def review_pick():
        name = request.args.get("source")
        name = name if name in sources else next(iter(sources))
        source, conn = source_db(name)
        try:
            exports = review.exports(conn, name)
            export = request.args.get("export")
            export = export if export in exports else (exports[0] if exports else None)
            split = request.args.get("split")
            split = split if split in review.SPLITS else "test"
            if export is None:
                return render_template("review_pick.html", rsource=source, exports=[], export=None, split=split)
            ids = review_ids(conn, name, export, split, request.args)
            page_count = max(1, -(-len(ids) // browser.PER_PAGE))
            page = min(max(1, request.args.get("page", 1, type=int)), page_count)
            shown = ids[(page - 1) * browser.PER_PAGE:page * browser.PER_PAGE]
            rows = browse.list_documents(conn, dataclasses.replace(browser.parse_filters({}), ids=shown), 1,
                                         browser.PER_PAGE)
            rows.sort(key=lambda r: shown.index(r["id"]))
            return render_template(
                "review_pick.html", rsource=source, exports=exports, export=export, split=split, rows=rows,
                total=len(ids), page=page, pages=page_count, page_links=browser.page_links(page, page_count),
                summary=review.summary(conn, name, export, split), done=review.reviewed_ids(conn, name),
                options=browse.filter_options(conn), args=request.args, features=browse.features(conn))
        finally:
            conn.close()

    @app.route("/review/<name>/<export>/<split>/<doc_id>", methods=["GET", "POST"])
    def review_document(name, export, split, doc_id):
        source, conn = review_target(name, export, split)
        try:
            doc = browse.get_document(conn, doc_id)
            catalogue = review.catalogue(conn, source.labels_table, doc_id)
            if doc is None or catalogue is None or doc_id not in review.split_ids(conn, name, export, split):
                abort(404)
            back = {k: v for k, v in request.args.items() if k not in ("layer", "source", "export", "split", "page")}
            if request.method == "POST":
                form = request.form
                values = review.clean(form.get("title", ""), form.get("subtitle", ""), form.get("authors", ""),
                                      form.get("year", ""))
                absent = {f for f in review.FIELDS if form.get(f"absent_{f}")}
                writer = sqlite3.connect(source.db, timeout=30)
                try:
                    if form.get("action") == "delete":
                        review.delete(writer, name, doc_id)
                    else:
                        review.save(writer, name, doc_id, values, review.statuses(catalogue, values, absent),
                                    form.get("note", "").strip(), export, split)
                    writer.commit()
                finally:
                    writer.close()
                if form.get("action") == "next":
                    following = review.next_unreviewed(review_ids(conn, name, export, split, {**back, "reviewed": ""}),
                                                       doc_id, review.reviewed_ids(conn, name))
                    if following:
                        return redirect(url_for("review_document", name=name, export=export, split=split,
                                                doc_id=following, **back))
                    return redirect(url_for("review_pick", source=name, export=export, split=split, **back))
                return redirect(url_for("review_document", name=name, export=export, split=split, doc_id=doc_id,
                                        **back))
            saved = review.get(conn, name, doc_id)
            model_layer = review.layer(conn, name, export, doc_id) or "raw"
            shown_layer = request.args.get("layer") if request.args.get("layer") in ("raw", "enriched") else model_layer
            on_disk = data_dir is not None and SAFE_ID.match(doc_id) and (
                data_dir / (source.raw_dir if shown_layer == "raw" else source.enriched_dir) / f"{doc_id}.pdf").exists()
            can_fetch = shown_layer == "raw" and source.fetch and data_dir is not None
            return render_template(
                "review_document.html", rsource=source, export=export, split=split, doc=doc, catalogue=catalogue,
                form=saved or {**catalogue, "note": None}, saved=saved, model_layer=model_layer,
                shown_layer=shown_layer, pdf_available=on_disk or can_fetch,
                read_pages=page_window.pages(doc["pages"]) if doc["pages"] else list(range(1, page_window.first + 1)),
                back=back, fields=review.FIELDS)
        finally:
            conn.close()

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
