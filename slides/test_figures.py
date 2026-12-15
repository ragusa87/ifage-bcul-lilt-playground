import sqlite3

from figures import curves_svg, first_match_cells, first_page_table, heatmap_svg


def test_curves_svg_places_points_on_axes():
    svg = curves_svg({"a": ("#000", "", [(1, 0.0), (5, 1.0)])}, 0.0, 1.0, [0.0, 1.0], width=100, height=100)
    assert '<polyline points="62.0,64.0 84.0,12.0"' in svg
    assert svg.count("<circle") == 2


def make_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE label_first (source, id, layer, field, best);
        CREATE TABLE label_locations (source, id, layer, field, page, x0, y0, x1, y1);
        INSERT INTO label_first VALUES ('s', 'a', 'raw', 'title', 0), ('s', 'a', 'enriched', 'title', 1);
        INSERT INTO label_locations VALUES
          ('s', 'a', 'enriched', 'title', 2, 0, 0, 100, 100),
          ('s', 'a', 'enriched', 'title', 1, 900, 950, 1000, 1000),
          ('s', 'a', 'raw', 'title', 1, 0, 0, 10, 10);
    """)
    return conn


def test_first_match_cells_keeps_first_page_on_best_layer():
    cells = first_match_cells(make_db(), "s")
    assert cells["title"] == {(9, 9): 1}
    assert cells["date"] == {}


def test_heatmap_svg_scales_to_peak():
    svg = heatmap_svg({(0, 0): 4, (9, 9): 1})
    assert svg.count("<rect") == 102
    assert 'fill-opacity="1.000"' in svg
    assert 'fill-opacity="0.500"' in svg


def test_first_page_table_buckets():
    table = first_page_table({"title": {1: 3, 11: 1}, "author": {2: 1}, "date": {6: 1}})
    assert "| title | 4 | 75.0% | 0.0% | 0.0% | 0.0% | 0.0% | 25.0% |" in table
