import json
import sqlite3

import pyarrow.parquet as pq
import pytest
from ifage_common.window import PageWindow

import export_cmd
import main
import split_cmd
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
    ("ifage_public:ifage-public", "ifage_public:ifage-public/sonar.ch/model-input/v1"),
    ("other_remote:", "other_remote:sonar.ch/model-input/v1"),
])
def test_remote_dir(remote, expected):
    assert export_cmd.remote_dir(Source("sonar", None, "sonar.ch/pdf", "t", remote), "v1") == expected


def test_input_version_changes_with_params():
    a = split_cmd.input_version(PageWindow(5, 3), "tok", 512, 128)
    assert a.startswith("p5-3-t512-s128-") and a == split_cmd.input_version(PageWindow(5, 3), "tok", 512, 128)
    assert a != split_cmd.input_version(PageWindow(5, 3), "other", 512, 128)
    assert a != split_cmd.input_version(PageWindow(5, 3), "tok", 512, 128, tagging="all")


def test_settings_of_old_exports_keep_tagging_every_match():
    params = {"window": {"first": 5, "last": 3}, "tokenizer": "tok", "max_length": 512, "stride": 128}
    assert export_cmd.settings_of(params).tagging == "all"
    assert export_cmd.settings_of(params | {"tagging": "first-body"}).tagging == "first-body"


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    db = tmp_path / "sonar.db"
    rows = [{"pid": str(i), "title": f"Titre numero {i}", "authors": ["Marie Curie"], "year": 1990 + i,
             "ocr": ("skipped", None)} for i in range(1, 13)]
    rows.append({"pid": "99", "title": "Absent", "ocr": ("failed", None)})
    make_db(str(db), rows).close()
    for i in range(1, 13):
        make_pdf(tmp_path / f"sonar.ch/pdf/{i}.pdf", [[(100, f"Titre numero {i}"), (150, "Marie Curie")]] * 3)
    monkeypatch.setitem(main.SOURCES, "sonar", Source("sonar", db, "sonar.ch/pdf", "label_documents", "x:"))
    monkeypatch.setenv("IFAGE_FIRST_PAGES", "1")
    monkeypatch.setenv("IFAGE_LAST_PAGES", "1")
    return tmp_path, db


def split_args(tmp_path, name, *extra):
    return ["split", "--source", "sonar", "--name", name, "--data-dir", str(tmp_path), "--jobs", "1", *extra]


def test_split_records_assignments_and_pins(corpus):
    tmp_path, db = corpus
    assert main.main(["pin", "--source", "sonar", "3", "--note", "hand-checked"]) == 0
    assert main.main(split_args(tmp_path, "s1", "--ratios", "0.6,0.2,0.2")) == 0
    assert main.main(split_args(tmp_path, "s1")) == 2
    conn = sqlite3.connect(db)
    rows = dict(conn.execute("SELECT id, split FROM export_documents WHERE export = 's1'").fetchall())
    assert len(rows) == 12 and "99" not in rows and rows["3"] == "test"
    assert set(rows.values()) == {"train", "val", "test"}
    assert conn.execute("SELECT pinned FROM export_documents WHERE id = '3'").fetchone() == (1,)
    assert conn.execute("SELECT strategy, input_version FROM exports").fetchone()[1].startswith("p1-1-")
    params = json.loads(conn.execute("SELECT params FROM exports").fetchone()[0])
    assert params["tagging"] == "first-body" and "git_commit" in params


def test_random_split_uses_one_group_per_document(corpus):
    tmp_path, db = corpus
    assert main.main(split_args(tmp_path, "r1", "--strategy", "random")) == 0
    groups = sqlite3.connect(db).execute("SELECT COUNT(DISTINCT group_id) FROM export_documents").fetchone()
    assert groups == (12,)


@pytest.fixture
def tokenizer_available():
    try:
        export_cmd.load_tokenizer(split_cmd.TOKENIZER)
    except Exception:
        pytest.skip("tokenizer not cached and no network")


def test_build_writes_and_reuses_files(corpus, tokenizer_available):
    tmp_path, db = corpus
    assert main.main(split_args(tmp_path, "s1")) == 0
    assert main.main(split_args(tmp_path, "s2", "--strategy", "random")) == 0
    build = ["build", "--source", "sonar", "--data-dir", str(tmp_path), "--jobs", "1", "--name"]
    assert main.main([*build, "s1"]) == 0
    conn = sqlite3.connect(db)
    version = conn.execute("SELECT input_version FROM exports WHERE name = 's1'").fetchone()[0]
    files = sorted((tmp_path / f"sonar.ch/model-input/{version}").glob("*.parquet"))
    assert len(files) == 12
    table = pq.read_table(files[0]).to_pylist()
    assert [r["page"] for r in table] == [1, 3] and table[0]["tags"][:3] == ["B-TITLE", "I-TITLE", "I-TITLE"]
    assert set(table[1]["tags"]) == {"O"}
    assert conn.execute("SELECT COUNT(*) FROM export_documents WHERE export = 's1' AND status = 'built'"
                        ).fetchone() == (12,)
    assert conn.execute("SELECT built_at IS NOT NULL FROM exports WHERE name = 's1'").fetchone() == (1,)
    assert main.main([*build, "s2"]) == 0
    sha = "SELECT sha256 FROM export_documents WHERE export = ? ORDER BY id"
    assert conn.execute(sha, ("s1",)).fetchall() == conn.execute(sha, ("s2",)).fetchall()
