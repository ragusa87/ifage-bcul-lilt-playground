import re

COMMERCIAL_LICENSES = frozenset({"CC BY", "CC BY-SA", "CC BY-ND"})
YEAR_RE = re.compile(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)")
TRAILING = " /:;,."


def natural_name(name: str) -> str:
    if name.count(",") == 1:
        last, first = (part.strip() for part in name.split(","))
        return f"{first} {last}" if first else last
    return name.strip()


def clean(text: str | None) -> str | None:
    if text is None:
        return None
    cleaned = text.strip().rstrip(TRAILING).strip()
    return cleaned or None


def parse_year(raw: str | None) -> int | None:
    match = YEAR_RE.search(raw or "")
    return int(match.group(1)) if match else None


def parse_language(code: str | None) -> str | None:
    code = (code or "").strip().lower()
    return code if code.isalpha() and len(code) == 3 else None


def is_commercial(license_type: str | None) -> bool:
    return license_type in COMMERCIAL_LICENSES


def parse_record(row: dict) -> dict | None:
    if not row.get("record_id") or not row.get("url_pdf") or not clean(row.get("title")):
        return None
    people = row.get("authors") or row.get("editors") or []
    authors = [natural_name(n) for n in people if n and n.strip()]
    license_type = clean(row.get("license_type"))
    return {
        "record_id": str(row["record_id"]),
        "title": clean(row["title"]),
        "subtitle": clean(row.get("subtitle")),
        "author_statement": clean(row.get("statement_of_responsibility")),
        "authors": authors,
        "author_count": len(authors),
        "date_raw": row.get("publication_year"),
        "year": parse_year(row.get("publication_year")),
        "publisher": clean(row.get("publisher")),
        "language": parse_language(row.get("language")),
        "series": clean(row.get("series")),
        "extent": row.get("physical_description"),
        "pages": row.get("num_pages"),
        "license": license_type,
        "commercial": int(is_commercial(license_type)),
        "pdf_url": row["url_pdf"],
    }
