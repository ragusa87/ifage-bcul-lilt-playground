import sqlite3

import pyarrow.parquet as pq
import pytest

import export_cmd
import main
from labels import Labels
from sources import Doc, Source, best_layers
from tests.fixtures import make_db, make_pdf

L = Labels("T", None, (), None)


def test_best_layers_prefers_ocr_then_raw():
    docs = [Doc("1", L, "r1", "raw", None), Doc("1", L, "e1", "enriched", None),
            Doc("2", L, "r2", "raw", None), Doc("2", L, None, "enriched", "ocr_failed"),
            Doc("3", L, None, "raw", "blacklisted:bad")]
    chosen, skipped = best_layers(docs)
    assert [(d.id, d.layer) for d in chosen] == [("1", "enriched"), ("2", "raw")]
    assert skipped == {"3": "blacklisted:bad"}


@pytest.mark.parametrize(("remote", "expected"), [
    ("ifage_public:ifage-public", "ifage_public:ifage-public/sonar.ch/export/v1"),
    ("ifage_private:", "ifage_private:sonar.ch/export/v1"),
])
def test_remote_dir(remote, expected):
    assert export_cmd.remote_dir(Source("sonar", None, "sonar.ch/pdf", "t", remote), "v1") == expected


def test_in_order_emits_in_submission_order():
    out = []
    ordered = export_cmd.InOrder(["a", "b", "c"], out.append)
    ordered.put("b", 2)
    ordered.put("c", 3)
    assert out == []
    ordered.put("a", 1)
    assert out == [1, 2, 3]


@pytest.fixture
def tokenizer_available():
    try:
        export_cmd.load_tokenizer(export_cmd.TOKENIZER)
    except Exception:
        pytest.skip("tokenizer not cached and no network")


def test_build_end_to_end(tmp_path, monkeypatch, tokenizer_available):
    db = tmp_path / "sonar.db"
    conn = make_db(str(db), [
        {"pid": "1", "title": "Les oiseaux du lac", "authors": ["Marie Curie"], "year": 2019, "ocr": ("skipped", None)},
        {"pid": "2", "title": "Absent", "ocr": ("failed", None)},
    ])
    conn.close()
    make_pdf(tmp_path / "sonar.ch/pdf/1.pdf", [[(100, "Les oiseaux du lac"), (150, "Marie Curie")]] * 4)
    (tmp_path / "sonar.ch/pdf/2.pdf").write_bytes(b"%PDF-broken")
    monkeypatch.setitem(main.SOURCES, "sonar", Source("sonar", db, "sonar.ch/pdf", "label_documents", "x:"))
    monkeypatch.setenv("IFAGE_FIRST_PAGES", "1")
    monkeypatch.setenv("IFAGE_LAST_PAGES", "1")

    args = ["build", "--source", "sonar", "--data-dir", str(tmp_path), "--name", "t", "--jobs", "1"]
    assert main.main(args) == 0
    assert main.main(args) == 2

    table = pq.read_table(tmp_path / "sonar.ch/export/t/pages.parquet").to_pylist()
    assert [(r["id"], r["page"]) for r in table] == [("1", 1), ("1", 4)]
    assert table[0]["tags"][:4] == ["B-TITLE", "I-TITLE", "I-TITLE", "I-TITLE"]
    assert table[0]["windows"][0]["input_ids"][0] == 0
    row = sqlite3.connect(db).execute("SELECT documents, pages, failed, skipped FROM exports").fetchone()
    assert row == (1, 2, 1, 0)
