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


def test_author_names_count_extra_and_missing_names():
    assert core.author_names(["Marie Curie"], ["Marie Curie"]) == {
        "names_predicted": 1, "names_gold": 1, "names_matched": 1, "exact": True}
    extra = core.author_names(["Marie Curie", "Jean Dupont", "Curie"], ["Marie Curie"])
    assert extra["names_matched"] == 1 and not extra["exact"]
    assert core.author_names(["Curie Marie", "Pierre Curie"], ["Pierre Curie", "Marie Curie"])["exact"]
    assert core.author_names(["Marie Curie", "Marie Curie"], ["Marie Curie"])["names_matched"] == 1
    assert not core.author_names([], [])["exact"]


def test_summary_has_strict_author_scores():
    gold2 = {**GOLD, "authors": ["Marie Curie", "Pierre Curie"]}
    extra = {"title": None, "authors": [S("author", "Marie Curie"), S("author", "Jean Dupont")], "date": None,
             "year": None}
    exact = {**extra, "authors": [S("author", "Marie Curie")]}
    author = core.summarize(core.score_document("1", False, extra, gold2) + core.score_document("2", False, exact, GOLD))["author"]
    assert author["accuracy"] == 1.0 and author["exact"] == 0.5
    assert author["name_precision"] == 2 / 3 and author["name_recall"] == 2 / 3


def test_rescore_rows_rebuild_the_records():
    fields = {"title": S("title", "Les oiseaux du lac"), "authors": [S("author", "Marie Curie"), S("author", "X Y")],
              "date": S("date", "2019"), "year": 2019}
    records = core.score_document("1", True, fields, GOLD)
    rows = [{k: str(r.get(k)) if r.get(k) is not None else "" for k in core.CSV_COLUMNS} for r in records]
    rebuilt = core.rescore_rows(rows, {"1": GOLD})
    assert core.summarize(rebuilt) == core.summarize(records) and rebuilt[1]["names_predicted"] == 2
    assert core.rescore_rows(rows, {}) == []


def test_rescore_file_adds_strict_scores_and_refuses_changed_labels(tmp_path):
    make_export(tmp_path, corpus())
    fields = {"title": S("title", "Les oiseaux du lac"), "authors": [S("author", "Marie Curie"), S("author", "Jean")],
              "date": S("date", "2003"), "year": 2003}
    core.score_export(lambda path: fields, "fake", SOURCE, "s1", ("train", "val", "test"), tmp_path, tmp_path / "out")
    path = tmp_path / "out/eval-sonar-s1-all.json"
    data = json.loads(path.read_text())
    del data["all"]["author"]["exact"]
    path.write_text(json.dumps(data))
    summary, note = core.rescore_file(path, SOURCE, tmp_path)
    assert note == "rescored" and "exact" in json.loads(path.read_text())["all"]["author"]
    data["all"]["year"]["correct"] += 1
    path.write_text(json.dumps(data))
    assert core.rescore_file(path, SOURCE, tmp_path)[0] is None and json.loads(path.read_text()) == data
