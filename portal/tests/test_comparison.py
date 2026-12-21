import comparison

EVAL = {"eval_f1": 0.7, "eval_f1_title": 0.6, "eval_f1_author": 0.8, "eval_f1_date": 0.9, "eval_loss": 0.01}
HISTORY = [{"epoch": 0.5, "loss": 0.2}, {"epoch": 1.0, **EVAL}, {"epoch": 2.0, **EVAL, "eval_f1": 0.75},
           {"epoch": 2.0, **EVAL, "eval_f1": 0.7}]


def scores(m: dict) -> dict:
    return {f: m["all"].get(f, {}).get("accuracy") for f in ("title", "author", "year")}


def record(run="fast", own=None, config="fast"):
    return {"run": run, "config": config, "own": own if own is not None else
            {"val": {"all": {"title": {"accuracy": 0.9}}}, "test": {"limit": 3, "all": {}}}}


def test_epoch_f1_keeps_the_first_eval_of_each_epoch():
    f1 = comparison.epoch_f1(HISTORY)
    assert f1["all"] == [[1.0, 0.7], [2.0, 0.75]] and f1["date"] == [[1.0, 0.9], [2.0, 0.9]]


def test_split_scores_skip_limited_evals():
    assert comparison.split_scores(record(), scores) == {
        "val": {"title": 0.9, "author": None, "author_exact": None, "year": None}}


def test_series_without_history_or_scores_is_dropped():
    assert comparison.series(record(own={}), [], scores) is None
    assert comparison.series(record(), [], scores)["f1"]["all"] == []


def test_smoke_runs_go_last_unchecked():
    items = [comparison.series(record("smoke-s3", config="smoke"), HISTORY, scores), None,
             comparison.series(record("fast"), HISTORY, scores)]
    data = comparison.chart_data(items)
    assert [(s["run"], s["checked"]) for s in data] == [("fast", True), ("smoke-s3", False)]
