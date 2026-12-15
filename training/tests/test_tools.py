import json
from itertools import count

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
    tools.baseline(SOURCE, "s1", ("test",), tmp_path)
    table = tools.experiments(tmp_path, core.load_config("baseline"))
    rows = {line.split(" | ")[0][2:]: line for line in table.splitlines() if line.startswith(("| try", "| stage1"))}
    assert "| sonar/s2 | not recorded | 0.838 / - / - |" in rows["stage1-e1"]
    assert "epochs=5" in rows["stage1"] and "empty_window_ratio=1.0" in rows["stage1"] and "10 h 25 min" in rows["stage1"]
    assert "sonar/s1" in rows["try"] and "max_steps=1" in rows["try"]
    assert "| sonar/s1 | test | 1.000 |" in table


def test_write_doc_fixture_has_no_labels(tmp_path):
    write_doc(tmp_path / "x.parquet", "x", [(["a"], ["O"])])
    assert core.read_words(tmp_path / "x.parquet") == {1: ["a"]}
