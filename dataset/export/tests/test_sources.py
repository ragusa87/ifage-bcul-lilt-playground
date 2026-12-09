from labels import Labels
from sources import SONAR_META, Source, resolve_pdf, sonar_docs
from tests.fixtures import make_db, make_pdf


def test_resolve_pdf(tmp_path):
    raw = tmp_path / "sonar.ch/pdf/1.pdf"
    enriched = tmp_path / "sonar.ch/enriched/pdf/1.pdf"
    assert resolve_pdf(None, None, raw, tmp_path) == (None, None, "ocr_pending")
    assert resolve_pdf("failed", None, raw, tmp_path) == (None, None, "ocr_failed")
    assert resolve_pdf("skipped", None, raw, tmp_path) == (None, "raw", "missing_pdf")
    make_pdf(raw, [[]])
    make_pdf(enriched, [[]])
    assert resolve_pdf("skipped", None, raw, tmp_path) == (raw, "raw", None)
    assert resolve_pdf("done", "sonar.ch/enriched/pdf/1.pdf", raw, tmp_path) == (enriched, "enriched", None)


def test_sonar_docs(tmp_path):
    conn = make_db(":memory:", [
        {"pid": "10", "title": "T", "subtitle": "S", "authors": ["A B"], "year": 2019, "ocr": ("skipped", None)},
        {"pid": "9", "title": "U"},
    ])
    make_pdf(tmp_path / "sonar.ch/pdf/10.pdf", [[]])
    docs = sonar_docs(conn, Source("sonar", tmp_path / "x.db", "sonar.ch/pdf", SONAR_META), tmp_path)
    assert [d.id for d in docs] == ["9", "10"]
    assert docs[0].reason == "ocr_pending" and docs[0].pdf is None
    assert docs[1].labels == Labels("T", "S", ("A B",), 2019)
    assert docs[1].layer == "raw" and docs[1].pdf.name == "10.pdf"
