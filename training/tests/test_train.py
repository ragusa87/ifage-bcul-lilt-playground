import json

import numpy as np
import pytest
from rich.console import Console

import core
import train
from tests.fixtures import DOAB, SOURCES, corpus, make_export, tiny_config, tiny_model

QUIET = Console(quiet=True)


def test_token_metrics_ignores_padding():
    logits = np.zeros((1, 4, 7))
    logits[0, 1, 1] = logits[0, 2, 2] = logits[0, 3, 0] = 1
    labels = np.array([[-100, 1, 2, 0]])
    metrics = core.token_metrics((logits, labels))
    assert metrics["f1"] == 1 and metrics["f1_title"] == 1


class Remote:
    def __init__(self, mismatched=()):
        self.calls, self.mismatched = [], list(mismatched)

    def pull(self, source, export, root):
        self.calls.append(("pull", source.name, export))
        from storage import PullResult
        return PullResult(3, self.mismatched)

    def push(self, run, root):
        self.calls.append(("push", run))
        return f"remote:weights/{run}"


def test_smoke_run_end_to_end(tmp_path):
    make_export(tmp_path, corpus())
    make_export(tmp_path, corpus(), DOAB)
    remote = Remote()
    cfg = tiny_config(tiny_model(tmp_path / "tiny"), max_steps=2, outside=("doab:s1",), empty_window_ratio=0.5)
    out = train.run(cfg, tmp_path, SOURCES, QUIET, remote.pull, remote.push)
    assert remote.calls == [("pull", "sonar", "s1"), ("pull", "doab", "s1"), ("push", "r")]
    meta = json.loads((out / "run.json").read_text())
    assert meta["config"]["empty_window_ratio"] == 0.5 and meta["head"]["kind"] == "linear"
    assert meta["train"] == {"documents": 2, "windows": 3, "windows_total": 4} and "eval_f1" in meta["val"]
    assert set(meta["scores"]) == {"sonar:s1:val", "sonar:s1:test", "doab:s1:all"}
    assert set(meta["durations"]) == {"data", "train", "evaluate"} and "git_commit" in meta
    assert (out / "eval-doab-s1-all-documents.csv").exists() and (out / "trainer_state.json").exists()
    assert any((out / "logs").rglob("events.out.tfevents.*"))
    assert isinstance(core.load_model(out), core.LiltTagger)
    with pytest.raises(FileExistsError):
        train.run(cfg, tmp_path, SOURCES, QUIET, None, None)


def test_bad_download_stops_before_training(tmp_path):
    remote = Remote(mismatched=["a.parquet"])
    cfg = tiny_config(tmp_path / "none")
    with pytest.raises(ValueError):
        train.run(cfg, tmp_path, SOURCES, QUIET, remote.pull, remote.push)
    assert remote.calls == [("pull", "sonar", "s1")]


def test_mlp_head_with_head_warmup_then_chained_run(tmp_path):
    make_export(tmp_path, corpus())
    cfg = tiny_config(tiny_model(tmp_path / "tiny"), run="warm", head="mlp", head_hidden=8, freeze_epochs=1,
                      lr_scheduler="cosine", early_stopping_patience=1, max_docs=1, max_eval_docs=1)
    out = train.run(cfg, tmp_path, SOURCES, QUIET, None, None, score=False)
    meta = json.loads((out / "run.json").read_text())
    assert meta["config"]["freeze_epochs"] == 1 and meta["train"]["documents"] == 1 and meta["scores"] == {}
    assert meta["val"]["documents"] == 1
    assert isinstance(core.load_model(out).head.layers[2], core.nn.GELU)
    chained = train.run(tiny_config("warm", run="next"), tmp_path, SOURCES, QUIET, None, None, score=False)
    assert json.loads((chained / "run.json").read_text())["init_run"]["run"] == "warm"
