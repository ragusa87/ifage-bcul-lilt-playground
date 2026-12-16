import csv
import json
import sqlite3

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


def add_reviews(root, rows):
    conn = sqlite3.connect(root / "training" / "sonar.db")
    conn.execute("CREATE TABLE review_labels (source TEXT, id TEXT, title TEXT, subtitle TEXT, authors TEXT, year INTEGER, "
                 "title_status TEXT, author_status TEXT, year_status TEXT)")
    conn.executemany("INSERT INTO review_labels VALUES ('sonar', ?, ?, NULL, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    conn.close()


def test_reviewed_scoring_uses_only_hand_checked_documents(tmp_path):
    make_export(tmp_path, corpus())
    add_reviews(tmp_path, [("1", "Les oiseaux du lac", '["Marie Curie"]', 2005, "same", "same", "corrected"),
                           ("2", "x", '["Jean Dupont"]', 2001, "corrected", "same", "absent")])
    files, gold = core.load_scoring_set(SOURCE, "s1", ("train",), tmp_path, reviewed=True)
    assert [f.id for f in files] == ["1", "2"] and gold["1"]["year"] == 2005 and gold["2"]["year"] is None
    fields = {"title": S("title", "Les oiseaux du lac"), "authors": [], "date": S("date", "2005"), "year": 2005}
    metrics = core.score_export(lambda path: fields, "fake", SOURCE, "s1", ("train",), tmp_path, tmp_path / "out",
                                reviewed=True)
    assert metrics["labels"] == "reviewed"
    assert metrics["all"]["year"]["labelled"] == 1 and metrics["all"]["year"]["correct"] == 1
    assert (tmp_path / "out/eval-sonar-s1-train-reviewed.json").exists()
    assert core.load_scoring_set(SOURCE, "s1", ("test",), tmp_path, reviewed=True) == ([], {})


def test_label_noise_scores_the_catalogue(tmp_path):
    import tools
    make_export(tmp_path, corpus())
    add_reviews(tmp_path, [("1", "Les oiseaux du lac", '["Marie Curie"]', 2005, "same", "same", "corrected"),
                           ("2", "Autre titre", '["Jean Dupont"]', 2001, "corrected", "same", "same")])
    metrics = tools.label_noise(SOURCE, "s1", ("train",), tmp_path)
    assert metrics["all"]["title"]["correct"] == 1 and metrics["all"]["author"]["correct"] == 2
    assert metrics["all"]["year"]["correct"] == 1
    assert (tmp_path / "baselines/catalogue/eval-sonar-s1-train-reviewed.json").exists()
