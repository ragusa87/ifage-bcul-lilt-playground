import sqlite3
from pathlib import Path

import pytest

from selection import Filters, build_query, load_source, read_ids_file, select

CONFIG = """
[sonar]
db = "dataset/sonar.ch/sonar.db"
table = "documents"
id_column = "pid"
url_column = "pdf_url"
language_column = "language"
kind_column = "kind"
raw_dir = "sonar.ch/pdf"
enriched_dir = "sonar.ch/enriched/pdf"

[patrinum]
db = "dataset/patrinum/patrinum.db"
table = "ocr_documents"
id_column = "id"
url_column = "pdf_url"
language_column = "language"
kind_column = "kind"
raw_dir = "patrinum/pdf"
enriched_dir = "patrinum/enriched/pdf"
fetch = false
"""


@pytest.fixture
def source(tmp_path):
    config = tmp_path / "sources.toml"
    config.write_text(CONFIG)
    return load_source(config, "sonar", Path("/repo"), Path("/data"))


@pytest.fixture
def conn():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE documents (pid TEXT PRIMARY KEY, pdf_url TEXT, language TEXT, kind TEXT)")
    conn.executemany(
        "INSERT INTO documents VALUES (?, ?, ?, ?)",
        [
            ("3", "https://x/3.pdf", "fre", "coar:c_db06"),
            ("1", "https://x/1.pdf", "fre", "coar:c_7a1f"),
            ("2", "https://x/2.pdf", "ger", "coar:c_db06"),
            ("4", "https://x/4.pdf", "fre", "coar:c_db06"),
        ],
    )
    return conn


def test_load_source_resolves_paths(source):
    assert source.db == Path("/repo/dataset/sonar.ch/sonar.db")
    assert source.raw_dir == Path("/data/sonar.ch/pdf")
    assert source.enriched_dir == Path("/data/sonar.ch/enriched/pdf")
    assert source.relative(source.enriched_dir / "1.pdf") == "sonar.ch/enriched/pdf/1.pdf"
    assert source.fetch is True


def test_load_source_private_disables_fetch(tmp_path):
    config = tmp_path / "sources.toml"
    config.write_text(CONFIG)
    assert load_source(config, "patrinum", Path("/repo"), Path("/data")).fetch is False


def test_load_source_unknown(tmp_path):
    config = tmp_path / "sources.toml"
    config.write_text(CONFIG)
    with pytest.raises(KeyError):
        load_source(config, "missing", tmp_path, tmp_path)


def test_load_source_rejects_bad_identifier(tmp_path):
    config = tmp_path / "sources.toml"
    config.write_text(CONFIG.replace('"pid"', '"pid; DROP TABLE x"'))
    with pytest.raises(ValueError):
        load_source(config, "sonar", tmp_path, tmp_path)


def test_build_query_no_filters(source):
    sql, params = build_query(source, Filters())
    assert sql == "SELECT pid, pdf_url, language FROM documents ORDER BY pid"
    assert params == []


def test_build_query_all_filters_are_parameterised(source):
    sql, params = build_query(source, Filters(ids=("1", "2"), language="fre", kind="coar:c_db06", limit=5))
    assert "WHERE pid IN (?, ?) AND language = ? AND kind = ?" in sql
    assert sql.endswith("ORDER BY pid LIMIT ?")
    assert params == ["1", "2", "fre", "coar:c_db06", 5]


def test_select_filters_and_orders(conn, source):
    docs = select(conn, source, Filters(language="fre", kind="coar:c_db06"))
    assert [d.id for d in docs] == ["3", "4"]
    assert docs[0].url == "https://x/3.pdf"
    assert docs[0].language == "fre"


def test_select_limit(conn, source):
    assert [d.id for d in select(conn, source, Filters(language="fre", limit=2))] == ["1", "3"]


def test_read_ids_file(tmp_path):
    path = tmp_path / "ids.txt"
    path.write_text("1\n\n# comment\n 2 \n")
    assert read_ids_file(path) == ["1", "2"]
