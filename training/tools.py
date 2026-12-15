"""Helpers around runs: inference timing, regex year baseline, training curves, experiments table."""
import json
import shutil
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

import core
from core import Config, SourceConfig

SCORED = ("title", "author", "year")


# bench

def cpu_name(cpuinfo: Path = Path("/proc/cpuinfo")) -> str:
    lines = cpuinfo.read_text().splitlines() if cpuinfo.exists() else []
    return next((line.split(":", 1)[1].strip() for line in lines if line.startswith("model name")), "")


def window_count(path: Path) -> int:
    return sum(len(w) for w in pq.read_table(path, columns=["windows"]).column("windows").to_pylist())


def summarize_times(seconds: Sequence[float], windows: Sequence[int]) -> dict:
    ms = np.asarray(seconds) * 1000
    total = float(np.sum(seconds))
    return {"documents": len(seconds), "windows": int(sum(windows)), "seconds": round(total, 3),
            "documents_per_second": round(len(seconds) / total, 3) if total else None,
            "windows_per_second": round(sum(windows) / total, 3) if total else None,
            "ms_per_document": {k: round(float(f(ms)), 1) for k, f in
                                (("mean", np.mean), ("p50", np.median), ("p95", lambda a: np.percentile(a, 95)),
                                 ("max", np.max))},
            "windows_per_document": round(sum(windows) / len(windows), 2)}


def time_documents(predict: Callable[[Path], dict], paths: Sequence[Path], warmup: int = 2,
                   clock: Callable[[], float] = time.perf_counter) -> list[float]:
    for path in paths[:warmup]:
        predict(path)
    seconds = []
    for path in paths:
        start = clock()
        predict(path)
        seconds.append(clock() - start)
    return seconds


def bench(run: str, source: SourceConfig, export: str, split: str, root: Path, limit: int | None = None,
          batch_size: int = 16, device_name: str | None = None, threads: int = 4) -> dict:
    import torch

    out = core.run_dir(root, run)
    torch.set_num_threads(threads)
    device = torch.device(device_name or ("cuda" if torch.cuda.is_available() else "cpu"))
    start = time.perf_counter()
    model = core.load_model(out).to(device).eval()
    load = time.perf_counter() - start
    paths = [f.path for f in core.load_scoring_set(source, export, (split,), root, limit)[0]]
    seconds = time_documents(lambda p: core.predict_document(model, p, batch_size), paths)
    result = {"run": run, "source": source.name, "export": export, "split": split, "device": str(device),
              "device_name": torch.cuda.get_device_name(device) if device.type == "cuda" else cpu_name(),
              "threads": torch.get_num_threads(), "batch_size": batch_size, "load_seconds": round(load, 2),
              **summarize_times(seconds, [window_count(p) for p in paths])}
    (out / f"bench-{source.name}-{export}-{split}-{device.type}.json").write_text(
        json.dumps(result, indent=2, sort_keys=True))
    return result


# baseline

def regex_year(words_by_page: dict[int, list[str]]) -> int | None:
    """First 4-digit year 1500-2099, reading the first pages then the last pages (the export's page order)."""
    for page in sorted(words_by_page):
        match = core.YEAR.search(" ".join(words_by_page[page]))
        if match:
            return int(match.group(1))
    return None


def regex_fields(path: Path) -> dict:
    return {"title": None, "authors": [], "date": None, "year": regex_year(core.read_words(path))}


def baseline(source: SourceConfig, export: str, splits: Sequence[str], root: Path, limit: int | None = None) -> dict:
    return core.score_export(regex_fields, "regex-year", source, export, splits, root, root / "baselines" / "regex-year",
                             limit, fields=("year",))


# plot

def log_history(run: Path) -> list[dict]:
    states = [run / "trainer_state.json", run / "checkpoints" / "trainer_state.json"]
    states += sorted(run.glob("checkpoints/checkpoint-*/trainer_state.json"),
                     key=lambda p: -int(p.parent.name.rsplit("-", 1)[1]))
    found = next((p for p in states if p.exists()), None)
    if not found:
        raise FileNotFoundError(f"no trainer_state.json in {run} or its checkpoints")
    return json.loads(found.read_text())["log_history"]


def curves(history: Sequence[dict]) -> dict[str, list[tuple[float, float]]]:
    keys = {"loss": "train loss", "eval_loss": "val loss", "eval_f1": "span F1", "eval_f1_title": "title",
            "eval_f1_author": "author", "eval_f1_date": "date"}
    return {label: [(h["epoch"], h[key]) for h in history if key in h] for key, label in keys.items()}


def plot(run: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    lines = curves(log_history(run))
    fig, (loss, f1) = plt.subplots(1, 2, figsize=(11, 4))
    for axis, names, title in ((loss, ("train loss", "val loss"), "Loss"),
                               (f1, ("span F1", "title", "author", "date"), "Val span F1")):
        for name in names:
            if lines[name]:
                axis.plot(*zip(*lines[name]), label=name, marker="o" if name != "train loss" else None)
        axis.set(title=title, xlabel="epoch")
        axis.grid(alpha=0.3)
        axis.legend()
    fig.suptitle(run.name)
    fig.tight_layout()
    path = run / "curves.png"
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path


# experiments

IGNORED = ("run", "config", "workers")


def changes(config: dict, reference: Config) -> dict:
    full = {**asdict(Config()), **config}
    full["outside"] = tuple(full.get("outside") or ())
    return {k: full[k] for k, v in asdict(reference).items() if k not in IGNORED and full.get(k) != v}


def accuracies(metrics: dict) -> str:
    scores = " / ".join("-" if metrics["all"].get(f, {}).get("accuracy") is None
                        else f"{metrics['all'][f]['accuracy']:.3f}" for f in SCORED)
    return scores + (f" (first {metrics['limit']})" if metrics.get("limit") else "")


def duration(seconds: float | None) -> str:
    if not seconds:
        return "-"
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} h {minutes:02d} min" if hours else f"{minutes} min"


