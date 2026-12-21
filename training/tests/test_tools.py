import json
from itertools import count

import pytest

import core
import tools
import train
from tests.fixtures import SOURCE, SOURCES, corpus, make_export, tiny_config, tiny_model, write_doc
from tests.test_train import QUIET


def test_summarize_times():
    result = tools.summarize_times([0.1, 0.3], [2, 4])
    assert result["documents"] == 2 and result["windows"] == 6
    assert result["documents_per_second"] == 5.0 and result["windows_per_second"] == 15.0
    assert result["ms_per_document"]["p50"] == 200.0 and result["ms_per_document"]["max"] == 300.0
    assert result["windows_per_document"] == 3.0


def test_cpu_name(tmp_path):
    info = tmp_path / "cpuinfo"
    info.write_text("processor\t: 0\nmodel name\t: Fake CPU 9000\n")
    assert tools.cpu_name(info) == "Fake CPU 9000" and tools.cpu_name(tmp_path / "none") == ""


def test_time_documents_warms_up_then_times_each():
    calls, ticks = [], count()
    seconds = tools.time_documents(calls.append, ["a", "b", "c"], warmup=1, clock=lambda: next(ticks))
    assert calls == ["a", "a", "b", "c"] and seconds == [1, 1, 1]


def test_bench_on_an_old_run(tmp_path):
    make_export(tmp_path, corpus())
    run = tmp_path / "weights" / "old"
    tiny_model(run / "model")
    (run / "run.json").write_text(json.dumps({"private": False, "source": "sonar", "export": "s1"}))
    result = tools.bench("old", SOURCE, "s1", "train", tmp_path, device_name="cpu", threads=1)
    assert result["documents"] == 2 and result["windows"] == 4 and result["threads"] == 1
    assert json.loads((run / "bench-sonar-s1-train-cpu.json").read_text())["windows_per_document"] == 2.0


def test_regex_year_reads_first_pages_then_last():
    assert tools.regex_year({1: ["Titre"], 2: ["Lausanne", "©2019"], 9: ["1998"]}) == 2019
    assert tools.regex_year({9: ["vu", "en", "1450,", "1872"], 1: ["sans", "date"]}) == 1872
    assert tools.regex_year({1: ["12345", "2100"]}) is None


def test_baseline_scores_year_only(tmp_path):
    make_export(tmp_path, corpus())
    metrics = tools.baseline(SOURCE, "s1", ("train", "val", "test"), tmp_path)
    assert set(metrics["all"]) == {"year"} and metrics["all"]["year"]["accuracy"] == 1.0
    assert (tmp_path / "baselines/regex-year/eval-sonar-s1-all-documents.csv").exists()


def test_curves_and_plot(tmp_path):
    history = [{"epoch": 0.5, "loss": 0.3, "step": 1}, {"epoch": 1.0, "eval_loss": 0.2, "eval_f1": 0.5,
                                                         "eval_f1_title": 0.4}]
    lines = tools.curves(history)
    assert lines["train loss"] == [(0.5, 0.3)] and lines["span F1"] == [(1.0, 0.5)] and lines["date"] == []
    checkpoint = tmp_path / "checkpoints" / "checkpoint-9"
    checkpoint.mkdir(parents=True)
    (checkpoint / "trainer_state.json").write_text(json.dumps({"log_history": history}))
    assert tools.plot(tmp_path).stat().st_size > 1000


def test_experiments_table(tmp_path):
    make_export(tmp_path, corpus())
    cfg = tiny_config(tiny_model(tmp_path / "tiny"), run="try", empty_window_ratio=0.5)
    train.run(cfg, tmp_path, SOURCES, QUIET, None, None)
    old = tmp_path / "weights" / "stage1"
    old.mkdir()
    (old / "run.json").write_text(json.dumps({"private": False, "source": "sonar", "export": "s2", "seconds": 37472,
                                              "config": {"learning_rate": 5e-5, "epochs": 5}}))
    older = tmp_path / "weights" / "stage1-e1"
    older.mkdir()
    (older / "run.json").write_text(json.dumps({"private": False}))
    (older / "eval-sonar-s2-val.json").write_text(json.dumps(
        {"source": "sonar", "export": "s2", "split": "val", "all": {"title": {"accuracy": 0.838}}}))
    (older / "eval-sonar-s2-val-reviewed.json").write_text(json.dumps(
        {"run": "stage1-e1", "source": "sonar", "export": "s2", "split": "val", "labels": "reviewed",
         "all": {"title": {"accuracy": 0.9, "documents": 40}}}))
    tools.baseline(SOURCE, "s1", ("test",), tmp_path)
    table = tools.experiments(tmp_path, core.load_config("baseline"))
    assert "## Hand-checked labels" in table and "| stage1-e1 | sonar/s2 | val | 40 | 0.900 / - / - |" in table
    rows = {line.split(" | ")[0][2:]: line for line in table.split("## Hand")[0].splitlines()
            if line.startswith(("| try", "| stage1"))}
    assert "| sonar/s2 | not recorded | 0.838 / - / - |" in rows["stage1-e1"]
    assert "epochs=5" in rows["stage1"] and "empty_window_ratio=1.0" in rows["stage1"] and "10 h 25 min" in rows["stage1"]
    assert "sonar/s1" in rows["try"] and "max_steps=1" in rows["try"]
    assert "| sonar/s1 | test | 1.000 |" in table


