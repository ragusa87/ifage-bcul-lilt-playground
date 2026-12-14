import sqlite3

import pytest

from labels import Labels
from sources import CONFIG, layers_for, load_sources, source_docs
from tests.fixtures import make_db, make_pdf, sonar


def test_layers_for(tmp_path):
    raw = tmp_path / "sonar.ch/pdf/1.pdf"
    enriched = tmp_path / "sonar.ch/enriched/pdf/1.pdf"
    assert layers_for(None, None, raw, tmp_path) == [("raw", None, "missing_pdf"), ("enriched", None, "ocr_pending")]
    assert layers_for("failed", None, raw, tmp_path)[1] == ("enriched", None, "ocr_failed")
    make_pdf(raw, [[]])
    assert layers_for("skipped", None, raw, tmp_path) == [("raw", raw, None)]
    assert layers_for("done", "sonar.ch/enriched/pdf/1.pdf", raw, tmp_path) == [
        ("raw", raw, None), ("enriched", None, "missing_pdf")]
    make_pdf(enriched, [[]])
    assert layers_for("done", "sonar.ch/enriched/pdf/1.pdf", raw, tmp_path) == [
        ("raw", raw, None), ("enriched", enriched, None)]


def test_source_docs(tmp_path):
    conn = make_db(":memory:", [
        {"pid": "10", "title": "T", "subtitle": "S", "authors": ["A B"], "year": 2019, "ocr": ("skipped", None)},
        {"pid": "9", "title": "U"},
        {"pid": "11", "title": "V", "ocr": ("done", "sonar.ch/enriched/pdf/11.pdf")},
    ])
    for path in ("sonar.ch/pdf/10.pdf", "sonar.ch/pdf/11.pdf", "sonar.ch/enriched/pdf/11.pdf"):
        make_pdf(tmp_path / path, [[]])
    docs = source_docs(conn, sonar(tmp_path / "x.db"), tmp_path)
    assert [(d.key, d.reason) for d in docs] == [
        (("9", "raw"), "missing_pdf"), (("9", "enriched"), "ocr_pending"), (("10", "raw"), None),
        (("11", "raw"), None), (("11", "enriched"), None)]
    assert docs[2].labels == Labels("T", "S", ("A B",), 2019) and docs[2].pdf.name == "10.pdf"
    assert docs[4].pdf == tmp_path / "sonar.ch/enriched/pdf/11.pdf"


def test_source_docs_without_ocr_runs(tmp_path):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE label_documents (id TEXT, title TEXT, subtitle TEXT, authors TEXT, year INTEGER)")
    conn.execute("INSERT INTO label_documents VALUES ('ab12', 'T', NULL, NULL, NULL)")
    docs = source_docs(conn, sonar(tmp_path / "x.db"), tmp_path)
    assert [(d.key, d.reason) for d in docs] == [(("ab12", "raw"), "missing_pdf"), (("ab12", "enriched"), "ocr_pending")]


def test_load_sources(tmp_path):
    config = tmp_path / "sources.toml"
    config.write_text(
        '[a]\ndb = "dataset/a.db"\nraw_dir = "a/pdf"\nlabels_table = "label_documents"\n'
        '[b]\ndb = "dataset/b.db"\nraw_dir = "b/pdf"\n'
    )
    loaded = load_sources(config, tmp_path)
    assert list(loaded) == ["a"]
    assert loaded["a"].db == tmp_path / "dataset/a.db" and loaded["a"].raw_dir == "a/pdf"
    assert "FROM label_documents" in loaded["a"].meta_sql
    config.write_text('[a]\ndb = "a.db"\nraw_dir = "a/pdf"\nlabels_table = "x; DROP TABLE y"\n')
    with pytest.raises(ValueError):
        load_sources(config, tmp_path)


def test_repo_config_has_the_ocr_sources():
    assert set(load_sources(CONFIG)) == {"sonar", "patrinum", "doab"}


def test_source_docs_skips_blacklisted(tmp_path):
    conn = make_db(":memory:", [{"pid": "1", "title": "T", "ocr": ("failed", None)}, {"pid": "2", "title": "U"}])
    conn.execute("CREATE TABLE blacklist (source TEXT, id TEXT, reason TEXT)")
    conn.execute("INSERT INTO blacklist VALUES ('sonar', '1', 'ocr_output_invalid'), ('other', '2', 'manual')")
    docs = source_docs(conn, sonar(tmp_path / "x.db"), tmp_path)
    assert [(d.key, d.reason) for d in docs] == [
        (("1", "raw"), "blacklisted:ocr_output_invalid"), (("2", "raw"), "missing_pdf"), (("2", "enriched"), "ocr_pending")]
