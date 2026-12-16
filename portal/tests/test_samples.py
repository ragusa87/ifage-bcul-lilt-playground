import json
import sqlite3

import samples
from samples import SampleSource, SplitSamples


def make_db(path, reviewed=True):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE exports (source TEXT, name TEXT, created_at TEXT);
        CREATE TABLE export_documents (source TEXT, export TEXT, id TEXT, split TEXT, layer TEXT, status TEXT);
        CREATE TABLE label_documents (id TEXT, title TEXT, subtitle TEXT, authors TEXT, year INTEGER);
    """)
    conn.executemany("INSERT INTO exports VALUES (?, ?, ?)", [("s", "e1", "2026-01-01"), ("s", "e2", "2026-02-01")])
    conn.executemany("INSERT INTO export_documents VALUES (?, ?, ?, ?, ?, ?)", [
        ("s", "e1", "a", "val", "raw", "built"), ("s", "e1", "b", "val", "enriched", "built"),
        ("s", "e1", "c", "val", "raw", "failed"), ("s", "e1", "d", "test", "raw", "built")])
    conn.executemany("INSERT INTO label_documents VALUES (?, ?, ?, ?, ?)", [
        ("a", "Main", "Sub", json.dumps(["Ann"]), 2001), ("b", "Other", None, None, None),
        ("c", "X", None, None, None), ("d", "Y", None, None, None)])
    if reviewed:
        conn.execute("CREATE TABLE review_labels (source TEXT, id TEXT, title TEXT, subtitle TEXT, authors TEXT, "
                     "year INTEGER)")
        conn.execute("INSERT INTO review_labels VALUES ('s', 'b', 'Fixed', NULL, '[\"Bo\"]', 1999)")
    conn.commit()
    conn.close()


def provider(tmp_path, **kwargs):
    make_db(tmp_path / "s.db", **kwargs)
    source = SampleSource("s", tmp_path / "s.db", "raw", "enriched")
    missing = SampleSource("m", tmp_path / "missing.db", "raw", "enriched")
    return SplitSamples({"s": source, "m": missing}, tmp_path)


def pdf(tmp_path, folder, doc_id):
    (tmp_path / folder).mkdir(exist_ok=True)
    (tmp_path / folder / f"{doc_id}.pdf").write_bytes(b"%PDF")
    return tmp_path / folder / f"{doc_id}.pdf"


def test_options_lists_sources_with_exports_newest_first(tmp_path):
    assert provider(tmp_path).options() == {"sources": {"s": ["e2", "e1"]}, "splits": ["val", "test", "train"]}


def test_documents_of_a_split_with_reviewed_labels_first(tmp_path):
    pdf(tmp_path, "raw", "a")
    docs = provider(tmp_path).documents("s", "e1", "val")
    assert [d["id"] for d in docs] == ["a", "b"]
    assert docs[0]["expected"] == {"title": "Main : Sub", "authors": ["Ann"], "year": 2001}
    assert docs[0]["available"] and not docs[0]["reviewed"]
    assert docs[1]["expected"] == {"title": "Fixed", "authors": ["Bo"], "year": 1999}
    assert docs[1]["reviewed"] and not docs[1]["available"]


def test_documents_without_review_table(tmp_path):
    assert provider(tmp_path, reviewed=False).documents("s", "e1", "val")[1]["expected"]["title"] == "Other"


def test_unknown_source_split_or_missing_db_is_none(tmp_path):
    p = provider(tmp_path)
    assert p.documents("m", "e1", "val") is None and p.documents("x", "e1", "val") is None
    assert p.documents("s", "e1", "nope") is None


def test_pdf_prefers_the_export_layer_then_raw(tmp_path):
    p = provider(tmp_path)
    assert p.pdf("s", "e1", "b") is None
    raw = pdf(tmp_path, "raw", "b")
    assert p.pdf("s", "e1", "b") == (raw, "raw") and p.pdf("s", "e1", "a") is None
    enriched = pdf(tmp_path, "enriched", "b")
    assert p.pdf("s", "e1", "b") == (enriched, "enriched")
    pdf(tmp_path, "enriched", "a")
    assert p.pdf("s", "e1", "a") is None


def test_pdf_rejects_unsafe_ids_and_unknown_documents(tmp_path):
    p = provider(tmp_path)
    pdf(tmp_path, "raw", "zz")
    assert p.pdf("s", "e1", "../x") is None and p.pdf("s", "e1", "zz") is None and p.pdf("x", "e1", "a") is None


def test_no_data_dir_means_nothing_available(tmp_path):
    make_db(tmp_path / "s.db")
    p = SplitSamples({"s": SampleSource("s", tmp_path / "s.db", "raw", "enriched")}, None)
    assert not any(d["available"] for d in p.documents("s", "e1", "val")) and p.pdf("s", "e1", "a") is None


def test_labels_joins_title_and_subtitle():
    assert samples.labels(None, None, None, None) == {"title": None, "authors": [], "year": None}
