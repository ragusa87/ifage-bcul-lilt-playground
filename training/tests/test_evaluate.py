import json

import pyarrow.parquet as pq
import pytest

import assemble
import evaluate
import privacy
import train
from tests.fixtures import SOURCE, corpus, make_export, tiny_model


def S(field, text, conf=0.9):
    return assemble.Span(field, 1, 0, 1, text, conf)


GOLD = {"title": "Les oiseaux", "subtitle": "du lac", "authors": ["Marie Curie"], "year": 2019}


@pytest.mark.parametrize(("predicted", "expected"), [
    ("Les oiseaux du lac", (True, True)), ("LES OISEAUX", (True, True)), ("Les oiseaux du lacs", (False, True)),
    ("Autre chose", (False, False)), (None, (False, False)),
])
def test_title_score(predicted, expected):
    assert evaluate.title_score(predicted, "Les oiseaux", "du lac") == expected


def test_author_score_accepts_inverted_names():
    assert evaluate.author_score(["Curie Marie"], ["Marie Curie"])
    assert not evaluate.author_score(["Jean Dupont"], ["Marie Curie"])
    assert not evaluate.author_score(["x"], [])


def test_score_and_summarize():
    good = {"title": S("title", "Les oiseaux du lac"), "authors": [S("author", "M. Curie", 0.6)],
            "date": S("date", "2019"), "year": 2019}
    empty = {"title": None, "authors": [], "date": None, "year": None}
    records = evaluate.score_document("1", True, good, GOLD) + evaluate.score_document("2", False, empty, GOLD)
    summary = evaluate.summarize(records)
    assert summary["title"] == {"documents": 2, "labelled": 2, "predicted": 1, "correct": 1, "accuracy": 0.5,
                                "precision": 1.0, "exact": 0.5}
    assert summary["year"]["accuracy"] == 0.5 and summary["author"]["correct"] == 0
    assert not {"text", "title_text"} & set(records[0])


def test_evaluate_writes_numbers_only(tmp_path, monkeypatch):
    monkeypatch.delenv(privacy.SWISS_VAR, raising=False)
    make_export(tmp_path, corpus())
    cfg = train.TrainConfig("r", "sonar", "s1", init=str(tiny_model(tmp_path / "tiny")), max_steps=1, batch_size=2,
                            workers=0)
    train.train(cfg, SOURCE, tmp_path)
    metrics = evaluate.evaluate("r", SOURCE, "s1", "test", tmp_path)
    assert metrics["all"]["title"]["documents"] == 1 and metrics["pinned"]["year"]["labelled"] == 1
    out = tmp_path / "weights/r"
    assert json.loads((out / "eval-sonar-s1-test.json").read_text())["split"] == "test"
    columns = pq.read_schema(out / "eval-sonar-s1-test-documents.parquet").names
    assert columns == ["id", "pinned", "field", "labelled", "predicted", "correct", "exact", "confidence"]
