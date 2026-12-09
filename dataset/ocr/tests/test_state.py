import sqlite3

import pytest

from state import (
    Run, StoredObject, finished_ids, init, record_object, record_rotation, record_run, runs_missing_rotation,
)


@pytest.fixture
def conn():
    conn = sqlite3.connect(":memory:")
    init(conn)
    init(conn)
    return conn


def test_record_run_upserts(conn):
    record_run(conn, Run(source="sonar", id="1", status="failed", error="boom"))
    record_run(conn, Run(source="sonar", id="1", status="done", pages=3, chars_after=42))
    rows = conn.execute("SELECT status, pages, chars_after, error FROM ocr_runs").fetchall()
    assert rows == [("done", 3, 42, None)]


def test_record_run_rejects_unknown_status(conn):
    with pytest.raises(sqlite3.IntegrityError):
        record_run(conn, Run(source="sonar", id="1", status="pending"))


def test_record_object_upserts(conn):
    obj = StoredObject("sonar", "1", "enriched", "pdf", "sonar/enriched/pdf/1.pdf", "aa", 10)
    record_object(conn, obj)
    obj.sha256, obj.size = "bb", 20
    record_object(conn, obj)
    rows = conn.execute("SELECT key, sha256, size, uploaded_at FROM objects").fetchall()
    assert rows == [("sonar/enriched/pdf/1.pdf", "bb", 20, None)]


def test_finished_ids(conn):
    record_run(conn, Run(source="sonar", id="1", status="done"))
    record_run(conn, Run(source="sonar", id="2", status="skipped"))
    record_run(conn, Run(source="sonar", id="3", status="failed"))
    record_run(conn, Run(source="other", id="4", status="done"))
    assert finished_ids(conn, "sonar", include_skipped=False) == {"1"}
    assert finished_ids(conn, "sonar", include_skipped=True) == {"1", "2"}
    assert finished_ids(conn, "sonar", include_skipped=True, include_failed=True) == {"1", "2", "3"}


def test_init_adds_rotation_columns_to_an_old_table():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE ocr_runs (source TEXT NOT NULL, id TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY (source, id))")
    conn.execute("INSERT INTO ocr_runs VALUES ('sonar', '1', 'done')")
    init(conn)
    init(conn)
    assert conn.execute("SELECT id, pages_rotated, rotated_pages FROM ocr_runs").fetchall() == [("1", None, None)]


def test_runs_missing_rotation(conn):
    record_run(conn, Run(source="sonar", id="1", status="done", output_path="e/1.pdf"))
    record_run(conn, Run(source="sonar", id="2", status="done", output_path="e/2.pdf", pages_rotated=0, rotated_pages="[]"))
    record_run(conn, Run(source="sonar", id="3", status="failed"))
    record_run(conn, Run(source="other", id="4", status="done", output_path="e/4.pdf"))
    assert runs_missing_rotation(conn, "sonar") == [("1", "e/1.pdf")]
    assert runs_missing_rotation(conn, "sonar", force=True) == [("1", "e/1.pdf"), ("2", "e/2.pdf")]
    record_rotation(conn, "sonar", "1", 1, "[[2, 90]]")
    assert runs_missing_rotation(conn, "sonar") == []
    assert conn.execute("SELECT pages_rotated, rotated_pages FROM ocr_runs WHERE id = '1'").fetchone() == (1, "[[2, 90]]")
