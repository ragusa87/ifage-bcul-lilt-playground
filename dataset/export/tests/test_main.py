import sqlite3

import main
import sources
from sources import SONAR_META, Source
from tests.fixtures import make_db, make_pdf


def test_locate_end_to_end(tmp_path, monkeypatch):
    db = tmp_path / "sonar.db"
    make_db(str(db), [
        {"pid": "1", "title": "Les oiseaux du lac", "authors": ["Marie Curie"], "year": 2019, "ocr": ("skipped", None)},
        {"pid": "2", "title": "Absent", "ocr": ("failed", None)},
        {"pid": "3", "title": "Broken", "ocr": ("skipped", None)},
    ]).close()
    make_pdf(tmp_path / "sonar.ch/pdf/1.pdf", [[(100, "Les oiseaux du lac"), (150, "Marie Curie")], [(700, "2019")]])
    (tmp_path / "sonar.ch/pdf/3.pdf").write_bytes(b"not a pdf")
    monkeypatch.setitem(sources.SOURCES, "sonar", Source("sonar", db, "sonar.ch/pdf", SONAR_META))
    monkeypatch.setattr(main, "SOURCES", sources.SOURCES)

    assert main.main(["locate", "--source", "sonar", "--data-dir", str(tmp_path), "--jobs", "1"]) == 0

    conn = sqlite3.connect(db)
    docs = dict(conn.execute("SELECT id, status FROM label_docs").fetchall())
    assert docs == {"1": "located", "2": "skipped", "3": "failed"}
    found = conn.execute("SELECT field, page, page_from_end FROM label_locations ORDER BY field").fetchall()
    assert found == [("author", 1, 2), ("date", 2, 1), ("title", 1, 2)]
    assert main.main(["locate", "--source", "sonar", "--data-dir", str(tmp_path), "--jobs", "1"]) == 0
    assert conn.execute("SELECT COUNT(*) FROM label_locations").fetchone()[0] == 3


def test_stats_runs_on_located_docs(tmp_path, monkeypatch, capsys):
    test_locate_end_to_end(tmp_path, monkeypatch)
    assert main.main(["stats", "--source", "sonar"]) == 0
    out = capsys.readouterr().out
    assert "Labels found in the PDF" in out and "first N + last M" in out


def test_locate_never_leaves_a_write_transaction_open(tmp_path, monkeypatch):
    seen = []
    real_save = main.store.save

    def spy(conn, *args, **kwargs):
        seen.append(conn.in_transaction)
        real_save(conn, *args, **kwargs)

    monkeypatch.setattr(main.store, "save", spy)
    test_locate_end_to_end(tmp_path, monkeypatch)
    assert seen and not any(seen)
