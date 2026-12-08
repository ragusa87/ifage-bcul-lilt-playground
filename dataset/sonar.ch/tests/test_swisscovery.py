import xml.etree.ElementTree as ET

import swisscovery
from tests.fixtures import MARCXML, SRU_EMPTY, SRU_RESPONSE, metadata


def test_swisscovery_id():
    assert swisscovery.swisscovery_id(metadata()) == "991000000000005501"
    assert swisscovery.swisscovery_id(metadata(identifiedBy=[{"type": "bf:Isbn", "value": "978"}])) is None
    assert swisscovery.swisscovery_id({}) is None


def test_sru_url():
    url = swisscovery.sru_url("991173075858405501")
    assert url.startswith("https://swisscovery.slsp.ch/view/sru/41SLSP_NETWORK?version=1.2&operation=searchRetrieve")
    assert "recordSchema=marcxml" in url and "query=alma.mms_id%3D991173075858405501" in url


def test_extract_marc_record():
    record = swisscovery.extract_marc_record(SRU_RESPONSE)
    root = ET.fromstring(record)
    assert root.tag == "{http://www.loc.gov/MARC21/slim}record"
    assert root.find("{http://www.loc.gov/MARC21/slim}controlfield").text == "991000000000005501"
    assert swisscovery.extract_marc_record(SRU_EMPTY) is None


def test_field_presence_and_pages():
    presence = swisscovery.field_presence(MARCXML)
    assert presence == {"245$b": True, "264": True, "260": False, "041": False, "100": True, "700": False, "300": True}
    assert swisscovery.marc_pages(MARCXML) == 212
