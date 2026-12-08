import pytest

import oai
from tests.fixtures import marc_xml, oai_error, oai_page


def test_first_page_url_has_set_and_prefix():
    url = oai.list_records_url("Notices_bibliographiques")
    assert "verb=ListRecords" in url and "set=Notices_bibliographiques" in url and "metadataPrefix=marcxml" in url


def test_resumption_url_has_only_token():
    url = oai.list_records_url("Notices_bibliographiques", token="abc")
    assert "resumptionToken=abc" in url and "set=" not in url


def test_parse_page():
    page = oai.parse_page(oai_page([("1", marc_xml("1"), False), ("2", None, True)], token="t1", size=14810))
    assert (page.token, page.complete_size) == ("t1", 14810)
    assert [(r.recid, r.deleted) for r in page.records] == [("1", False), ("2", True)]
    assert page.records[0].marc is not None and page.records[1].marc is None


def test_last_page_has_empty_token():
    assert oai.parse_page(oai_page([], token="", size=3)).token is None
    assert oai.parse_page(oai_page([])).token is None


def test_no_records_match_is_empty():
    assert oai.parse_page(oai_error("noRecordsMatch")).records == []


def test_other_errors_raise():
    with pytest.raises(oai.OaiError) as error:
        oai.parse_page(oai_error("badResumptionToken"))
    assert error.value.code == "badResumptionToken"
