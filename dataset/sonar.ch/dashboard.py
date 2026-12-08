import json
import math
import urllib.parse
from collections.abc import Callable
from pathlib import Path

from flask import Flask, abort, g, render_template, request, send_file

import store
from http_client import Fetcher

PER_PAGE = 50
PAGE_EDGES = [0, 10, 25, 50, 100, 200, 400, 800]
TITLE_EDGES = [0, 20, 40, 60, 80, 120, 160, 240]
AUTHOR_EDGES = [0, 1, 2, 3, 4, 5, 10]


def page_links(page: int, pages: int, edge: int = 2, window: int = 1) -> list[int | None]:
    shown = {
        n for n in range(1, pages + 1)
        if n <= edge or n > pages - edge or abs(n - page) <= window
    }
    links, previous = [], 0
    for n in sorted(shown):
        if n - previous == 2:
            links.append(n - 1)
        elif n - previous > 2:
            links.append(None)
        links.append(n)
        previous = n
    return links


def parse_filters(args) -> store.Filters:
    def as_int(name):
        value = args.get(name, "").strip()
        return int(value) if value.lstrip("-").isdigit() else None

    def as_bool(name):
        return {"1": True, "0": False}.get(args.get(name, ""))

    return store.Filters(
        kind=args.get("kind") or None,
        language=args.get("language") or None,
        organisation=args.get("organisation") or None,
        year_from=as_int("year_from"),
        year_to=as_int("year_to"),
        has_marc=as_bool("has_marc"),
        article=as_bool("article"),
        q=(args.get("q") or "").strip() or None,
    )


def overview_data(conn, filters: store.Filters) -> dict:
    return {
        "total": store.count(conn, filters),
        "kinds": store.kind_counts(conn, filters),
        "languages": store.group_counts(conn, filters, "language", limit=15),
        "years": [(y, n) for y, n in store.group_counts(conn, filters, "year") if y is not None],
        "organisations": store.organisation_counts(conn, filters),
        "pages": store.histogram(store.column_values(conn, filters, "pages"), PAGE_EDGES),
        "title_length": store.histogram(store.column_values(conn, filters, "length(title)"), TITLE_EDGES),
        "author_count": store.histogram(store.column_values(conn, filters, "author_count"), AUTHOR_EDGES),
        "coverage": store.field_coverage(conn, filters),
    }


def download_pdf(url: str) -> bytes:
    return Fetcher(delay=0, retries=2).get_bytes(url)


def create_app(db_path: str, pdf_dir: str | Path = "pdfs", fetch_pdf: Callable[[str], bytes] = download_pdf) -> Flask:
    app = Flask(__name__)
    pdf_dir = Path(pdf_dir)

    def db():
        if "db" not in g:
            g.db = store.connect(db_path)
        return g.db

    @app.teardown_appcontext
    def close_db(_):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.template_filter("json_list")
    def json_list(value):
        return ", ".join(json.loads(value or "[]"))

    @app.context_processor
    def helpers():
        def query_with(**changes):
            args = request.args.to_dict()
            args.update(changes)
            return "?" + urllib.parse.urlencode({k: v for k, v in args.items() if v not in (None, "")})

        return {"query_with": query_with}

    @app.route("/")
    def overview():
        filters = parse_filters(request.args)
        conn = db()
        return render_template(
            "overview.html",
            data=overview_data(conn, filters),
            options=store.filter_options(conn),
            harvest=store.harvest_summary(conn),
            args=request.args,
        )

    @app.route("/documents")
    def documents():
        filters = parse_filters(request.args)
        conn = db()
        total = store.count(conn, filters)
        pages = max(1, math.ceil(total / PER_PAGE))
        page = min(max(1, request.args.get("page", 1, type=int)), pages)
        return render_template(
            "documents.html",
            rows=store.list_documents(conn, filters, page, PER_PAGE),
            total=total,
            page=page,
            pages=pages,
            page_links=page_links(page, pages),
            options=store.filter_options(conn),
            args=request.args,
        )

    @app.route("/documents/<pid>")
    def document(pid):
        conn = db()
        doc = store.get_document(conn, pid)
        if doc is None:
            abort(404)
        raw = store.get_raw(conn, pid)
        sonar_json = raw.get("sonar_json")
        return render_template(
            "document.html",
            doc=doc,
            sonar_json=json.dumps(json.loads(sonar_json), indent=2, ensure_ascii=False) if sonar_json else None,
            marcxml=raw.get("swisscovery_marcxml"),
            cached=(pdf_dir / f"{pid}.pdf").exists(),
        )

    @app.route("/documents/<pid>/pdf")
    def pdf(pid):
        doc = store.get_document(db(), pid)
        if doc is None:
            abort(404)
        path = pdf_dir / f"{pid}.pdf"
        if not path.exists():
            pdf_dir.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(fetch_pdf(doc["pdf_url"]))
            tmp.replace(path)
        download = request.args.get("download") == "1"
        return send_file(
            path.resolve(), mimetype="application/pdf", as_attachment=download, download_name=f"{pid}.pdf"
        )

    return app
