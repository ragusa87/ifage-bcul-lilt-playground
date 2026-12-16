import json

import pytest

from ifage_common import browse, sourcedb
from ifage_common.browse import Filters

SCHEMA = """CREATE TABLE IF NOT EXISTS docs (rid TEXT PRIMARY KEY, kind TEXT, label TEXT, title TEXT, subtitle TEXT,
  authors TEXT, author_count INTEGER, language TEXT, year INTEGER, orgs TEXT, pages INTEGER, article INTEGER)"""
VIEWS = ["""CREATE VIEW browse_documents AS
  SELECT d.rid AS id, d.kind, d.label AS kind_label, d.title, d.subtitle, d.authors, d.author_count, d.language,
         d.year, NULL AS publisher, d.orgs AS groups, d.pages, NULL AS pdf_url, NULL AS license,
         CASE WHEN f.id IS NULL THEN NULL WHEN f.error IS NULL THEN 'ok' ELSE 'error' END AS pdf_status,
         d.article AS is_article, EXISTS (SELECT 1 FROM raw_records r WHERE r.id = d.rid AND r.source = 'marc') AS has_marc,
         CAST(d.rid AS INTEGER) AS sort_key
  FROM docs d LEFT JOIN pdf_files f ON f.id = d.rid"""]


@pytest.fixture
def conn():
    connection = sourcedb.open_db(":memory:", "test", SCHEMA, VIEWS)
    rows = [
        ("1", "t", "thesis", "Les oiseaux", "sub", '["Jeanne Dupont"]', 1, "fre", 2026, '["unifr"]', 212, 0),
        ("2", "t", "thesis", "Vögel", None, '["Jeanne Dupont"]', 1, "ger", 1999, '["unifr", "hevs"]', None, 0),
        ("3", "a", "article", "Birds", "s", '[]', 0, "fre", 2026, '[]', 10, 1),
    ]
    connection.executemany("INSERT INTO docs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    sourcedb.upsert_raw(connection, "1", "marc", "<x/>", "now")
    sourcedb.upsert_pdf_file(connection, "1", "1", "now", sha256="h", size=1, pages=212)
    sourcedb.upsert_pdf_file(connection, "2", "2", "now", error="HTTP 404")
    yield connection
    connection.close()


def test_filters(conn):
    assert browse.count(conn, Filters()) == 3
    assert browse.count(conn, Filters(language="ger")) == 1
    assert browse.count(conn, Filters(kind="t")) == 2
    assert browse.count(conn, Filters(group="hevs")) == 1
    assert browse.count(conn, Filters(year_from=2000)) == 2
    assert browse.count(conn, Filters(ids={"1", "3", "9"})) == 2
    assert browse.count(conn, Filters(ids=set())) == 0
    assert [r["id"] for r in browse.list_documents(conn, Filters(ids=["2", "3"], language="fre"), 1, 10)] == ["3"]
    assert browse.count(conn, Filters(year_to=2000)) == 1
    assert browse.count(conn, Filters(has_marc=True)) == 1
    assert browse.count(conn, Filters(article=True)) == 1
    assert browse.count(conn, Filters(pdf="ok")) == 1
    assert browse.count(conn, Filters(pdf="error")) == 1
    assert browse.count(conn, Filters(pdf="none")) == 1
    assert browse.count(conn, Filters(q="Dupont")) == 2
    assert browse.count(conn, Filters(q="3")) == 1


def test_aggregates(conn):
    f = Filters()
    assert browse.kind_counts(conn, f) == [("t", "thesis", 2), ("a", "article", 1)]
    assert browse.groups_counts(conn, f) == [("unifr", 2), ("hevs", 1)]
    assert browse.group_counts(conn, f, "year") == [(1999, 1), (2026, 2)]
    assert browse.column_values(conn, f, "pages") == [212, 10]
    with pytest.raises(ValueError):
        browse.group_counts(conn, f, "title; DROP TABLE docs")


def test_histogram():
    assert browse.histogram([0, 1, 1, 2, 7], [0, 1, 2, 5]) == [("0", 1), ("1", 2), ("2-4", 1), ("5+", 1)]


def test_field_coverage_and_features(conn):
    extra = browse.features(conn)
    assert extra == {"is_article", "has_marc"}
    rows = {r["field"]: r for r in browse.field_coverage(conn, Filters(), extra)}
    assert rows["title"]["pct"] == 100.0
    assert rows["subtitle"]["count"] == 2
    assert rows["pdf"]["count"] == 1 and rows["marc"]["count"] == 1
    assert browse.field_coverage(conn, Filters(language="ita"))[0]["base"] == 0


def test_list_and_detail(conn):
    assert [r["id"] for r in browse.list_documents(conn, Filters(), 1, 2)] == ["3", "2"]
    assert [r["id"] for r in browse.list_documents(conn, Filters(), 2, 2)] == ["1"]
    assert browse.get_document(conn, "1")["pdf_status"] == "ok"
    assert [r["source"] for r in browse.raw_records(conn, "1")] == ["marc"]
    assert browse.pdf_files(conn, "2")[0]["error"] == "HTTP 404"
    options = browse.filter_options(conn)
    assert options["groups"] == ["hevs", "unifr"] and options["languages"] == ["fre", "ger"]
    assert json.loads(browse.get_document(conn, "2")["groups"]) == ["unifr", "hevs"]
