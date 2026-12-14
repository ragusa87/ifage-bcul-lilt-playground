import json
import re

COMMERCIAL_LICENSES = frozenset({"CC BY", "CC BY-SA"})
YEAR_RE = re.compile(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)")
TRAILING = " /:;,."
UNDETERMINED = frozenset({"und", "mul", "zxx", "mis"})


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


def marc_fields(marc_json: str | None) -> list:
    try:
        fields = json.loads(marc_json or "{}").get("fields") or []
    except (ValueError, AttributeError):
        return []
    return [f for f in fields if isinstance(f, dict)] if isinstance(fields, list) else []


def marc_language(marc_json: str | None) -> str | None:
    for field in marc_fields(marc_json):
        if isinstance(field.get("008"), str):
            code = parse_language(field["008"][35:38])
            return code if code not in UNDETERMINED else None
    return None


def is_commercial(license_type: str | None) -> bool:
    return license_type in COMMERCIAL_LICENSES


def marc_names(marc_json: str | None) -> dict[str, list[str]]:
    names: dict[str, list[str]] = {}
    for field in marc_fields(marc_json):
        subfields = (field.get("720") or {}).get("subfields")
        if not subfields:
            continue
        pairs = [item for sub in subfields for item in sub.items()]
        name = (next((v for k, v in pairs if k == "a"), None) or "").strip().rstrip(",;: ")
        role = next((v for k, v in pairs if k == "4"), None) or "aut"
        if name and name not in names.setdefault(role, []):
            names[role].append(name)
    return names


def pick_people(row: dict) -> tuple[list[str], str | None]:
    marc = marc_names(row.get("raw_marc"))
    candidates = (
        (row.get("authors"), "aut"), (row.get("editors"), "edt"), (marc.get("aut"), "aut"), (marc.get("edt"), "edt"),
    )
    for people, role in candidates:
        names = [natural_name(n) for n in people or [] if n and n.strip()]
        if names:
            return names, role
    return [], None


def parse_record(row: dict) -> dict | None:
    if not row.get("record_id") or not row.get("url_pdf") or not clean(row.get("title")):
        return None
    authors, author_role = pick_people(row)
    license_type = clean(row.get("license_type"))
    return {
        "record_id": str(row["record_id"]),
        "title": clean(row["title"]),
        "subtitle": clean(row.get("subtitle")),
        "author_statement": clean(row.get("statement_of_responsibility")),
        "authors": authors,
        "author_count": len(authors),
        "author_role": author_role,
        "date_raw": row.get("publication_year"),
        "year": parse_year(row.get("publication_year")),
        "publisher": clean(row.get("publisher")),
        "language": marc_language(row.get("raw_marc")) or parse_language(row.get("language")),
        "series": clean(row.get("series")),
        "extent": row.get("physical_description"),
        "pages": row.get("num_pages"),
        "license": license_type,
        "commercial": int(is_commercial(license_type)),
        "pdf_url": row["url_pdf"],
    }
