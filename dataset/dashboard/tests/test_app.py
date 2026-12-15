import sqlite3

import pytest

from app import create_app, labels_data
from ifage_common.window import PageWindow
from sources import CONFIG, connect, load_sources
from tests.fixtures import make_db, write_config


@pytest.fixture
def sources(tmp_path):
    make_db(tmp_path / "sonar.db", "sonar").close()
    make_db(tmp_path / "other.db", "other", views=False).close()
    config = write_config(tmp_path / "sources.toml",
                          {"sonar": "sonar.db", "other": "other.db", "absent": "missing.db"})
    return load_sources(config, tmp_path)


@pytest.fixture
def client(sources, tmp_path):
    (tmp_path / "data/sonar/pdf").mkdir(parents=True)
    (tmp_path / "data/sonar/pdf/1.pdf").write_bytes(b"%PDF-1.4 synthetic")
    (tmp_path / "data/other/pdf").mkdir(parents=True)
    (tmp_path / "data/other/pdf/1.pdf").write_bytes(b"%PDF-1.4 synthetic")
    return create_app(sources, tmp_path / "data").test_client()


def test_load_sources_and_connect(sources, tmp_path):
    assert list(sources) == ["sonar", "other", "absent"]
    assert sources["sonar"].db == tmp_path / "sonar.db"
    assert connect(sources["absent"]) is None
    conn = connect(sources["sonar"])
    with pytest.raises(Exception):
        conn.execute("CREATE TABLE x (a)")


def test_load_sources_rejects_bad_table(tmp_path):
    config = tmp_path / "sources.toml"
    config.write_text('[a]\ndb = "a.db"\ntable = "x; DROP"\nraw_dir = "a"\nenriched_dir = "b"\n')
    with pytest.raises(ValueError):
        load_sources(config, tmp_path)


def test_repo_config_lists_every_source():
    assert {"sonar", "doab"} <= set(load_sources(CONFIG))


def test_pipeline_all_sources(client):
    html = client.get("/pipeline").get_data(as_text=True)
    assert "no DB yet" in html
    assert html.count("OcrError: boom") == 2
    assert "p1 90°, p4 270°" not in html and "/pipeline/rotated" in html
    assert "p1 90°, p4 270°" in client.get("/pipeline/rotated").get_data(as_text=True)
    assert "just ocr rotations" in html
    assert "ocr_output_invalid 2" in html
    assert "Blacklisted documents (2)" in html
    assert "Blacklisted documents (1)" in client.get("/pipeline?source=sonar").get_data(as_text=True)


def test_pipeline_filtered_by_source(client):
    html = client.get("/pipeline?source=sonar").get_data(as_text=True)
    assert html.count("OcrError: boom") == 1
    assert "no DB yet" not in html
    assert '<option value="sonar" selected>' in html
    assert client.get("/pipeline?source=unknown").status_code == 200


def test_labels_page(client):
    html = client.get("/labels").get_data(as_text=True)
    assert "No stats views yet for other" in html
    assert "First match page" in html and "+ last 1" in html
    sonar_only = client.get("/labels?source=sonar").get_data(as_text=True)
    assert "No stats views yet" not in sonar_only
    assert client.get("/labels?source=absent").status_code == 200


def test_pdf_route(client):
    response = client.get("/pdf/sonar/raw/1")
    assert response.status_code == 200 and response.data.startswith(b"%PDF")
    assert client.get("/pdf/sonar/enriched/1").status_code == 404
    assert client.get("/pdf/sonar/raw/..%2F..%2Fsecret").status_code == 404
    assert client.get("/pdf/sonar/other/1").status_code == 404
    assert client.get("/pdf/unknown/raw/1").status_code == 404


def test_every_source_gets_pdf_links(client):
    html = client.get("/pipeline/rotated").get_data(as_text=True)
    assert "/pdf/sonar/raw/1" in html
    assert client.get("/pdf/other/raw/1").status_code == 200


def test_labels_cache_refreshes_when_locate_writes(sources, tmp_path):
    cache = {}
    first = labels_data([sources["sonar"]], cache)
    assert first["found"]["title"]["found"] == 2 and len(cache) == 1
    conn = sqlite3.connect(tmp_path / "sonar.db")
    conn.execute("UPDATE label_found SET found = 0 WHERE field = 'title'")
    conn.commit()
    assert labels_data([sources["sonar"]], cache)["found"]["title"]["found"] == 2
    conn.execute("INSERT INTO label_docs VALUES ('sonar', '5', 'raw', 'located', 't4')")
    conn.commit()
    assert labels_data([sources["sonar"]], cache)["found"]["title"]["found"] == 0


def test_labels_page_has_a_coverage_grid_per_field(client):
    html = client.get("/labels?source=sonar").get_data(as_text=True)
    assert html.count("<th>first N</th>") == 4
    assert "100.0%" in html and "50.0%" in html


def test_shade():
    from app import shade
    assert shade(0, 0) == 0.0 and shade(80, 100) == 0.0 and shade(100, 100) == 0.45


def test_labels_page_outlines_the_configured_window(sources, tmp_path):
    client = create_app(sources, None, PageWindow(1, 1)).test_client()
    html = client.get("/labels?source=sonar").get_data(as_text=True)
    assert html.count('class="num chosen"') == 4
    assert "first 1 + last 1" in html


def test_labels_view_toggle(client):
    html = client.get("/labels?source=sonar&view=raw_ocred").get_data(as_text=True)
    assert 'class="on">Original PDF, OCRed documents only' in html
    assert client.get("/labels?view=nonsense").status_code == 200


def test_per_source_shows_percentages(client):
    html = client.get("/pipeline?source=sonar").get_data(as_text=True)
    assert '3<div class="pct">60.0%</div>' in html
    assert '1<div class="pct">20.0%</div>' in html


def test_standalone_header_links_its_own_pages(client):
    html = client.get("/labels").get_data(as_text=True)
    assert 'class="site"' in html and '<a href="/" class="active"' in html
    assert '<a href="/labels" class="active">Label locations</a>' in html
    assert client.get("/theme.css").mimetype == "text/css"


def test_portal_nav_replaces_the_standalone_links(sources, tmp_path):
    from ifage_common import ui

    client = create_app(sources, None, nav=ui.portal_links(), home="/").test_client()
    html = client.get("/").get_data(as_text=True)
    assert 'href="/results"' in html and 'href="/data/" class="active"' in html


def test_overview_without_browse_view_asks_for_db_pull(client):
    html = client.get("/").get_data(as_text=True)
    assert "No DB yet: run <code>just db-pull absent</code>" in html and "No browse view" in html
