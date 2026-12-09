import sqlite3
from collections import Counter

import queries
from tests.fixtures import make_db


def test_ocr_summary(tmp_path):
    conn = make_db(tmp_path / "s.db")
    summary = queries.ocr_summary(conn, "sonar", "documents")
    assert summary["documents"] == 5
    assert summary["statuses"] == Counter(done=3, failed=1, pending=1)
    assert summary["classes"] == Counter(scanned=2, mixed=2)
    assert (summary["pages"], summary["pages_ocred"]) == (43, 18)
    assert (summary["rotated_documents"], summary["rotated_pages"], summary["rotation_unknown"]) == (1, 2, 1)
    assert queries.ocr_summary(conn, "other", "documents")["statuses"] == Counter(pending=5)


def test_ocr_summary_without_ocr_tables():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE documents (pid TEXT)")
    conn.execute("INSERT INTO documents VALUES ('1')")
    summary = queries.ocr_summary(conn, "sonar", "documents")
    assert summary["statuses"] == Counter(pending=1) and summary["rotated_pages"] == 0


def test_ocr_summary_before_rotation_columns():
    conn = sqlite3.connect(":memory:")
    conn.executescript("CREATE TABLE documents (pid TEXT); CREATE TABLE ocr_runs (source TEXT, id TEXT, status TEXT, "
                       "classification TEXT, pages INTEGER, pages_ocred INTEGER, duration_s REAL);")
    conn.execute("INSERT INTO ocr_runs VALUES ('sonar', '1', 'done', 'scanned', 3, 3, 1.0)")
    assert queries.ocr_summary(conn, "sonar", "documents")["rotated_pages"] == 0
    assert queries.rotated_documents(conn, "sonar") == []


def test_rotated_documents_and_failures(tmp_path):
    conn = make_db(tmp_path / "s.db")
    conn.row_factory = sqlite3.Row
    rotated = queries.rotated_documents(conn, "sonar")
    assert [(d["id"], d["pages_rotated"], d["rotated_pages"]) for d in rotated] == [("1", 2, [[1, 90], [4, 270]])]
    failed = queries.failures(conn, "sonar")
    assert [(f["id"], f["error"], f["source"], f["blacklisted"]) for f in failed] == [
        ("4", "OcrError: boom", "sonar", "ocr_output_invalid")]
    assert queries.blacklist_reasons(conn, "sonar") == Counter(ocr_output_invalid=1)
    assert [(b["id"], b["reason"], b["detail"]) for b in queries.blacklisted_documents(conn, "sonar")] == [
        ("4", "ocr_output_invalid", "exited with 4")]
    conn.execute("DROP TABLE blacklist")
    assert queries.failures(conn, "sonar")[0]["blacklisted"] is None
    assert queries.blacklist_reasons(conn, "sonar") == Counter()
    assert queries.blacklisted_documents(conn, "sonar") == []


def test_label_queries(tmp_path):
    conn = make_db(tmp_path / "s.db")
    assert queries.label_statuses(conn, "sonar") == Counter(located=3, skipped=1)
    assert queries.label_statuses(conn, "sonar", "enriched") == Counter(located=1)
    assert queries.has_label_views(conn)
    assert queries.found_rates(conn, "sonar")["date"] == Counter(labelled=2, found=1)
    assert queries.histogram(conn, "label_first_page", "page", "sonar") == {"title": Counter({1: 2}), "date": Counter({3: 1})}
    assert queries.window(conn, "sonar") == {
        ("all", 1, 0): Counter(found=2, covered=1), ("all", 1, 1): Counter(found=2, covered=2),
        ("title", 1, 0): Counter(found=2, covered=2),
    }
    heat = queries.heatmap(conn, "sonar")
    assert heat["title"] == Counter({(1, 5): 1, (1, 4): 1})
    assert heat["date"] == Counter({(9, 4): 1})


def test_label_views_missing(tmp_path):
    conn = make_db(tmp_path / "s.db", views=False)
    assert not queries.has_label_views(conn)


def test_merge():
    merged = queries.merge([{"title": Counter(found=1)}, {"title": Counter(found=2), "date": Counter(found=1)}])
    assert merged == {"title": Counter(found=3), "date": Counter(found=1)}


def test_views_compare_original_and_ocr(tmp_path):
    conn = make_db(tmp_path / "s.db")
    assert queries.found_rates(conn, "sonar", "raw")["title"] == Counter(labelled=2, found=1)
    assert queries.found_rates(conn, "sonar", "raw_ocred")["title"] == Counter(labelled=1, found=0)
    assert queries.found_rates(conn, "sonar", "enriched")["title"] == Counter(labelled=1, found=1)
    assert queries.window(conn, "sonar", "raw_ocred") == {("all", 1, 0): Counter(found=0, covered=0)}
    assert queries.heatmap(conn, "sonar", "raw") == {"title": Counter({(1, 5): 1}), "date": Counter({(9, 4): 1})}
    assert queries.heatmap(conn, "sonar", "enriched") == {"title": Counter({(1, 4): 1})}
    assert queries.view_filter("raw_ocred", "f.") == (" AND f.layer = ? AND f.has_ocr = ?", ["raw", 1])
