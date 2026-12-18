import csv
import json
import sqlite3

import pytest

import hub
from core import build_tagger
from tests.fixtures import tiny_config, tiny_model


def make_db(path):
    conn = sqlite3.connect(path)
    conn.executescript("""
    CREATE TABLE export_documents (source TEXT, export TEXT, id TEXT, split TEXT, status TEXT);
    CREATE TABLE ocr_documents (id TEXT, pdf_url TEXT);
    CREATE TABLE pdf_files (id TEXT, sha256 TEXT);
    INSERT INTO pdf_files VALUES ('2', 'a'), ('6', 'a'), ('3', 'b');
    INSERT INTO export_documents VALUES
      ('sonar', 's1', '10', 'test', 'built'), ('sonar', 's1', '2', 'train', 'built'),
      ('sonar', 's1', '3', 'val', 'built'), ('sonar', 's1', '4', 'train', 'failed'),
      ('sonar', 's0', '5', 'train', 'built'), ('sonar', 's1', '6', 'train', 'built');
    INSERT INTO ocr_documents VALUES ('10', 'https://x/10.pdf'), ('2', 'https://x/2.pdf'), ('3', 'https://x/3.pdf');
    """)
    return conn


def test_document_rows_keep_built_documents_of_the_export_in_split_order(tmp_path):
    rows = hub.document_rows(make_db(tmp_path / "s.db"), "sonar", "s1", "baseline")
    assert [(r["id"], r["split"]) for r in rows] == [("2", "train"), ("6", "train"), ("3", "val"), ("10", "test")]
    assert rows[0] == {"id": "2", "url": "https://x/2.pdf", "model": "baseline", "split": "train"}
    assert rows[1]["url"] == "https://x/2.pdf"


def test_document_rows_leave_the_url_empty_without_a_twin(tmp_path):
    conn = make_db(tmp_path / "s.db")
    conn.execute("DELETE FROM pdf_files WHERE id = '6'")
    assert hub.document_rows(conn, "sonar", "s1", "baseline")[1]["url"] == ""


def test_document_rows_refuse_an_unknown_export(tmp_path):
    with pytest.raises(ValueError):
        hub.document_rows(make_db(tmp_path / "s.db"), "sonar", "nope", "baseline")


def test_write_documents_has_the_four_columns(tmp_path):
    rows = hub.document_rows(make_db(tmp_path / "s.db"), "sonar", "s1", "baseline")
    path = hub.write_documents(rows, tmp_path / "documents.csv")
    with path.open() as handle:
        read = list(csv.DictReader(handle))
    assert list(read[0]) == ["id", "url", "model", "split"]
    assert len(read) == 4


def test_hf_config_drops_the_custom_head():
    out = hub.hf_config({"architectures": ["LiltTagger"], "tagger_head": {"kind": "linear"}, "hidden_size": 8})
    assert out == {"architectures": ["LiltForTokenClassification"], "hidden_size": 8}


def test_hf_config_refuses_a_non_linear_head():
    with pytest.raises(ValueError):
        hub.hf_config({"tagger_head": {"kind": "mlp"}})


def test_hf_state_renames_only_the_head():
    out = hub.hf_state({"head.layers.1.weight": 1, "head.layers.1.bias": 2, "lilt.x": 3})
    assert out == {"classifier.weight": 1, "classifier.bias": 2, "lilt.x": 3}


def test_model_card_names_repo_counts_and_scores():
    meta = {"run": "baseline", "init": "base", "export": "s1", "config": {"epochs": 3}}
    rows = [{"split": "train"}] * 2 + [{"split": "test"}]
    evals = [{"source": "sonar", "export": "s1", "split": "test",
              "all": {"title": {"accuracy": 0.5, "precision": 0.75, "documents": 1}}}]
    card = hub.model_card(meta, rows, evals, "me/model")
    assert 'from_pretrained("me/model")' in card
    assert "train 2, test 1" in card
    assert "| sonar `s1` | test | 1 | 0.500 (0.750) | - | - |" in card


def test_license_carries_the_holder_and_the_upstream_notices():
    text = hub.license_text(2026, "Ada")
    assert text.startswith("MIT License\n\nCopyright (c) 2026 Ada\n")
    assert "Copyright (c) 2022 Jiapeng Wang" in text and "Copyright (c) Facebook, Inc. and its affiliates." in text
    assert "shall be included in all" in text


def test_stage_gives_a_standard_model_with_the_same_logits(tmp_path):
    run = tmp_path / "weights" / "r"
    build_tagger(str(tiny_model(tmp_path / "init")), tiny_config(tmp_path / "init")).save_pretrained(run / "model")
    (run / "run.json").write_text(json.dumps({"run": "r", "init": "base", "export": "s1", "config": {}}))
    (run / "eval-sonar-s1-test.json").write_text(json.dumps({"source": "sonar", "export": "s1", "split": "test"}))
    rows = [{"id": "1", "url": "u", "model": "r", "split": "train"}]
    staged = hub.stage(run, tmp_path / "hub" / "r", rows, None, "me/r", year=2026)
    assert json.loads((staged / "config.json").read_text())["architectures"] == ["LiltForTokenClassification"]
    assert {p.name for p in staged.iterdir()} >= {"README.md", "LICENSE", "documents.csv", "run.json",
                                                    "eval-sonar-s1-test.json"}
    assert hub.check_same_logits(run, staged) < 1e-4
