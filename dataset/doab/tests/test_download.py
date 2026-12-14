import urllib.error

import pytest

from ifage_common import download as engine
from ifage_common.progress import NullProgress

import download
import harvest
import store
from tests.fixtures import hf_row, tiny_pdf


@pytest.fixture
def conn():
    connection = store.connect(":memory:")
    rows = [
        hf_row("r1"),
        hf_row("r2", language="eng"),
        hf_row("r3", language="eng"),
        hf_row("r4", license_type="CC BY-NC"),
        hf_row("r7", language="spa"),
        hf_row("r8", license_type="CC BY-ND"),
        hf_row("r5", url_pdf="https://example.org/same.pdf"),
        hf_row("r6", url_pdf="https://example.org/same.pdf"),
    ]
    harvest.run(connection, ["s0"], lambda _: rows)
    yield connection
    connection.close()


def server(broken=()):
    served = {}

    def get_bytes(url):
        if any(b in url for b in broken):
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)
        return served.setdefault(url, tiny_pdf(url.rsplit("/", 1)[-1]))

    return download.fetch(get_bytes)


def config(**kwargs):
    caps = download.caps(kwargs.pop("per_language", None), kwargs.pop("per_publisher", None))
    filters = download.filters(kwargs.pop("languages", list(download.DEFAULT_LANGUAGES)), kwargs.pop("commercial", True))
    return engine.DownloadConfig(workers=1, caps=caps, filters=filters, **kwargs)


def test_run_skips_other_licences_and_languages_and_names_files_by_id(conn, tmp_path):
    outcome = engine.run(conn, tmp_path, server(), config(), NullProgress())
    assert outcome["ok"] == 5
    assert sorted(p.stem for p in tmp_path.glob("*.pdf")) == ["r1", "r2", "r3", "r5", "r6"]
    assert sorted(r[0] for r in conn.execute("SELECT id FROM ocr_documents")) == ["r1", "r2", "r3", "r5"]
    assert conn.execute("SELECT COUNT(*) FROM label_documents").fetchone()[0] == 5
    split = {r["id"]: r["sha256"] for r in conn.execute("SELECT id, sha256 FROM split_metadata")}
    assert split["r5"] == split["r6"]


def test_caps_per_language_count_earlier_runs(conn, tmp_path):
    engine.run(conn, tmp_path, server(), config(per_language=1), NullProgress())
    assert engine.downloaded_by(conn, "language") == {"eng": 1, "fre": 1}
    engine.run(conn, tmp_path, server(), config(per_language=2), NullProgress())
    assert engine.downloaded_by(conn, "language") == {"eng": 2, "fre": 2}


def test_label_documents_exposes_shared_columns(conn, tmp_path):
    engine.run(conn, tmp_path, server(), config(limit=1), NullProgress())
    row = conn.execute("SELECT * FROM label_documents").fetchone()
    assert row.keys() == ["id", "kind", "language", "title", "subtitle", "authors", "year"]


def test_browse_documents_shows_pdf_status(conn, tmp_path):
    engine.run(conn, tmp_path, server(broken=("r1",)), config(languages=["fre"]), NullProgress())
    statuses = dict(conn.execute("SELECT id, pdf_status FROM browse_documents WHERE id IN ('r1', 'r4')").fetchall())
    assert statuses == {"r1": "error", "r4": None}


def test_download_is_capped_by_default():
    import main
    args = main.parser().parse_args(["download"])
    assert (args.per_language, args.per_publisher) == (600, 250)
