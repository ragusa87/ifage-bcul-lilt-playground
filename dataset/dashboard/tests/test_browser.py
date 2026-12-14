import urllib.error

import pymupdf
import pytest

from app import create_app
from browser import page_links, parse_filters, pdf_state
from ifage_common import sourcedb
from sources import load_sources

SCHEMA = "CREATE TABLE IF NOT EXISTS docs (rid TEXT PRIMARY KEY, title TEXT, url TEXT, orgs TEXT, article INTEGER)"
VIEWS = [
    "CREATE VIEW download_candidates AS SELECT rid AS id, rid AS record_id, url AS pdf_url, rid AS sort_key FROM docs",
    """CREATE VIEW browse_documents AS
  SELECT d.rid AS id, 'k' AS kind, 'Kind' AS kind_label, d.title, NULL AS subtitle, '["Ada"]' AS authors,
         1 AS author_count, 'fre' AS language, 2020 AS year, NULL AS publisher, d.orgs AS groups, 10 AS pages,
         d.url AS pdf_url, NULL AS license,
         CASE WHEN f.id IS NULL THEN NULL WHEN f.error IS NULL THEN 'ok' ELSE 'error' END AS pdf_status,
         d.article AS is_article, NULL AS has_marc, CAST(d.rid AS INTEGER) AS sort_key
  FROM docs d LEFT JOIN pdf_files f ON f.id = d.rid""",
]


def make_pdf() -> bytes:
    with pymupdf.open() as doc:
        doc.new_page()
        return doc.tobytes()


def make_source_db(path):
    conn = sourcedb.open_db(path, "x", SCHEMA, VIEWS)
    conn.executemany("INSERT INTO docs VALUES (?, ?, ?, ?, ?)", [
        ("1", "Les oiseaux", "https://x/1.pdf", '["unifr"]', 0),
        ("2", "Birds", "https://x/2.pdf", '["hevs"]', 1),
    ])
    sourcedb.upsert_raw(conn, "1", "sonar_json", '{"pid": "1"}', "now")
    sourcedb.upsert_pdf_file(conn, "1", "1", "now", sha256="h", pages=1)
    sourcedb.reject(conn, "9", "restricted")
    sourcedb.log_batch(conn, "kind=k", query="q", total=3, kept=2, skipped={"restricted": 1})
    conn.commit()
    conn.close()


@pytest.fixture
def app_and_dir(tmp_path):
    make_source_db(tmp_path / "pub.db")
    make_source_db(tmp_path / "priv.db")
    (tmp_path / "sources.toml").write_text(
        '[pub]\ndb = "pub.db"\ntable = "documents"\nraw_dir = "pub/pdf"\nenriched_dir = "pub/e"\nprivate = false\nfetch = true\n'
        '[priv]\ndb = "priv.db"\ntable = "documents"\nraw_dir = "priv/pdf"\nenriched_dir = "priv/e"\nprivate = true\n')
    fetched = []

    def fetch_pdf(url):
        fetched.append(url)
        return make_pdf()

    app = create_app(load_sources(tmp_path / "sources.toml", tmp_path), tmp_path / "data", fetch_pdf=fetch_pdf)
    app.fetched = fetched
    return app, tmp_path / "data"


def test_overview_lists_charts_coverage_rejects_and_log(app_and_dir):
    client = app_and_dir[0].test_client()
    page = client.get("/sources/pub").get_data(as_text=True)
    assert "restricted" in page and "kind=k" in page and "Field coverage" in page and "Articles" in page
    assert "MARC" not in page


def test_documents_filter_and_paginate(app_and_dir):
    client = app_and_dir[0].test_client()
    page = client.get("/sources/pub/documents?article=1").get_data(as_text=True)
    assert "Birds" in page and "Les oiseaux" not in page
    assert "Les oiseaux" in client.get("/sources/pub/documents?group=unifr&pdf=ok").get_data(as_text=True)


def test_document_detail_shows_raw_and_files(app_and_dir):
    client = app_and_dir[0].test_client()
    page = client.get("/sources/pub/documents/1").get_data(as_text=True)
    assert "sonar_json" in page and "&#34;pid&#34;: &#34;1&#34;" in page and "/pdf/pub/raw/1" in page
    assert client.get("/sources/pub/documents/404").status_code == 404


