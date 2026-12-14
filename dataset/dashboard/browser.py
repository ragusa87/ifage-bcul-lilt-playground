import json
import math
import urllib.parse

from ifage_common import browse
from ifage_common.browse import Filters

PER_PAGE = 50
PAGE_EDGES = [0, 10, 25, 50, 100, 200, 400, 800]
TITLE_EDGES = [0, 20, 40, 60, 80, 120, 160, 240]
AUTHOR_EDGES = [0, 1, 2, 3, 4, 5, 10]
DETAIL_HIDDEN = {"groups", "sort_key"}


def page_links(page: int, pages: int, edge: int = 2, window: int = 1) -> list[int | None]:
    shown = {n for n in range(1, pages + 1) if n <= edge or n > pages - edge or abs(n - page) <= window}
    links, previous = [], 0
    for n in sorted(shown):
        if n - previous == 2:
            links.append(n - 1)
        elif n - previous > 2:
            links.append(None)
        links.append(n)
        previous = n
    return links


def parse_filters(args) -> Filters:
    def as_int(name):
        value = args.get(name, "").strip()
        return int(value) if value.lstrip("-").isdigit() else None

    def as_bool(name):
        return {"1": True, "0": False}.get(args.get(name, ""))

    pdf = args.get("pdf")
    return Filters(
        kind=args.get("kind") or None,
        language=args.get("language") or None,
        group=args.get("group") or None,
        year_from=as_int("year_from"),
        year_to=as_int("year_to"),
        pdf=pdf if pdf in ("ok", "error", "none") else None,
        has_marc=as_bool("has_marc"),
        article=as_bool("article"),
        q=(args.get("q") or "").strip() or None,
    )


def query_with(args, **changes) -> str:
    merged = {**args, **changes}
    return "?" + urllib.parse.urlencode({k: v for k, v in merged.items() if v not in (None, "")})


def json_list(value) -> str:
    return ", ".join(str(v) for v in json.loads(value or "[]") if v)


def overview_data(conn, filters: Filters) -> dict:
    extra = browse.features(conn)
    return {
        "total": browse.count(conn, filters),
        "kinds": browse.kind_counts(conn, filters),
        "languages": browse.group_counts(conn, filters, "language", limit=15),
        "years": [(y, n) for y, n in browse.group_counts(conn, filters, "year") if y is not None],
        "groups": browse.groups_counts(conn, filters),
        "pdf": browse.group_counts(conn, filters, "pdf_status"),
        "pages": browse.histogram(browse.column_values(conn, filters, "pages"), PAGE_EDGES),
        "title_length": browse.histogram(browse.column_values(conn, filters, "length(title)"), TITLE_EDGES),
        "author_count": browse.histogram(browse.column_values(conn, filters, "author_count"), AUTHOR_EDGES),
        "coverage": browse.field_coverage(conn, filters, extra),
        "features": extra,
        "rejects": browse.rejects(conn),
        "harvest": browse.harvest_log(conn),
    }


def list_data(conn, filters: Filters, requested_page: int) -> dict:
    total = browse.count(conn, filters)
    pages = max(1, math.ceil(total / PER_PAGE))
    page = min(max(1, requested_page), pages)
    return {"rows": browse.list_documents(conn, filters, page, PER_PAGE), "total": total, "page": page,
            "pages": pages, "page_links": page_links(page, pages), "features": browse.features(conn)}


def pdf_state(on_disk: bool, private: bool, fetch: bool, status: str | None) -> str | None:
    if private:
        return None
    if on_disk:
        return "local"
    if fetch and status != "error":
        return "fetch"
    return "missing"


def pretty(source: str, payload: str) -> str:
    if source.endswith("json"):
        try:
            return json.dumps(json.loads(payload), indent=2, ensure_ascii=False)
        except ValueError:
            return payload
    return payload


def detail_data(conn, doc_id: str) -> dict | None:
    doc = browse.get_document(conn, doc_id)
    if doc is None:
        return None
    return {
        "doc": doc,
        "fields": [(k, doc[k]) for k in doc.keys() if k not in DETAIL_HIDDEN],
        "files": browse.pdf_files(conn, doc_id),
        "raw": [(r["source"], pretty(r["source"], r["payload"])) for r in browse.raw_records(conn, doc_id)],
    }
