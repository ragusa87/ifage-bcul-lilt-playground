import pytest

import records
from tests.fixtures import hf_row


@pytest.mark.parametrize(
    "name, expected",
    [("Doe, Jane", "Jane Doe"), ("Plato", "Plato"), ("Doe,", "Doe"), ("A, B, C", "A, B, C")],
)
def test_natural_name(name, expected):
    assert records.natural_name(name) == expected


@pytest.mark.parametrize("raw, expected", [("c2019", 2019), ("[2020?]", 2020), ("n.d.", None), (None, None)])
def test_parse_year(raw, expected):
    assert records.parse_year(raw) == expected


@pytest.mark.parametrize("code, expected", [("fre", "fre"), ("ENG", "eng"), ("|||", None), ("", None), (None, None)])
def test_parse_language(code, expected):
    assert records.parse_language(code) == expected


@pytest.mark.parametrize(
    "license_type, expected",
    [("CC BY", True), ("CC BY-SA", True), ("CC BY-ND", False), ("CC BY-NC", False), ("CC BY-NC-ND", False), (None, False)],
)
def test_is_commercial(license_type, expected):
    assert records.is_commercial(license_type) is expected


def test_parse_record_maps_fields():
    doc = records.parse_record(hf_row())
    assert doc["title"] == "Synthetic title"
    assert doc["authors"] == ["Jane Doe"]
    assert doc["year"] == 2019
    assert doc["commercial"] == 1
    assert doc["pdf_url"] == "https://example.org/r1.pdf"


def test_parse_record_falls_back_to_editors():
    doc = records.parse_record(hf_row(authors=None, editors=["Roe, Richard"]))
    assert doc["authors"] == ["Richard Roe"]
    assert doc["author_count"] == 1


@pytest.mark.parametrize("missing", ["record_id", "url_pdf", "title"])
def test_parse_record_rejects_incomplete(missing):
    assert records.parse_record(hf_row(**{missing: None})) is None