def evals(folder: Path) -> list[dict]:
    found = [json.loads(p.read_text()) for p in folder.glob("eval-*.json")]
    return sorted(found, key=lambda m: (not m.get("limit"), m["source"], m["export"], m["split"]))


def field_scores(metrics: dict) -> dict[str, float | None]:
    return {f: metrics["all"].get(f, {}).get("accuracy") for f in SCORED}


def experiment_record(run: Path, reference: Config) -> dict:
    meta, scores = core.read_run(run), evals(run)
    config = meta.get("config")
    source = meta.get("source") or next((m["source"] for m in scores), None)
    export = meta.get("export") or next((m["export"] for m in scores), None)
    return {
        "run": run.name,
        "config": (config or {}).get("config"),
        "source": source,
        "export": export,
        "changes": None if config is None else changes(config, reference),
        "own": {m["split"]: m for m in scores if (m["source"], m["export"]) == (source, export)},
        "outside": [m for m in scores if (m["source"], m["export"]) != (source, export)],
        "train_seconds": meta.get("durations", {}).get("train") or meta.get("seconds"),
        "curves": (run / "curves.png").exists(),
    }


def runs(root: Path) -> list[Path]:
    return sorted((p.parent for p in (root / "weights").glob("*/run.json")), key=lambda p: p.stat().st_mtime)


def baseline_records(root: Path) -> list[dict]:
    return evals(root / "baselines" / "regex-year")


def experiment_row(record: dict) -> str:
    changed = ("not recorded" if record["changes"] is None
               else ", ".join(f"{k}={v}" for k, v in record["changes"].items()) or "-")
    own = {split: accuracies(m) for split, m in record["own"].items()}
    outside = [f"{m['source']}/{m['export']} {m['split']}: {accuracies(m)}" for m in record["outside"]]
    return (f"| {record['run']} | {record['config'] or '-'} | {record['source'] or '-'}/{record['export'] or '-'} "
            f"| {changed} | {own.get('val', '-')} | {own.get('test', '-')} | {'<br>'.join(outside) or '-'} "
            f"| {duration(record['train_seconds'])} |")


def experiments(root: Path, reference: Config) -> str:
    lines = ["# Experiments", "",
             "Generated by `just training experiments` from every local `run.json` and `eval-*.json`. Scores are",
             "document-level accuracy, title / author / year. Changes are against `configs/baseline.toml`.", "",
             "| Run | Config | Data | Changes vs baseline | Val | Test | Outside | Train time |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |",
             *(experiment_row(experiment_record(run, reference)) for run in runs(root))]
    baselines = baseline_records(root)
    if baselines:
        lines += ["", "## Regex year baseline", "", "| Data | Split | Year accuracy |", "| --- | --- | --- |",
                  *(f"| {m['source']}/{m['export']} | {m['split']} | {accuracies(m).split(' / ', 2)[2]} |"
                    for m in baselines)]
    return "\n".join(lines) + "\n"


CHECKPOINT_FILES = ("config.json", "model.safetensors")


def checkpoint_ready(folder: Path) -> bool:
    return all((folder / f).exists() for f in (*CHECKPOINT_FILES, "trainer_state.json"))


def snapshot(root: Path, run: str, step: int, name: str | None = None, wait: float = 0,
             sleep: Callable[[float], None] = time.sleep) -> Path:
    """Copy checkpoint-<step> of a run (finished or still training) into its own run folder, ready for eval."""
    source = core.run_dir(root, run) / "checkpoints" / f"checkpoint-{step}"
    out = core.run_dir(root, name or f"{run}-step{step}")
    if (out / "run.json").exists():
        raise FileExistsError(f"{out} already holds a run; pick another name")
    while not checkpoint_ready(source):
        if not wait:
            raise FileNotFoundError(f"{source} is missing or incomplete")
        sleep(wait)
    (out / "model").mkdir(parents=True, exist_ok=True)
    for f in CHECKPOINT_FILES:
        shutil.copy2(source / f, out / "model" / f)
    shutil.copy2(source / "trainer_state.json", out / "trainer_state.json")
    parent = core.read_run(core.run_dir(root, run)) or started_run(core.run_dir(root, run))
    state = json.loads((source / "trainer_state.json").read_text())
    meta = {"run": out.name, "from": f"{run}/checkpoint-{step}", "epoch": state.get("epoch"), "step": step,
            **{k: parent[k] for k in ("source", "export", "config", "head") if k in parent}}
    core.dump(out / "run.json", meta)
    return out


def started_run(folder: Path) -> dict:
    """What a run still training knows about itself (written at its start by train.run)."""
    started = folder / "run-started.json"
    if not started.exists():
        return {}
    config = json.loads(started.read_text())["config"]
    return {"source": config["source"], "export": config["export"], "config": config}
