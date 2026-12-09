import json

import store
from labels import Location


def test_save_replaces_locations_and_tracks_located():
    conn = store.connect(":memory:")
    loc = Location("title", "title", 2, 0, 3, 95.0, (1, 2, 3, 4))
    store.save(conn, "sonar", "1", "located", pages=10, layer="raw", params={"v": 1}, locations=[loc, loc])
    store.save(conn, "sonar", "1", "located", pages=10, layer="raw", params={"v": 1}, locations=[loc])
    store.save(conn, "sonar", "2", "skipped", reason="ocr_pending")
    rows = conn.execute("SELECT * FROM label_locations").fetchall()
    assert len(rows) == 1
    assert (rows[0]["page"], rows[0]["page_from_end"], rows[0]["x1"]) == (2, 9, 3)
    assert store.located_ids(conn, "sonar") == {"1"}
    doc = conn.execute("SELECT * FROM label_docs WHERE id = '1'").fetchone()
    assert json.loads(doc["params"]) == {"v": 1}