def test_private_metadata_is_browsable_but_pdfs_are_not(app_and_dir):
    app, data_dir = app_and_dir
    client = app.test_client()
    page = client.get("/sources/priv/documents/1").get_data(as_text=True)
    assert "Les oiseaux" in page and "private, local only" in page and "/pdf/priv/" not in page
    (data_dir / "priv/pdf").mkdir(parents=True)
    (data_dir / "priv/pdf/1.pdf").write_bytes(make_pdf())
    assert client.get("/pdf/priv/raw/1").status_code == 404


def test_public_pdf_is_fetched_once_and_cached(app_and_dir):
    app, data_dir = app_and_dir
    client = app.test_client()
    assert client.get("/pdf/pub/raw/2").status_code == 200
    response = client.get("/pdf/pub/raw/2?download=1")
    assert "attachment" in response.headers["Content-Disposition"]
    assert app.fetched == ["https://x/2.pdf"] and (data_dir / "pub/pdf/2.pdf").exists()
    assert client.get("/pdf/pub/raw/404").status_code == 404


def test_refused_upstream_pdf_is_a_502_and_not_cached(tmp_path):
    make_source_db(tmp_path / "pub.db")
    (tmp_path / "sources.toml").write_text(
        '[pub]\ndb = "pub.db"\ntable = "documents"\nraw_dir = "pub/pdf"\nenriched_dir = "pub/e"\nprivate = false\nfetch = true\n')

    def refuse(url):
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)

    app = create_app(load_sources(tmp_path / "sources.toml", tmp_path), tmp_path / "data", fetch_pdf=refuse)
    response = app.test_client().get("/pdf/pub/raw/2")
    assert response.status_code == 502 and "HTTP 403" in response.get_data(as_text=True)
    assert not (tmp_path / "data/pub/pdf/2.pdf").exists()


def test_outdated_db_asks_for_db_pull(tmp_path):
    import sqlite3
    sqlite3.connect(tmp_path / "old.db").execute("CREATE TABLE documents (pid TEXT)").connection.close()
    (tmp_path / "sources.toml").write_text(
        '[old]\ndb = "old.db"\ntable = "documents"\nraw_dir = "o"\nenriched_dir = "e"\nprivate = false\n')
    client = create_app(load_sources(tmp_path / "sources.toml", tmp_path), None).test_client()
    response = client.get("/sources/old")
    assert response.status_code == 409 and "just db-pull old" in response.get_data(as_text=True)


def test_parse_filters_and_page_links():
    filters = parse_filters({"year_from": "1990", "year_to": "x", "has_marc": "1", "pdf": "bogus", "q": " a "})
    assert (filters.year_from, filters.year_to, filters.has_marc, filters.pdf, filters.q) == (1990, None, True, None, "a")
    assert page_links(5, 10) == [1, 2, 3, 4, 5, 6, None, 9, 10]
    assert page_links(1, 3) == [1, 2, 3]


def test_pdf_state():
    assert pdf_state(True, True, True, "ok") is None
    assert pdf_state(True, False, False, "error") == "local"
    assert pdf_state(False, False, True, None) == "fetch"
    assert pdf_state(False, False, True, "error") == "missing"
    assert pdf_state(False, False, False, "ok") == "missing"


def test_document_list_has_lazy_download_buttons_except_for_private(app_and_dir):
    app, data_dir = app_and_dir
    client = app.test_client()
    page = client.get("/sources/pub/documents").get_data(as_text=True)
    assert "/pdf/pub/raw/2?download=1" in page and "fetched from the publisher on first click" in page
    private = client.get("/sources/priv/documents").get_data(as_text=True)
    assert "/pdf/priv/" not in private and "Download" not in private


def test_missing_file_without_fetch_gets_a_disabled_button(tmp_path):
    make_source_db(tmp_path / "pub.db")
    (tmp_path / "sources.toml").write_text(
        '[pub]\ndb = "pub.db"\ntable = "documents"\nraw_dir = "pub/pdf"\nenriched_dir = "pub/e"\nprivate = false\n')
    (tmp_path / "data/pub/pdf").mkdir(parents=True)
    client = create_app(load_sources(tmp_path / "sources.toml", tmp_path), tmp_path / "data").test_client()
    page = client.get("/sources/pub/documents/1").get_data(as_text=True)
    assert '<span class="button off" title="no local file">Download</span>' in page and "/pdf/pub/raw/1" not in page
    (tmp_path / "data/pub/pdf/1.pdf").write_bytes(make_pdf())
    page = client.get("/sources/pub/documents/1").get_data(as_text=True)
    assert "/pdf/pub/raw/1?download=1" in page and "button off" not in page
