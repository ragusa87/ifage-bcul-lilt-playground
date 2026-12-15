import sqlite3
from collections import Counter

import cache
import labelcache
from app import labels_data, source_label_parts
from sources import load_sources
from tests.fixtures import make_db, write_config

PARTS = {
    "found": {"title": Counter(labelled=3, found=2)},
    "first_page": {"title": Counter({1: 2, 5: 1})},
    "window": {("title", 5, 3): Counter(found=2, covered=2)},
    "heatmap": {"date": Counter({(0, 9): 4})},
}


def test_encode_decode_round_trip():
    assert labelcache.decode(labelcache.encode(PARTS)) == PARTS


def test_load_needs_the_table_and_the_same_stamp():
    conn = sqlite3.connect(":memory:")
    assert labelcache.load(conn, "s", "best", (1, "t")) is None
    labelcache.store(conn, "s", "best", (1, "t"), PARTS)
    assert labelcache.load(conn, "s", "best", (1, "t")) == PARTS
    assert labelcache.load(conn, "s", "best", (2, "t")) is None
    assert labelcache.load(conn, "s", "raw", (1, "t")) is None


def _sonar(tmp_path):
    make_db(tmp_path / "sonar.db", "sonar").close()
    return load_sources(write_config(tmp_path / "sources.toml", {"sonar": "sonar.db"}), tmp_path)["sonar"]


def test_fill_stores_every_view_and_labels_data_reads_it(tmp_path):
    source = _sonar(tmp_path)
    assert labels_data([source])["uncached"] == ["sonar"]
    assert cache.fill(source) == 4
    conn = sqlite3.connect(source.db)
    expected = source_label_parts(conn, "sonar")
    conn.execute("UPDATE label_found SET found = 0")
    conn.commit()
    data = labels_data([source])
    assert data["uncached"] == [] and data["found"]["title"] == expected["found"]["title"]


def test_new_locate_run_makes_stored_stats_stale(tmp_path):
    source = _sonar(tmp_path)
    cache.fill(source)
    conn = sqlite3.connect(source.db)
    conn.execute("INSERT INTO label_docs VALUES ('sonar', '5', 'raw', 'located', 't4')")
    conn.commit()
    assert labels_data([source])["uncached"] == ["sonar"]
