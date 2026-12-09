import json
import sqlite3

import store
from labels import Location


def test_save_replaces_locations_and_tracks_located():
    conn = store.connect(":memory:")
    loc = Location("title", "title", 2, 0, 3, 95.0, (1, 2, 3, 4))
    store.save(conn, "sonar", "1", "located", pages=10, layer="raw", params={"v": 1}, locations=[loc, loc])
    store.save(conn, "sonar", "1", "located", pages=10, layer="raw", params={"v": 1}, locations=[loc])
    store.save(conn, "sonar", "2", "skipped", layer="enriched", reason="ocr_pending")
    store.save(conn, "sonar", "1", "located", pages=10, layer="enriched", params={"v": 1}, locations=[loc])
    rows = conn.execute("SELECT * FROM label_locations").fetchall()
    assert len(rows) == 2
    assert (rows[0]["page"], rows[0]["page_from_end"], rows[0]["x1"]) == (2, 9, 3)
    assert store.located_ids(conn, "sonar") == {("1", "raw"), ("1", "enriched")}
    doc = conn.execute("SELECT * FROM label_docs WHERE id = '1' AND layer = 'raw'").fetchone()
    assert json.loads(doc["params"]) == {"v": 1}


def test_connect_migrates_single_layer_tables(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
    CREATE TABLE label_docs (source TEXT NOT NULL, id TEXT NOT NULL, status TEXT NOT NULL, reason TEXT, pages INTEGER,
      layer TEXT, params TEXT, located_at TEXT NOT NULL, PRIMARY KEY (source, id));
    CREATE TABLE label_locations (source TEXT NOT NULL, id TEXT NOT NULL, field TEXT NOT NULL, target TEXT NOT NULL,
      page INTEGER NOT NULL, page_from_end INTEGER NOT NULL, x0 INTEGER NOT NULL, y0 INTEGER NOT NULL,
      x1 INTEGER NOT NULL, y1 INTEGER NOT NULL, score REAL NOT NULL, word_start INTEGER NOT NULL, word_end INTEGER NOT NULL);
    CREATE VIEW label_first AS SELECT * FROM label_docs;
    INSERT INTO label_docs VALUES ('sonar', '1', 'located', NULL, 3, 'raw', NULL, 't'),
                                  ('sonar', '2', 'skipped', 'ocr_pending', NULL, NULL, NULL, 't');
    INSERT INTO label_locations VALUES ('sonar', '1', 'title', 'title', 1, 3, 0, 0, 1, 1, 99.0, 0, 2);
    """)
    conn.close()
    conn = store.connect(str(path))
    rows = conn.execute("SELECT id, layer, status FROM label_docs ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [("1", "raw", "located"), ("2", "enriched", "skipped")]
    assert [tuple(r) for r in conn.execute("SELECT id, layer, field FROM label_locations")] == [("1", "raw", "title")]
    assert store.primary_key(conn, "label_docs") == ["source", "id", "layer"]
    assert conn.execute("SELECT name FROM sqlite_master WHERE type = 'view'").fetchall() == []
    store.connect(str(path))


def test_prune_drops_layers_that_no_longer_apply():
    conn = store.connect(":memory:")
    loc = Location("title", "title", 1, 0, 1, 99.0, (0, 0, 1, 1))
    store.save(conn, "sonar", "1", "located", pages=2, layer="raw", locations=[loc])
    store.save(conn, "sonar", "1", "skipped", layer="enriched", reason="ocr_pending")
    store.save(conn, "other", "1", "skipped", layer="enriched", reason="ocr_pending")
    conn.commit()
    assert store.prune(conn, "sonar", {("1", "raw")}) == 1
    assert store.located_ids(conn, "sonar") == {("1", "raw")}
    assert conn.execute("SELECT COUNT(*) FROM label_docs").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM label_locations").fetchone()[0] == 1


def test_export_documents_lifecycle():
    conn = store.connect(":memory:")
    store.create_export(conn, "sonar", "s1", input_version="v1", strategy="group", params={"a": 1}, seed=42,
                        assignments=[store.Assignment("2", "train", "g1", "raw", 3),
                                     store.Assignment("10", "test", "g2", "enriched", None, True)])
    assert store.get_export(conn, "sonar", "s1")["input_version"] == "v1"
    assert [r["id"] for r in store.export_documents(conn, "sonar", "s1", "pending")] == ["2", "10"]
    store.mark_built(conn, "sonar", "s1", "2", file="f/2.parquet", sha256="x", pages=3, windows=4)
    store.mark_failed(conn, "sonar", "s1", "10", "boom")
    store.mark_export_uploaded(conn, "sonar", "s1")
    rows = {r["id"]: r for r in store.export_documents(conn, "sonar", "s1")}
    assert (rows["2"]["status"], rows["2"]["windows"], rows["2"]["uploaded_at"] is not None) == ("built", 4, True)
    assert (rows["10"]["status"], rows["10"]["pinned"], rows["10"]["uploaded_at"]) == ("failed", 1, None)


def test_pins():
    conn = store.connect(":memory:")
    store.add_pins(conn, "sonar", ["1", "2"], "hand-checked")
    store.remove_pins(conn, "sonar", ["2"])
    assert store.pinned_ids(conn, "sonar") == {"1"}


def test_connect_drops_single_file_exports(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE exports (source TEXT, name TEXT, path TEXT)")
    conn.close()
    conn = store.connect(str(path))
    assert "input_version" in {r[1] for r in conn.execute("PRAGMA table_info(exports)")}
