import csv
import json

import pytest

import core
from tests.fixtures import SOURCE, corpus, make_export, tiny_config, tiny_model


def S(field, text, conf=0.9):
    return core.Span(field, 1, 0, 1, text, conf)


GOLD = {"title": "Les oiseaux", "subtitle": "du lac", "authors": ["Marie Curie"], "year": 2019}


@pytest.mark.parametrize(("predicted", "expected"), [
    ("Les oiseaux du lac", (True, True)), ("LES OISEAUX", (True, True)), ("Les oiseaux du lacs", (False, True)),
    ("Autre chose", (False, False)), (None, (False, False)),
])
def test_title_score(predicted, expected):
    assert core.title_score(predicted, "Les oiseaux", "du lac") == expected


def test_author_score_accepts_inverted_names():
    assert core.author_score(["Curie Marie"], ["Marie Curie"])
    assert not core.author_score(["Jean Dupont"], ["Marie Curie"])
    assert not core.author_score(["x"], [])


def test_score_and_summarize():
    good = {"title": S("title", "Les oiseaux du lac"), "authors": [S("author", "M. Curie", 0.6)],
            "date": S("date", "2019"), "year": 2019}
    empty = {"title": None, "authors": [], "date": None, "year": None}
    records = core.score_document("1", True, good, GOLD) + core.score_document("2", False, empty, GOLD)
    summary = core.summarize(records)
    assert summary["title"] == {"documents": 2, "labelled": 2, "predicted": 1, "correct": 1, "accuracy": 0.5,
                                "precision": 1.0, "exact": 0.5}
    assert summary["year"]["accuracy"] == 0.5 and summary["author"]["correct"] == 0
    assert records[2]["text"] == "2019" and records[3]["text"] == ""


def test_score_export_writes_json_and_csv(tmp_path):
    make_export(tmp_path, corpus())
    fields = {"title": S("title", "Les oiseaux du lac"), "authors": [], "date": S("date", "2003"), "year": 2003}
    metrics = core.score_export(lambda path: fields, "fake", SOURCE, "s1", ("train", "val", "test"), tmp_path,
                                tmp_path / "out")
    assert metrics["split"] == "all" and metrics["all"]["year"]["correct"] == 1
    assert json.loads((tmp_path / "out/eval-sonar-s1-all.json").read_text())["all"]["title"]["documents"] == 4
    with (tmp_path / "out/eval-sonar-s1-all-documents.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == list(core.CSV_COLUMNS) and len(rows) == 12


def test_evaluate_scores_a_model(tmp_path):
    make_export(tmp_path, corpus())
    cfg = tiny_config(tiny_model(tmp_path / "tiny"))
    metrics = core.evaluate(core.build_tagger(cfg.init, cfg), "r", SOURCE, "s1", ("test",), tmp_path, tmp_path / "o")
    assert metrics["all"]["title"]["documents"] == 1 and metrics["pinned"]["year"]["labelled"] == 1
    core.evaluate(core.build_tagger(cfg.init, cfg), "r", SOURCE, "s1", ("val",), tmp_path, tmp_path / "o", limit=1)
    assert (tmp_path / "o/eval-sonar-s1-val-first1.json").exists()
