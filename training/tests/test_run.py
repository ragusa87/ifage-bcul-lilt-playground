import pytest

import fetch
import run
from tests.fixtures import SOURCE

class Recorder:
    def __init__(self, mismatched=()):
        self.calls = []
        self.mismatched = list(mismatched)

    def steps(self) -> run.Steps:
        def pull(source, export, root):
            self.calls.append(("pull", source.name, export))
            return fetch.PullResult(3, self.mismatched)

        def fit(cfg, source, root):
            self.calls.append(("fit", cfg.run, cfg.freeze_epochs))
            return root / "weights" / cfg.run

        def score(name, source, export, split, root):
            self.calls.append(("score", split))
            return {"split": split, "all": {}, "pinned": {}}

        def upload(name, root):
            self.calls.append(("upload", name))
            return f"remote:weights/{name}"

        return run.Steps(pull, fit, score, upload)


def execute(tmp_path, argv, source=SOURCE, recorder=None):
    recorder = recorder or Recorder()
    args = run.parse_args(argv, [source.name])
    run.run(args, source, tmp_path, run.Console(quiet=True), recorder.steps())
    return recorder.calls


def test_steps_run_in_order(tmp_path):
    calls = execute(tmp_path, ["r1", "--source", "sonar", "--export", "s1", "--freeze-epochs", "1"])
    assert calls == [("pull", "sonar", "s1"), ("fit", "r1", 1), ("score", "val"), ("score", "test"), ("upload", "r1")]


def test_skip_pull_and_no_push(tmp_path):
    calls = execute(tmp_path, ["r1", "--source", "sonar", "--export", "s1", "--skip-pull", "--no-push"])
    assert [c[0] for c in calls] == ["fit", "score", "score"]


def test_bad_download_stops_before_training(tmp_path):
    recorder = Recorder(mismatched=["a.parquet"])
    with pytest.raises(ValueError):
        execute(tmp_path, ["r1", "--source", "sonar", "--export", "s1"], recorder=recorder)
    assert [c[0] for c in recorder.calls] == ["pull"]
