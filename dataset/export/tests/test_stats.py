import pytest

import stats
import store
from labels import Location
from tests.fixtures import make_db, sonar


def loc(field, page, y0=100):
    return Location(field, field, page, 0, 1, 100.0, (0, y0, 10, y0 + 10))


@pytest.fixture
def conn():
    connection = make_db(":memory:", [
        {"pid": "1", "title": "T", "authors": ["A B"], "year": 2019, "kind": "book"},
        {"pid": "2", "title": "T", "authors": [], "year": 2020, "kind": "thesis"},
        {"pid": "3", "title": "T", "authors": ["C D"], "year": 2021, "kind": "thesis"},
    ])
    connection.executescript(store.SCHEMA)
    store.save(connection, "sonar", "1", "located", pages=20, layer="raw",
               locations=[loc("title", 1), loc("title", 7), loc("author", 1, 500), loc("date", 20, 900)])
    store.save(connection, "sonar", "2", "located", pages=5, layer="enriched", locations=[loc("title", 3, 800)])
    store.save(connection, "sonar", "3", "located", pages=30, layer="raw", locations=[loc("date", 12)])
    stats.ensure_views(connection, sonar(":memory:").meta_sql)
    return connection


def test_found_rates(conn):
    rows = {r["field"]: (r["labelled"], r["found"]) for r in stats.found_rates(conn, "sonar")}
    assert rows == {"author": (2, 1), "date": (3, 2), "title": (3, 2)}
    by_kind = {(r["field"], r["kind"]): r["found"] for r in stats.found_rates(conn, "sonar", "kind")}
    assert by_kind[("title", "thesis")] == 1


def test_histograms(conn):
    assert stats.histogram(conn, "label_first_page", "page", "sonar")["date"] == {11: 2}
    assert stats.histogram(conn, "label_last_page", "from_end", "sonar")["date"] == {1: 1, 6: 1}
    assert stats.histogram(conn, "label_first_position", "band", "sonar")["title"] == {"top": 1, "bottom": 1}
    assert stats.histogram(conn, "label_match_counts", "matches", "sonar")["title"] == {"1": 1, "2": 1}


def test_window_coverage(conn):
    title = stats.window(conn, "sonar", "title")
    assert title[(1, 0)] == (2, 1) and title[(3, 0)] == (2, 2)
    date = stats.window(conn, "sonar", "date")
    assert date[(10, 0)] == (2, 0) and date[(10, 1)] == (2, 1) and date[(15, 1)] == (2, 2)
    every = stats.window(conn, "sonar", "all")
    assert every[(1, 1)] == (3, 1) and every[(3, 1)] == (3, 2) and every[(15, 1)] == (3, 3)


def test_views_split_by_layer(conn):
    rows = conn.execute("SELECT layer, field, page, docs FROM label_first_page ORDER BY layer, field").fetchall()
    assert [tuple(r) for r in rows] == [("enriched", "title", 3, 1), ("raw", "author", 1, 1), ("raw", "date", 11, 2),
                                        ("raw", "title", 1, 1)]
    window = conn.execute(
        "SELECT layer, found, covered FROM label_window WHERE field = 'title' AND first_n = 1 AND last_m = 0 ORDER BY layer")
    assert [tuple(r) for r in window] == [("enriched", 1, 0), ("raw", 1, 1)]


def test_best_prefers_the_ocr_layer(conn):
    conn.execute("INSERT INTO documents (pid, title, authors, year, kind_label, language) VALUES ('9', 'T', '[]', NULL, 'book', 'fre')")
    store.save(conn, "sonar", "9", "located", pages=4, layer="raw", locations=[])
    store.save(conn, "sonar", "9", "located", pages=4, layer="enriched", locations=[loc("title", 2)])
    stats.ensure_views(conn, sonar(":memory:").meta_sql)
    rows = conn.execute("SELECT layer, has_ocr, best, first_page FROM label_first WHERE id = '9' AND field = 'title' ORDER BY layer")
    assert [tuple(r) for r in rows] == [("enriched", 1, 1, 2), ("raw", 1, 0, None)]
    assert tuple(conn.execute("SELECT has_ocr, best FROM label_first WHERE id = '1' AND field = 'title'").fetchone()) == (0, 1)
    title = {r["field"]: (r["labelled"], r["found"]) for r in stats.found_rates(conn, "sonar")}["title"]
    assert title == (4, 3)
    by_layer = {(r["field"], r["layer"]): r["found"] for r in stats.found_rates(conn, "sonar", "layer")}
    assert by_layer[("title", "raw")] == 1 and by_layer[("title", "enriched")] == 2
