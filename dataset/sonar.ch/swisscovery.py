import urllib.parse
import xml.etree.ElementTree as ET

from extent import parse_pages

SRU_URL = "https://swisscovery.slsp.ch/view/sru/41SLSP_NETWORK"
MARC_NS = "http://www.loc.gov/MARC21/slim"
NS = {"marc": MARC_NS}
COVERAGE_FIELDS = ("245$b", "264", "260", "041", "100", "700", "300")

ET.register_namespace("", MARC_NS)


def swisscovery_id(metadata: dict) -> str | None:
    for identifier in metadata.get("identifiedBy") or []:
        if identifier.get("source") == "swisscovery" and identifier.get("value"):
            return str(identifier["value"]).strip()
    return None


def sru_url(mms_id: str) -> str:
    query = {
        "version": "1.2",
        "operation": "searchRetrieve",
        "recordSchema": "marcxml",
        "query": f"alma.mms_id={mms_id}",
    }
    return f"{SRU_URL}?{urllib.parse.urlencode(query)}"


def extract_marc_record(sru_response: bytes) -> str | None:
    root = ET.fromstring(sru_response)
    record = root.find(".//marc:record", NS)
    if record is None:
        return None
    return ET.tostring(record, encoding="unicode")


def _datafields(record: ET.Element, tag: str) -> list[ET.Element]:
    return record.findall(f"marc:datafield[@tag='{tag}']", NS)


def field_presence(marcxml: str) -> dict[str, bool]:
    record = ET.fromstring(marcxml)
    presence = {}
    for spec in COVERAGE_FIELDS:
        tag, _, code = spec.partition("$")
        fields = _datafields(record, tag)
        if code:
            presence[spec] = any(f.find(f"marc:subfield[@code='{code}']", NS) is not None for f in fields)
        else:
            presence[spec] = bool(fields)
    return presence


def marc_pages(marcxml: str) -> int | None:
    record = ET.fromstring(marcxml)
    for field in _datafields(record, "300"):
        for subfield in field.findall("marc:subfield[@code='a']", NS):
            pages = parse_pages(subfield.text)
            if pages:
                return pages
    return None
