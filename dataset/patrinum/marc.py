import re
import xml.etree.ElementTree as ET

MARC_NS = "http://www.loc.gov/MARC21/slim"
NS = {"m": MARC_NS}
DLN_DEPOSIT = "Dépôt légal numérique"
BCUL_LIBRARY = "vdbcul"
BOOK_PREFIX = "BOOK"
BORN_DIGITAL = "Natifs numériques"
STAFF_FIELDS = {"951"}
TRAILING = " /:;,=."
YEAR_RE = re.compile(r"\b(1[5-9]\d\d|20\d\d)\b")
PAGES_RE = re.compile(
    r"(\d+)\s*(?:pages?\b|p\.|pp\.|S\.|Seiten|pagine|f\.|feuillets|Bl\.|Blätter)", re.IGNORECASE
)

ET.register_namespace("", MARC_NS)


def strip_staff(record: ET.Element) -> ET.Element:
    for field in list(record):
        tag = field.get("tag")
        if tag in STAFF_FIELDS:
            record.remove(field)
        elif tag == "856":
            for sub in field.findall("m:subfield[@code='f']", NS):
                field.remove(sub)
            if not len(field):
                record.remove(field)
    return record


def to_xml(record: ET.Element) -> str:
    return ET.tostring(record, encoding="unicode")


def from_xml(payload: str) -> ET.Element:
    return ET.fromstring(payload)


def control(record: ET.Element, tag: str) -> str | None:
    return record.findtext(f"m:controlfield[@tag='{tag}']", None, NS)


def datafields(record: ET.Element, tag: str, ind1: str | None = None, ind2: str | None = None) -> list[ET.Element]:
    return [
        f
        for f in record.findall(f"m:datafield[@tag='{tag}']", NS)
        if (ind1 is None or f.get("ind1", " ") == ind1) and (ind2 is None or f.get("ind2", " ") == ind2)
    ]


def values(record: ET.Element, tag: str, code: str, **indicators) -> list[str]:
    return [
        s.text.strip()
        for f in datafields(record, tag, **indicators)
        for s in f.findall(f"m:subfield[@code='{code}']", NS)
        if s.text and s.text.strip()
    ]


def first(record: ET.Element, tag: str, code: str, **indicators) -> str | None:
    found = values(record, tag, code, **indicators)
    return found[0] if found else None


def clean(text: str | None) -> str | None:
    if text is None:
        return None
    cleaned = text.strip().rstrip(TRAILING).strip()
    return cleaned or None


def pdf_links(record: ET.Element) -> list[dict]:
    links = []
    for field in datafields(record, "856", ind1="4"):
        sub = {s.get("code"): (s.text or "").strip() for s in field}
        if sub.get("u"):
            size = sub.get("s", "")
            links.append({"url": sub["u"], "uuid": sub.get("9") or None, "size": int(size) if size.isdigit() else None})
    return links


def reject_reason(record: ET.Element) -> str | None:
    if DLN_DEPOSIT not in values(record, "983", "b"):
        return "not_dln"
    if BCUL_LIBRARY not in values(record, "972", "a"):
        return "not_bcul"
    if not any(v.startswith(BOOK_PREFIX) for v in values(record, "037", "a")):
        return "not_book"
    if not pdf_links(record):
        return "no_pdf"
    return None


def imprint(record: ET.Element, code: str) -> str | None:
    return first(record, "260", code) or first(record, "264", code, ind2="1")


def publication_year(date_raw: str | None, fixed: str | None) -> tuple[int | None, str | None]:
    match = YEAR_RE.search(date_raw or "")
    if match:
        return int(match.group(1)), "imprint"
    candidate = (fixed or "")[7:11]
    if candidate.isdigit() and YEAR_RE.fullmatch(candidate):
        return int(candidate), "008"
    return None, None


def language(record: ET.Element) -> str | None:
    coded = first(record, "041", "a")
    if coded:
        return coded
    candidate = (control(record, "008") or "")[35:38].strip()
    return candidate if candidate.isalpha() else None


def parse_pages(extent: str | None) -> int | None:
    numbers = [int(n) for n in PAGES_RE.findall(extent or "")]
    return max(numbers) if numbers else None


def parse(record: ET.Element) -> dict:
    date_raw = imprint(record, "c")
    year, year_source = publication_year(date_raw, control(record, "008"))
    content_types = values(record, "336", "a")
    links = pdf_links(record)
    extent = first(record, "300", "a")
    authors = values(record, "100", "a") + values(record, "700", "a")
    return {
        "recid": control(record, "001"),
        "record_type": first(record, "037", "a"),
        "content_type": next((c for c in content_types if c != BORN_DIGITAL), None),
        "born_digital": int(BORN_DIGITAL in content_types),
        "title": clean(first(record, "245", "a")),
        "subtitle": clean(first(record, "245", "b")),
        "author_statement": clean(first(record, "245", "c")),
        "authors": [clean(a) for a in authors],
        "author_count": len(authors),
        "date_raw": date_raw,
        "year": year,
        "year_source": year_source,
        "publisher": clean(imprint(record, "b")),
        "place": clean(imprint(record, "a")),
        "language": language(record),
        "isbn": values(record, "020", "a"),
        "series": clean(first(record, "490", "a")),
        "series_number": clean(first(record, "490", "v")),
        "extent": extent,
        "pages": parse_pages(extent),
        "pdf_url": links[0]["url"] if links else None,
        "file_uuid": links[0]["uuid"] if links else None,
        "size_hint": links[0]["size"] if links else None,
        "pdf_count": len(links),
        "marc_datestamp": control(record, "005"),
    }
