import json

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


def marc_720(*people):
    fields = [{"720": {"ind1": "1", "ind2": " ", "subfields": [{"a": n}, {"4": r}]}} for n, r in people]
    return json.dumps({"leader": "synthetic", "fields": [{"001": "r1"}, *fields]})


def test_marc_names_groups_by_role_and_dedupes():
    marc = marc_720(("Doe, Jane", "edt"), ("Doe, Jane", "oth"), ("Roe, Rick", "edt"), ("Doe, Jane", "edt"))
    assert records.marc_names(marc) == {"edt": ["Doe, Jane", "Roe, Rick"], "oth": ["Doe, Jane"]}


@pytest.mark.parametrize("raw", [None, "", "not json", '{"fields": null}', '["x"]'])
def test_marc_names_tolerates_bad_input(raw):
    assert records.marc_names(raw) == {}


def test_marc_names_keeps_initials_periods():
    assert records.marc_names(marc_720(("Fridlund, M.,", "aut"))) == {"aut": ["Fridlund, M."]}


def test_parse_record_reads_marc_authors_before_editors():
    marc = marc_720(("Roe, Rick", "edt"), ("Doe, Jane", "aut"))
    doc = records.parse_record(hf_row(authors=None, raw_marc=marc))
    assert (doc["authors"], doc["author_role"]) == (["Jane Doe"], "aut")


def test_parse_record_falls_back_to_marc_editors():
    marc = marc_720(("Roe, Rick", "edt"), ("Roe, Rick", "oth"))
    doc = records.parse_record(hf_row(authors=None, raw_marc=marc))
    assert (doc["authors"], doc["author_count"], doc["author_role"]) == (["Rick Roe"], 1, "edt")


def test_parse_record_without_names():
    doc = records.parse_record(hf_row(authors=None))
    assert (doc["authors"], doc["author_role"]) == ([], None)


def marc_008(code: str) -> str:
    return json.dumps({"fields": [{"001": "x"}, {"008": "240222s2019    xx |||||o     ||| 0|" + code + " d"}]})


@pytest.mark.parametrize("marc, expected", [
    (marc_008("ita"), "ita"), (marc_008("und"), None), (marc_008("|||"), None), ("not json", None), (None, None),
])
def test_marc_language_reads_008(marc, expected):
    assert records.marc_language(marc) == expected


def test_parse_record_prefers_008_over_the_first_041():
    assert records.parse_record(hf_row(language="fre", raw_marc=marc_008("ita")))["language"] == "ita"
    assert records.parse_record(hf_row(language="fre", raw_marc=marc_008("mul")))["language"] == "fre"
