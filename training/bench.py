import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

import data
import evaluate
from config import SourceConfig, db_path, run_dir
from privacy import read_private, require_swiss


def cpu_name(cpuinfo: Path = Path("/proc/cpuinfo")) -> str:
    lines = cpuinfo.read_text().splitlines() if cpuinfo.exists() else []
    return next((line.split(":", 1)[1].strip() for line in lines if line.startswith("model name")), "")


def window_count(path: Path) -> int:
    return sum(len(w) for w in pq.read_table(path, columns=["windows"]).column("windows").to_pylist())


def summarize(seconds: Sequence[float], windows: Sequence[int]) -> dict:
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
          batch_size: int = 16, device_name: str | None = None, threads: int | None = None) -> dict:
    import torch
    from transformers import LiltForTokenClassification

    out = run_dir(root, run)
    require_swiss(source.private or read_private(out), f"benchmarking {run} on {source.name}")
    if threads:
        torch.set_num_threads(threads)
    device = torch.device(device_name or ("cuda" if torch.cuda.is_available() else "cpu"))
    start = time.perf_counter()
    model = LiltForTokenClassification.from_pretrained(out / "model").to(device).eval()
    load = time.perf_counter() - start
    with sqlite3.connect(db_path(root, source)) as conn:
        paths = [f.path for f in data.export_files(conn, source, export, root, (split,))][:limit]
    pad = model.config.pad_token_id
    seconds = time_documents(lambda p: evaluate.predict_document(model, p, device, pad, batch_size), paths)
    result = {"run": run, "source": source.name, "export": export, "split": split, "device": str(device),
              "device_name": torch.cuda.get_device_name(device) if device.type == "cuda" else cpu_name(),
              "threads": torch.get_num_threads(), "batch_size": batch_size, "load_seconds": round(load, 2),
              **summarize(seconds, [window_count(p) for p in paths])}
    name = f"bench-{source.name}-{export}-{split}-{device.type}.json"
    (out / name).write_text(json.dumps(result, indent=2, sort_keys=True))
    return result
