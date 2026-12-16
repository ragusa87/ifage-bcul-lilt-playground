import runcards

TEST = {"source": "sonar", "export": "s3", "split": "test", "documents": 10,
        "all": {"title": {"accuracy": 0.9}, "author": {"accuracy": 0.8}}}
VAL = {**TEST, "split": "val"}
OUT = {**TEST, "source": "doab", "export": "d2", "split": "all"}
RECORD = {"source": "sonar", "export": "s3", "changes": {"epochs": 1}, "train_seconds": 600,
          "own": {"val": VAL, "test": TEST}, "outside": [{**OUT, "limit": 10}, OUT, OUT]}
META = {"config": {"epochs": 1, "learning_rate": 5e-5}, "train": {"documents": 3000, "windows": 10389},
        "device": "NVIDIA L4", "git_commit": "53f2aece5fa3"}
HISTORY = [{"epoch": 0.5, "loss": 0.5, "step": 1}, {"epoch": 1.0, "loss": 0.1, "step": 2},
           {"epoch": 1.0, "eval_loss": 0.01, "step": 2}, {"epoch": 1.0, "train_loss": 0.3}]


def test_thin_keeps_the_ends():
    assert runcards.thin(list(range(100)), 5) == [0, 25, 50, 74, 99] and runcards.thin([1, 2], 5) == [1, 2]


def test_loss_points_split_train_and_val():
    assert runcards.loss_points(HISTORY) == {"train": [[0.5, 0.5], [1.0, 0.1]], "val": [[1.0, 0.01]]}


def test_score_rows_take_own_test_then_full_outside_sets():
    rows = runcards.score_rows(RECORD)
    assert [r["label"] for r in rows] == ["sonar s3 test", "doab d2 all"]
    assert rows[0] == {"label": "sonar s3 test", "documents": 10, "title": 0.9, "author": 0.8, "year": None,
                       "author_exact": None}


def test_score_rows_fall_back_to_val():
    assert runcards.score_rows({**RECORD, "own": {"val": VAL}, "outside": []})[0]["label"] == "sonar s3 val"


def test_starting_point():
    assert runcards.starting_point({"from": "stage1/checkpoint-1"}) == "checkpoint stage1/checkpoint-1"
    assert runcards.starting_point({"config": {}, "init_run": {"run": "baseline", "source": "sonar", "export": "s3"}}) \
        == "fine-tuned from baseline (sonar s3)"
    assert runcards.starting_point({"config": {}}) == "plain LiLT" and runcards.starting_point({}) == "not recorded"


def test_card():
    c = runcards.card(RECORD, META, HISTORY)
    assert c["documents"] == 3000 and c["epochs"] == 1 and c["commit"] == "53f2aec" and c["start"] == "plain LiLT"
    assert c["changes"] == {"epochs": 1} and len(c["scores"]) == 2 and c["loss"]["val"] == [[1.0, 0.01]]
    assert runcards.card({**RECORD, "own": {}, "outside": []}, {}, [])["commit"] is None
