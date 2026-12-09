import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass

BASE_URL = "https://patrinum.ch/api/v1/search"
NS = {"m": "http://www.loc.gov/MARC21/slim"}


@dataclass
class TindPage:
    records: list[ET.Element]
    total: int | None
    search_id: str | None


def search_url(collection: str, search_id: str | None = None) -> str:
    params = {"c": collection, "format": "xml"}
    if search_id:
        params["search_id"] = search_id
    return f"{BASE_URL}?{urllib.parse.urlencode(params)}"


def parse_page(xml: bytes) -> TindPage:
    root = ET.fromstring(xml)
    total = (root.findtext("total") or "").strip()
    return TindPage(
        records=root.findall("m:collection/m:record", NS),
        total=int(total) if total.isdigit() else None,
        search_id=(root.findtext("search_id") or "").strip() or None,
    )
