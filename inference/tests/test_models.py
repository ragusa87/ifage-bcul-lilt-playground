from models import pick_default, run_path, runs


def make_runs(root, *names):
    for name in names:
        (root / name / "model").mkdir(parents=True)
    return root


def test_runs_merge_every_root_and_skip_missing_ones(tmp_path):
    drive, local = make_runs(tmp_path / "drive", "a", "b"), make_runs(tmp_path / "local", "b", "c")
    (drive / "no-model").mkdir()
    assert runs([drive, local, tmp_path / "unplugged"]) == ["a", "b", "c"]


def test_run_path_prefers_the_first_root(tmp_path):
    drive, local = make_runs(tmp_path / "drive", "b"), make_runs(tmp_path / "local", "b", "c")
    assert run_path([drive, local], "b") == drive / "b"
    assert run_path([drive, local], "c") == local / "c"
    assert run_path([drive, local], "x") is None
    assert run_path([drive, local], "../local/c") is None


def test_pick_default_falls_back_to_an_available_run():
    assert pick_default("stage1-e1", ["baseline", "stage1-e1"]) == "stage1-e1"
    assert pick_default("stage1-e1", ["baseline"]) == "baseline"
    assert pick_default("stage1-e1", []) == "stage1-e1"
