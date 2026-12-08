import pytest

import marc
from tests.fixtures import DLN_FIELDS, marc_xml


def record(**kwargs):
    return marc.from_xml(marc_xml(**kwargs))


def test_accepts_dln_book():
    assert marc.reject_reason(record()) is None


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"drop": ("983",), "extra": [("983", "  ", [("b", "Publications vaudoises numérisées")])]}, "not_dln"),
        ({"drop": ("972",)}, "not_bcul"),
        ({"drop": ("037",), "extra": [("037", "  ", [("a", "SERIAL")])]}, "not_book"),
        ({"drop": ("856",)}, "no_pdf"),
    ],
)
def test_reject_reasons(change, reason):
    assert marc.reject_reason(record(**change)) == reason


def test_staff_link_alone_is_not_a_pdf():
    staff_only = [f for f in DLN_FIELDS if not (f[0] == "856" and f[1] == "4 ")]
    assert marc.reject_reason(record(fields=staff_only)) == "no_pdf"


def test_strip_staff_removes_emails_and_keeps_pdf_link():
    stripped = marc.to_xml(marc.strip_staff(record()))
    assert "staff@example.org" not in stripped
    assert 'tag="951"' not in stripped
    assert "a.pdf" in stripped


def test_parse_fields():
    doc = marc.parse(record())
    assert doc["recid"] == "1"
    assert doc["record_type"] == "BOOK_B"
    assert doc["content_type"] == "Brochures"
    assert doc["born_digital"] == 1
    assert doc["title"] == "Synthetic title"
    assert doc["subtitle"] == "a subtitle"
    assert doc["author_statement"] == "Jane Doe"
    assert doc["authors"] == ["Doe, Jane", "Roe, Richard"]
    assert doc["author_count"] == 2
    assert (doc["year"], doc["year_source"]) == (2021, "imprint")
    assert doc["publisher"] == "Example Press"
    assert doc["place"] == "Lausanne"
    assert doc["language"] == "fre"
    assert doc["series"] == "Example series"
    assert doc["series_number"] == "7"
    assert doc["pages"] == 120
    assert doc["pdf_url"].endswith("/files/a.pdf")
    assert (doc["file_uuid"], doc["size_hint"], doc["pdf_count"]) == ("uuid-1", 1409408, 1)


def test_scan_is_not_born_digital():
    fields = [f for f in DLN_FIELDS if f[2] != [("a", "Natifs numériques")]]
    assert marc.parse(record(fields=fields))["born_digital"] == 0


def test_rda_264_imprint_fallback():
    doc = marc.parse(record(drop=("260",), extra=[("264", " 1", [("a", "Genève :"), ("b", "Pub"), ("c", "©2019")])]))
    assert (doc["place"], doc["publisher"], doc["year"]) == ("Genève", "Pub", 2019)


@pytest.mark.parametrize(
    ("date_raw", "fixed", "expected"),
    [
        ("[2020]", "", (2020, "imprint")),
        ("[date de publication non identifiée]", "210101s2018    sz", (2018, "008")),
        ("[date de publication non identifiée]", "210101nuuuu    sz", (None, None)),
        (None, None, (None, None)),
    ],
)
def test_publication_year(date_raw, fixed, expected):
    assert marc.publication_year(date_raw, fixed) == expected


def test_language_falls_back_to_008():
    assert marc.parse(record(drop=("041",), fixed="210101s2021    sz            000 0 ger d"))["language"] == "ger"