def test_results_snapshot_skips_smoke_runs_and_document_csvs(tmp_path):
    root, dest = tmp_path / "data", tmp_path / "results"
    for run, config in (("fast", "fast"), ("smoke", "smoke"), ("tiny", "smoke")):
        folder = root / "weights" / run
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps({"config": {"config": config}}))
        (folder / "trainer_state.json").write_text("{}")
        (folder / "eval-sonar-s3-val.json").write_text("{}")
        (folder / "eval-sonar-s3-val-documents.csv").write_text("id\n")
    baseline = root / "baselines" / "regex-year"
    baseline.mkdir(parents=True)
    (baseline / "eval-sonar-s3-test.json").write_text("{}")
    (baseline / "eval-sonar-s3-test-documents.csv").write_text("id\n")
    copied = tools.results_snapshot(root, dest)
    assert sorted(str(p.relative_to(dest)) for p in copied) == [
        "baselines/regex-year/eval-sonar-s3-test.json", "weights/fast/eval-sonar-s3-val.json",
        "weights/fast/run.json", "weights/fast/trainer_state.json"]


def test_write_doc_fixture_has_no_labels(tmp_path):
    write_doc(tmp_path / "x.parquet", "x", [(["a"], ["O"])])
    assert core.read_words(tmp_path / "x.parquet") == {1: ["a"]}


def checkpoint(root, run, step, cfg=None):
    folder = root / "weights" / run / "checkpoints" / f"checkpoint-{step}"
    if cfg:
        core.build_tagger(cfg.init, cfg).save_pretrained(folder)
    else:
        tiny_model(folder)
    (folder / "trainer_state.json").write_text(json.dumps({"epoch": 1.0, "log_history": []}))
    return folder


def test_snapshot_copies_a_checkpoint_of_a_run_still_training(tmp_path):
    cfg = tiny_config(tiny_model(tmp_path / "base"), head="mlp", head_hidden=8)
    checkpoint(tmp_path, "base-run", 40, cfg)
    core.dump(tmp_path / "weights" / "base-run" / train.STARTED, {"config": {"source": "sonar", "export": "s3"}})
    out = tools.snapshot(tmp_path, "base-run", 40)
    meta = json.loads((out / "run.json").read_text())
    assert out.name == "base-run-step40" and meta["from"] == "base-run/checkpoint-40" and meta["epoch"] == 1.0
    assert meta["source"] == "sonar" and meta["export"] == "s3"
    assert isinstance(core.load_model(out), core.LiltTagger) and (out / "trainer_state.json").exists()


def test_snapshot_waits_for_the_checkpoint_and_refuses_to_overwrite(tmp_path):
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        checkpoint(tmp_path, "old", 7)

    out = tools.snapshot(tmp_path, "old", 7, "old-e1", wait=5, sleep=sleep)
    assert waits == [5] and isinstance(core.load_model(out), core.LiltForTokenClassification)
    with pytest.raises(FileExistsError):
        tools.snapshot(tmp_path, "old", 7, "old-e1")
    with pytest.raises(FileNotFoundError):
        tools.snapshot(tmp_path, "old", 8)


def test_experiment_record_splits_own_and_outside_scores(tmp_path):
    run = tmp_path / "weights" / "r"
    run.mkdir(parents=True)
    (run / "run.json").write_text(json.dumps({"source": "sonar", "export": "s3", "durations": {"train": 600},
                                              "config": {"config": "fast", "epochs": 1}}))
    for source, export, split, title in (("sonar", "s3", "val", 0.8), ("doab", "d2", "test", 0.6)):
        (run / f"eval-{source}-{export}-{split}.json").write_text(json.dumps(
            {"source": source, "export": export, "split": split, "all": {"title": {"accuracy": title}}}))
    record = tools.experiment_record(run, core.load_config("baseline"))
    assert record["config"] == "fast" and record["train_seconds"] == 600 and not record["curves"]
    assert tools.field_scores(record["own"]["val"]) == {"title": 0.8, "author": None, "author_exact": None, "year": None}
    assert [m["source"] for m in record["outside"]] == ["doab"] and record["changes"]["epochs"] == 1
    assert tools.runs(tmp_path) == [run]


def test_accuracies_show_the_exact_author_score():
    m = {"all": {"title": {"accuracy": 0.9}, "author": {"accuracy": 0.8, "exact": 0.6}, "year": {"accuracy": 0.7}}}
    assert tools.accuracies(m) == "0.900 / 0.800 (0.600) / 0.700"
    assert tools.accuracies({"all": {"year": {"accuracy": 0.5}}}).split(" / ", 2)[2] == "0.500"
