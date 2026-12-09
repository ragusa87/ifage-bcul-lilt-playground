import json

import numpy as np
import pytest

import privacy
import train
from config import SourceConfig
from tests.fixtures import SOURCE, corpus, make_export, tiny_model


def test_token_metrics_ignores_padding():
    logits = np.zeros((1, 4, 7))
    logits[0, 1, 1] = logits[0, 2, 2] = logits[0, 3, 0] = 1
    labels = np.array([[-100, 1, 2, 0]])
    metrics = train.token_metrics((logits, labels))
    assert metrics["f1"] == 1 and metrics["f1_title"] == 1


def test_tiny_model_trains_and_chains(tmp_path, monkeypatch):
    monkeypatch.delenv(privacy.SWISS_VAR, raising=False)
    make_export(tmp_path, corpus())
    init = str(tiny_model(tmp_path / "tiny"))
    cfg = train.TrainConfig("stage1", "sonar", "s1", init=init, max_steps=2, batch_size=2, workers=0)
    out = train.train(cfg, SOURCE, tmp_path)
    meta = json.loads((out / "run.json").read_text())
    assert meta["private"] is False and meta["train"]["documents"] == 2 and "eval_f1" in meta["val"]
    assert (out / "model" / "config.json").exists()
    with pytest.raises(FileExistsError):
        train.train(cfg, SOURCE, tmp_path)

    stage2 = train.TrainConfig("stage2", "sonar", "s1", init="stage1", max_steps=1, batch_size=2, workers=0)
    meta2 = json.loads((train.train(stage2, SOURCE, tmp_path) / "run.json").read_text())
    assert meta2["init_run"]["run"] == "stage1"


def test_private_source_refused_off_swiss_host(tmp_path, monkeypatch):
    monkeypatch.delenv(privacy.SWISS_VAR, raising=False)
    private = SourceConfig("patrinum", "patrinum", "ifage_private:", "x", "label_documents", True)
    with pytest.raises(privacy.PrivacyError):
        train.train(train.TrainConfig("p", "patrinum", "p1"), private, tmp_path)
