import sqlite3

from figures import bars_svg, model_lines_svg, segments, percent, spread_svg, curves_svg, lines_svg, first_match_cells, first_page_table, heatmap_svg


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


def test_lines_svg_spreads_categories_and_labels_points():
    svg = lines_svg([1, 2], {"a": ("#000", [0.0, 1.0], False)}, width=100, height=100)
    assert '<polyline points="52.0,64.0 76.0,22.0"' in svg
    assert svg.count("<circle") == 2
    assert ">0,00<" in svg and ">1,00<" in svg


def test_bars_svg_draws_one_bar_per_value_with_percent_labels():
    svg = bars_svg(["a", "b"], {"x": ("#000", [0.5, 1.0]), "y": ("#111", [0.25, 0.0])}, width=100, height=100)
    assert svg.count('rx="2" fill="#000"') == 2 + 1
    assert ">50<" in svg and ">100<" in svg and ">25<" in svg
    assert ">50%<" in svg


def test_percent_rounds_halves_up():
    assert percent(0.725) == 73
    assert percent(0.365) == 37
    assert percent(0.834) == 83


def test_curves_svg_labels_axes_and_uses_decimal_comma():
    svg = curves_svg({"a": ("#000", "", [(1, 0.0), (5, 1.0)])}, 0.0, 1.0, [0.5], fmt="{:.1f}", x_label="Époque",
                     y_label="Perte")
    assert ">Époque<" in svg and ">Perte<" in svg and "rotate(-90)" in svg
    assert ">0,5<" in svg


def test_lines_svg_titles_the_x_axis():
    svg = lines_svg([1, 2], {"a": ("#000", [0.0, 1.0], False)}, width=100, height=124, x_label="Documents")
    assert ">Documents<" in svg
    assert '<polyline points="52.0,64.0 76.0,22.0"' in svg


def test_lines_svg_y_min_and_unlabelled_series():
    svg = lines_svg([1, 2], {"a": ("#000", [0.5, 1.0], None)}, width=100, height=100, y_min=0.5)
    assert '<polyline points="52.0,64.0 76.0,22.0"' in svg
    assert ">0,75<" in svg and ">1,0<" in svg and ">0,5<" in svg
    assert ">0,50<" not in svg


def test_spread_svg_draws_each_seed_and_the_gap():
    svg = spread_svg([("a", "#000", [0.6, 0.75, 0.7])], 0.5, 1.0, width=300)
    assert svg.count('fill="#000"') == 3
    assert ">15,0 pts<" in svg
    assert ">50%<" in svg and ">100%<" in svg



def test_segments_split_on_missing_values():
    assert segments([None, 0.5, 0.6, None, 0.7]) == [[(1, 0.5), (2, 0.6)], [(4, 0.7)]]
    assert segments([None, None]) == []


def test_model_lines_svg_draws_one_line_per_panel_and_lone_points():
    models = {"a": ("#000", "info a", [0.5, 1.0], [None, 0.8]), "regex": ("#111", "info r", [None, 0.6], [None, None])}
    svg = model_lines_svg(["x", "y"], ["P1", "P2"], models, width=800, height=300, y_min=0.3)
    assert svg.count('stroke="#000" stroke-width="3"/>') == 2
    assert svg.count("<title>") == 4
    assert svg.count('r="10" fill="none" stroke="#111"') == 1
    assert ">info a<" in svg and ">P2<" in svg and ">40%<" in svg
