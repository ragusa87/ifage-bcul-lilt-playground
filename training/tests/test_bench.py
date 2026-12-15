import json
from itertools import count

import bench
import privacy
import train
from tests.fixtures import SOURCE, corpus, make_export, tiny_model


def test_summarize():
    result = bench.summarize([0.1, 0.3], [2, 4])
    assert result["documents"] == 2 and result["windows"] == 6
    assert result["documents_per_second"] == 5.0 and result["windows_per_second"] == 15.0
    assert result["ms_per_document"]["p50"] == 200.0 and result["ms_per_document"]["max"] == 300.0
    assert result["windows_per_document"] == 3.0


def test_cpu_name(tmp_path):
    info = tmp_path / "cpuinfo"
    info.write_text("processor\t: 0\nmodel name\t: Fake CPU 9000\n")
    assert bench.cpu_name(info) == "Fake CPU 9000" and bench.cpu_name(tmp_path / "none") == ""


def test_time_documents_warms_up_then_times_each():
    calls, ticks = [], count()
    seconds = bench.time_documents(calls.append, ["a", "b", "c"], warmup=1, clock=lambda: next(ticks))
    assert calls == ["a", "a", "b", "c"] and seconds == [1, 1, 1]


def test_bench_writes_numbers_only(tmp_path, monkeypatch):
    monkeypatch.delenv(privacy.SWISS_VAR, raising=False)
    make_export(tmp_path, corpus())
    cfg = train.TrainConfig("r", "sonar", "s1", init=str(tiny_model(tmp_path / "tiny")), max_steps=1, batch_size=2,
                            workers=0)
    train.train(cfg, SOURCE, tmp_path)
    result = bench.bench("r", SOURCE, "s1", "train", tmp_path, device_name="cpu", threads=1)
    assert result["documents"] == 2 and result["windows"] == 4 and result["threads"] == 1
    saved = json.loads((tmp_path / "weights/r/bench-sonar-s1-train-cpu.json").read_text())
    assert saved["windows_per_document"] == 2.0
