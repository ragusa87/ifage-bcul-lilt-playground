from urllib.parse import parse_qs, urlsplit

import marc
import tind
from tests.fixtures import marc_xml, tind_page


def query(url):
    return parse_qs(urlsplit(url).query)


def test_first_page_url():
    assert query(tind.search_url("DNLBooks")) == {"c": ["DNLBooks"], "format": ["xml"]}


def test_next_page_url_carries_search_id():
    assert query(tind.search_url("DNLBooks", "abc=="))["search_id"] == ["abc=="]


def test_parse_page():
    page = tind.parse_page(tind_page([marc_xml("1"), marc_xml("2")], total=7380, search_id="s1"))
    assert (page.total, page.search_id) == (7380, "s1")
    assert [marc.control(r, "001") for r in page.records] == ["1", "2"]


def test_empty_page():
    page = tind.parse_page(tind_page([], total=3, search_id=None))
    assert (page.records, page.search_id) == ([], None)
