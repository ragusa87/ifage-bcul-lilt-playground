import json

import pytest

import sonar_api
import store
from dashboard import create_app, page_links, parse_filters
from tests.fixtures import MARCXML, metadata


@pytest.fixture
def client(tmp_path):
    db = tmp_path / "test.db"
    conn = store.connect(str(db))
    for pid, marc in (("1", True), ("2", False)):
        meta = metadata(pid=pid)
        doc, _ = sonar_api.parse_document(meta)
        store.upsert_document(conn, doc, "2026-12-08")
        store.upsert_raw(conn, pid, "sonar_json", json.dumps(meta), "2026-12-08")
        if marc:
            store.upsert_raw(conn, pid, "swisscovery_marcxml", MARCXML, "2026-12-08")
    store.log_slice(conn, "kind=coar:c_db06", "document_type=coar:c_db06", 2, 2, {}, finished=True)
    conn.commit()
    conn.close()
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        return b"%PDF-1.4 fake"

    app = create_app(str(db), tmp_path / "pdfs", fetch_pdf=fake_fetch)
    app.testing = True
    client = app.test_client()
    client.fetched = fetched
    client.pdf_dir = tmp_path / "pdfs"
    return client


def test_overview(client):
    response = client.get("/?kind=coar:c_db06&language=fre&year_from=2000&has_marc=1&article=0")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "chart.js@4.4.1" in body
    assert "MARC 245$b" in body
    assert "kind=coar:c_db06" in body


def test_documents(client):
    response = client.get("/documents?q=Dupont&page=1")
    assert response.status_code == 200
    assert "Jeanne Dupont" in response.get_data(as_text=True)
    assert client.get("/documents?page=99").status_code == 200


def test_document_detail(client):
    body = client.get("/documents/1").get_data(as_text=True)
    assert "View PDF" in body and "MARCXML" in body and "sonar.ch/global/documents/1" in body
    assert "No swisscovery MARC record" in client.get("/documents/2").get_data(as_text=True)
    assert client.get("/documents/404").status_code == 404


def test_pdf_is_fetched_once_and_cached(client):
    first = client.get("/documents/1/pdf")
    assert first.status_code == 200 and first.mimetype == "application/pdf"
    assert first.data.startswith(b"%PDF")
    first.close()
    download = client.get("/documents/1/pdf?download=1")
    assert "attachment" in download.headers["Content-Disposition"]
    download.close()
    assert client.fetched == ["https://sonar.ch/documents/1001/files/these%20finale.pdf"]
    assert (client.pdf_dir / "1.pdf").exists()
    assert client.get("/documents/404/pdf").status_code == 404


def test_parse_filters():
    f = parse_filters({"kind": "coar:c_db06", "year_from": "1990", "year_to": "x", "has_marc": "0", "article": "1", "q": " a "})
    assert f == store.Filters(kind="coar:c_db06", year_from=1990, has_marc=False, article=True, q="a")


def test_page_links():
    assert page_links(22, 103) == [1, 2, None, 21, 22, 23, None, 102, 103]
    assert page_links(1, 103) == [1, 2, None, 102, 103]
    assert page_links(4, 103) == [1, 2, 3, 4, 5, None, 102, 103]
    assert page_links(1, 1) == [1]
    assert page_links(3, 6) == [1, 2, 3, 4, 5, 6]
