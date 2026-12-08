import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass

BASE_URL = "https://patrinum.ch/oai2d"
OAI_NS = "http://www.openarchives.org/OAI/2.0/"
NS = {"o": OAI_NS, "m": "http://www.loc.gov/MARC21/slim"}


class OaiError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass
class OaiRecord:
    recid: str
    datestamp: str
    deleted: bool
    marc: ET.Element | None


@dataclass
class OaiPage:
    records: list[OaiRecord]
    token: str | None
    complete_size: int | None


def list_records_url(set_spec: str, token: str | None = None, prefix: str = "marcxml") -> str:
    params = {"verb": "ListRecords"}
    if token:
        params["resumptionToken"] = token
    else:
        params.update(metadataPrefix=prefix, set=set_spec)
    return f"{BASE_URL}?{urllib.parse.urlencode(params)}"


def recid(identifier: str) -> str:
    return identifier.rsplit(":", 1)[-1]


def parse_record(element: ET.Element) -> OaiRecord:
    header = element.find("o:header", NS)
    deleted = header.get("status") == "deleted"
    return OaiRecord(
        recid=recid(header.findtext("o:identifier", "", NS)),
        datestamp=header.findtext("o:datestamp", "", NS),
        deleted=deleted,
        marc=None if deleted else element.find("o:metadata/m:record", NS),
    )


def parse_page(xml: bytes) -> OaiPage:
    root = ET.fromstring(xml)
    error = root.find("o:error", NS)
    if error is not None:
        if error.get("code") == "noRecordsMatch":
            return OaiPage([], None, 0)
        raise OaiError(error.get("code", "unknown"), (error.text or "").strip())
    records = [parse_record(r) for r in root.iterfind("o:ListRecords/o:record", NS)]
    element = root.find("o:ListRecords/o:resumptionToken", NS)
    if element is None:
        return OaiPage(records, None, None)
    size = element.get("completeListSize")
    return OaiPage(records, (element.text or "").strip() or None, int(size) if size else None)
