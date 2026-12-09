from urllib.parse import parse_qs, urlsplit

from api_search import search_url


def test_search_url_encodes_collection():
    query = parse_qs(urlsplit(search_url("Legal Deposit", 5)).query)
    assert query == {"c": ["Legal Deposit"], "format": ["id"], "size": ["5"]}
