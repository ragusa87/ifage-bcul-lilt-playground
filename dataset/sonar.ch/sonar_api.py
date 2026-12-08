import math
import random
import re
import urllib.parse
from dataclasses import dataclass

from extent import parse_pages
from swisscovery import swisscovery_id

BASE_URL = "https://sonar.ch"
API_URL = f"{BASE_URL}/api/documents/"
ARTICLE = "coar:c_6501"
NON_ARTICLE_QUERY = f'NOT documentType:"{ARTICLE}"'
PAGE_SIZE = 100
RESULT_CAP = 10_000

COAR_LABELS = {
    "coar:c_6501": "journal article",
    "coar:c_2f33": "book",
    "coar:c_3248": "book part",
    "coar:c_db06": "doctoral thesis",
    "coar:c_bdcc": "master thesis",
    "coar:c_7a1f": "bachelor thesis",
    "coar:c_46ec": "thesis",
    "coar:c_5794": "conference paper",
    "coar:c_c94f": "conference object",
    "coar:c_f744": "conference proceedings",
    "coar:c_18ws": "research report",
    "coar:c_93fc": "report",
    "coar:c_816b": "preprint",
    "coar:c_8042": "working paper",
    "coar:c_0640": "journal",
    "coar:c_ba08": "book review",
    "coar:c_1843": "other",
    "coar:c_8544": "lecture",
    "coar:c_6670": "conference poster",
}

def kind_label(code: str) -> str:
    return COAR_LABELS.get(code, code)


def list_url(page: int, size: int = PAGE_SIZE, **params: str) -> str:
    query = {k: v for k, v in params.items() if v is not None}
    query.update(size=size, page=page)
    return f"{API_URL}?{urllib.parse.urlencode(query)}"


@dataclass
class Slice:
    name: str
    params: dict
    total: int
    pages: list[int]
    quota: int | None = None
    is_article: bool = False

    @property
    def query(self) -> str:
        return urllib.parse.urlencode(self.params)


def page_count(total: int, size: int = PAGE_SIZE, cap: int = RESULT_CAP) -> int:
    return math.ceil(min(total, cap) / size)


def build_kind_slices(buckets: list[dict], size: int = PAGE_SIZE) -> list[Slice]:
    return [
        Slice(
            name=f"kind={b['key']}",
            params={"document_type": b["key"]},
            total=b["doc_count"],
            pages=list(range(1, page_count(b["doc_count"], size) + 1)),
        )
        for b in sorted(buckets, key=lambda b: -b["doc_count"])
    ]


def build_article_slices(
    totals: dict[str, int], quotas: dict[str, int], seed: int, size: int = PAGE_SIZE
) -> list[Slice]:
    slices = []
    for language, quota in quotas.items():
        total = totals.get(language, 0)
        if quota <= 0 or total == 0:
            continue
        pages = list(range(1, page_count(total, size) + 1))
        random.Random(f"{seed}:{language}").shuffle(pages)
        slices.append(
            Slice(
                name=f"article lang={language}",
                params={"document_type": ARTICLE, "language": language},
                total=total,
                pages=pages,
                quota=quota,
                is_article=True,
            )
        )
    return slices


def natural_name(name: str) -> str:
    if name.count(",") == 1:
        last, first = (part.strip() for part in name.split(","))
        if first:
            return f"{first} {last}"
        return last
    return name.strip()


def first_value(items: list | None) -> str | None:
    for item in items or []:
        if item.get("value"):
            return item["value"].strip()
    return None


def parse_title(metadata: dict) -> tuple[str | None, str | None]:
    for title in metadata.get("title") or []:
        main = first_value(title.get("mainTitle"))
        if main:
            return main, first_value(title.get("subtitle"))
    return None, None


def parse_authors(metadata: dict) -> list[str]:
    contributions = metadata.get("contribution") or []
    for role in ("cre", "edt"):
        names = [
            natural_name(c["agent"]["preferred_name"])
            for c in contributions
            if role in (c.get("role") or []) and (c.get("agent") or {}).get("preferred_name")
        ]
        if names:
            return names
    return []


def parse_provision(metadata: dict) -> dict:
    activities = metadata.get("provisionActivity") or []
    if not activities:
        return {"date_raw": None, "year": None, "publisher": None, "place": None}
    activity = activities[0]
    statements = {}
    for statement in activity.get("statement") or []:
        statements.setdefault(statement.get("type"), first_value(statement.get("label")))
    date_raw = activity.get("startDate")
    match = re.match(r"\d{4}", date_raw or "")
    return {
        "date_raw": date_raw,
        "year": int(match.group()) if match else None,
        "publisher": statements.get("bf:Agent"),
        "place": statements.get("bf:Place"),
    }


def parse_series(metadata: dict) -> dict:
    for series in metadata.get("series") or []:
        name = (series.get("name") or "").strip()
        if name:
            return {"series": name, "series_number": (series.get("number") or "").strip() or None}
    return {"series": None, "series_number": None}


def absolute_url(path: str | None) -> str | None:
    if not path:
        return None
    return BASE_URL + urllib.parse.quote(path, safe="/%")


def select_pdf(metadata: dict) -> tuple[dict | None, str | None]:
    files = [f for f in metadata.get("_files") or [] if f.get("type") == "file"]
    if not files:
        return None, "no_file"
    pdfs = [f for f in files if f.get("key", "").lower().endswith(".pdf")]
    if not pdfs:
        return None, "not_pdf"
    local = [f for f in pdfs if not (f.get("links") or {}).get("external")]
    if not local:
        return None, "external"
    available = [f for f in local if not (f.get("restriction") or {}).get("restricted")]
    if not available:
        return None, "restricted"
    return sorted(available, key=lambda f: f.get("order", 0))[0], None


def parse_document(metadata: dict) -> tuple[dict | None, str | None]:
    pdf, reason = select_pdf(metadata)
    if reason:
        return None, reason
    kind = metadata.get("documentType") or "unknown"
    title, subtitle = parse_title(metadata)
    authors = parse_authors(metadata)
    languages = [lang["value"] for lang in metadata.get("language") or [] if lang.get("value")]
    organisations = [o["code"] for o in metadata.get("organisation") or [] if o.get("code")]
    download = (pdf.get("links") or {}).get("download") or f"/documents/{metadata['pid']}/files/{pdf['key']}"
    return {
        "pid": str(metadata["pid"]),
        "kind": kind,
        "kind_label": kind_label(kind),
        "is_article": int(kind == ARTICLE),
        "title": title,
        "subtitle": subtitle,
        "authors": authors,
        "author_count": len(authors),
        "language": languages[0] if languages else None,
        "languages": languages,
        **parse_provision(metadata),
        **parse_series(metadata),
        "extent": metadata.get("extent"),
        "pages": parse_pages(metadata.get("extent")),
        "organisations": organisations,
        "license": (metadata.get("usageAndAccessPolicy") or {}).get("license"),
        "pdf_key": pdf["key"],
        "pdf_url": absolute_url(download),
        "thumbnail_url": absolute_url(pdf.get("thumbnail")),
        "swisscovery_id": swisscovery_id(metadata),
    }, None
