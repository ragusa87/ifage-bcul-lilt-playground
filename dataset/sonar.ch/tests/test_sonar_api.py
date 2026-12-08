import sonar_api
from extent import parse_pages
from tests.fixtures import metadata, pdf_file


def test_parse_document_keeps_open_pdf():
    doc, reason = sonar_api.parse_document(metadata())
    assert reason is None
    assert doc["pid"] == "1001"
    assert doc["kind_label"] == "doctoral thesis"
    assert doc["is_article"] == 0
    assert (doc["title"], doc["subtitle"]) == ("Un titre", "un sous-titre")
    assert doc["authors"] == ["Jeanne Dupont"]
    assert doc["author_count"] == 1
    assert doc["language"] == "fre" and doc["languages"] == ["fre", "ger"]
    assert doc["year"] == 2026 and doc["date_raw"] == "2026-03-01"
    assert (doc["publisher"], doc["place"]) == ("Academic Press", "Fribourg")
    assert (doc["series"], doc["series_number"]) == ("Travaux de recherche", "n° 30")
    assert doc["pages"] == 212
    assert doc["organisations"] == ["unifr"]
    assert doc["license"] == "CC BY"
    assert doc["pdf_key"] == "these finale.pdf"
    assert doc["pdf_url"] == "https://sonar.ch/documents/1001/files/these%20finale.pdf"
    assert doc["thumbnail_url"] == "https://sonar.ch/documents/1001/files/these%20finale-pdf.jpg"
    assert doc["swisscovery_id"] == "991000000000005501"


def test_parse_document_skip_reasons():
    cases = {
        "no_file": [{"key": "x.txt", "type": "fulltext"}],
        "not_pdf": [pdf_file(key="data.zip")],
        "external": [pdf_file(links={"external": "https://example.org/x.pdf", "download": None})],
        "restricted": [pdf_file(restriction={"restricted": True, "date": "2030-01-01"})],
    }
    for reason, files in cases.items():
        assert sonar_api.parse_document(metadata(_files=files)) == (None, reason)
    assert sonar_api.parse_document(metadata(_files=[]))[1] == "no_file"


def test_parse_document_picks_open_pdf_among_restricted():
    files = [pdf_file(key="a.pdf", order=1, restriction={"restricted": True}), pdf_file(key="b.pdf", order=2)]
    doc, _ = sonar_api.parse_document(metadata(_files=files))
    assert doc["pdf_key"] == "b.pdf"


def test_parse_document_article_and_unknown_kind():
    assert sonar_api.parse_document(metadata(documentType="coar:c_6501"))[0]["is_article"] == 1
    doc, _ = sonar_api.parse_document(metadata(documentType="coar:c_zzzz"))
    assert doc["kind_label"] == "coar:c_zzzz"


def test_parse_document_minimal_record():
    doc, _ = sonar_api.parse_document({"pid": 7, "_files": [pdf_file()]})
    assert doc["pid"] == "7"
    assert doc["kind"] == "unknown"
    assert doc["title"] is None and doc["authors"] == [] and doc["year"] is None and doc["swisscovery_id"] is None
    assert doc["series"] is None and doc["series_number"] is None


def test_authors_fall_back_to_editors():
    contribution = [{"role": ["edt"], "agent": {"preferred_name": "Schmid, Anna"}}]
    assert sonar_api.parse_authors({"contribution": contribution}) == ["Anna Schmid"]


def test_parse_series():
    assert sonar_api.parse_series({}) == {"series": None, "series_number": None}
    assert sonar_api.parse_series({"series": [{"name": "Cahiers"}]}) == {"series": "Cahiers", "series_number": None}
    series = [{"name": " ", "number": "1"}, {"name": "Cahiers", "number": " 12 "}]
    assert sonar_api.parse_series({"series": series}) == {"series": "Cahiers", "series_number": "12"}


def test_natural_name():
    assert sonar_api.natural_name("Dupont, Jeanne") == "Jeanne Dupont"
    assert sonar_api.natural_name("Université de Fribourg") == "Université de Fribourg"
    assert sonar_api.natural_name("Doe, ") == "Doe"


def test_parse_pages():
    assert parse_pages("XII, 212 p.") == 212
    assert parse_pages("1 Online-Ressource (180 Seiten)") == 180
    assert parse_pages("45 pages") == 45
    assert parse_pages("1 vol.") is None
    assert parse_pages(None) is None


def test_list_url():
    url = sonar_api.list_url(3, document_type="coar:c_db06", language=None)
    assert url == "https://sonar.ch/api/documents/?document_type=coar%3Ac_db06&size=100&page=3"


def test_kind_slices_stay_under_result_cap():
    buckets = [{"key": "coar:c_7a1f", "doc_count": 6083}, {"key": "coar:c_2f33", "doc_count": 298}, {"key": "big", "doc_count": 25000}]
    slices = {s.name: s for s in sonar_api.build_kind_slices(buckets)}
    assert slices["kind=coar:c_7a1f"].pages == list(range(1, 62))
    assert slices["kind=coar:c_2f33"].pages == [1, 2, 3]
    assert max(slices["kind=big"].pages) * sonar_api.PAGE_SIZE <= sonar_api.RESULT_CAP
    assert all(s.quota is None and not s.is_article for s in slices.values())


def test_article_slices_are_seeded_and_quota_bound():
    totals = {"fre": 1795, "ger": 2167, "ita": 0}
    quotas = {"fre": 1000, "ger": 300, "ita": 200}
    first = sonar_api.build_article_slices(totals, quotas, seed=42)
    second = sonar_api.build_article_slices(totals, quotas, seed=42)
    other = sonar_api.build_article_slices(totals, quotas, seed=1)
    assert [s.name for s in first] == ["article lang=fre", "article lang=ger"]
    assert [s.pages for s in first] == [s.pages for s in second]
    assert first[0].pages != other[0].pages
    assert sorted(first[0].pages) == list(range(1, 19))
    assert first[0].quota == 1000 and first[0].is_article
    assert first[0].params == {"document_type": "coar:c_6501", "language": "fre"}
