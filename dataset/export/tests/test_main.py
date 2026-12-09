import sqlite3

import main
from tests.fixtures import make_db, make_pdf, sonar


def test_locate_end_to_end(tmp_path, monkeypatch):
    db = tmp_path / "sonar.db"
    make_db(str(db), [
        {"pid": "1", "title": "Les oiseaux du lac", "authors": ["Marie Curie"], "year": 2019, "ocr": ("skipped", None)},
        {"pid": "2", "title": "Absent", "ocr": ("failed", None)},
        {"pid": "3", "title": "Broken", "ocr": ("skipped", None)},
        {"pid": "4", "title": "Scan du lac", "ocr": ("done", "sonar.ch/enriched/pdf/4.pdf")},
    ]).close()
    make_pdf(tmp_path / "sonar.ch/pdf/1.pdf", [[(100, "Les oiseaux du lac"), (150, "Marie Curie")], [(700, "2019")]])
    (tmp_path / "sonar.ch/pdf/3.pdf").write_bytes(b"not a pdf")
    make_pdf(tmp_path / "sonar.ch/pdf/4.pdf", [[]])
    make_pdf(tmp_path / "sonar.ch/enriched/pdf/4.pdf", [[(100, "Scan du lac")]])
    monkeypatch.setitem(main.SOURCES, "sonar", sonar(db))

    assert main.main(["locate", "--source", "sonar", "--data-dir", str(tmp_path), "--jobs", "1"]) == 0

    conn = sqlite3.connect(db)
    docs = {(i, layer): status for i, layer, status in conn.execute("SELECT id, layer, status FROM label_docs")}
    assert docs == {("1", "raw"): "located", ("2", "raw"): "skipped", ("2", "enriched"): "skipped",
                    ("3", "raw"): "failed", ("4", "raw"): "located", ("4", "enriched"): "located"}
    found = conn.execute("SELECT id, layer, field, page, page_from_end FROM label_locations ORDER BY id, field").fetchall()
    assert found == [("1", "raw", "author", 1, 2), ("1", "raw", "date", 2, 1), ("1", "raw", "title", 1, 2),
                     ("4", "enriched", "title", 1, 1)]
    assert main.main(["locate", "--source", "sonar", "--data-dir", str(tmp_path), "--jobs", "1"]) == 0
    assert conn.execute("SELECT COUNT(*) FROM label_locations").fetchone()[0] == 4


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
