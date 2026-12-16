"""One card per run for the model page: data, settings that differ from the baseline config, scores, loss curve."""
from collections.abc import Sequence

FIELDS = ("title", "author", "year")
MAX_SERIES = 2
MAX_POINTS = 60


def thin(points: Sequence, limit: int = MAX_POINTS) -> list:
    if len(points) <= limit:
        return list(points)
    step = (len(points) - 1) / (limit - 1)
    return [points[round(i * step)] for i in range(limit)]


def loss_points(log_history: Sequence[dict]) -> dict:
    train = [[e["epoch"], e["loss"]] for e in log_history if "loss" in e and "epoch" in e]
    val = [[e["epoch"], e["eval_loss"]] for e in log_history if "eval_loss" in e and "epoch" in e]
    return {"train": thin(train), "val": val}


def score_row(metrics: dict) -> dict:
    fields = metrics.get("all", {})
    return {"label": f"{metrics['source']} {metrics['export']} {metrics['split']}",
            "documents": metrics.get("documents"),
            **{f: fields.get(f, {}).get("accuracy") for f in FIELDS},
            "author_exact": fields.get("author", {}).get("exact")}


def score_rows(record: dict) -> list[dict]:
    own = {split: m for split, m in record["own"].items() if not m.get("limit")}
    first = own.get("test") or own.get("val")
    picked = ([first] if first else []) + [m for m in record["outside"] if not m.get("limit")]
    return [score_row(m) for m in picked[:MAX_SERIES]]


def starting_point(meta: dict) -> str:
    if meta.get("from"):
        return f"checkpoint {meta['from']}"
    init = meta.get("init_run")
    if init:
        return f"fine-tuned from {init['run']} ({init['source']} {init['export']})"
    return "plain LiLT" if "config" in meta else "not recorded"


def card(record: dict, meta: dict, log_history: Sequence[dict]) -> dict:
    config = meta.get("config") or {}
    train = meta.get("train") or {}
    return {
        "source": record["source"], "export": record["export"], "start": starting_point(meta),
        "documents": train.get("documents"), "windows": train.get("windows"), "epochs": config.get("epochs"),
        "learning_rate": config.get("learning_rate"), "changes": record["changes"],
        "train_seconds": record["train_seconds"], "device": meta.get("device"),
        "commit": (meta.get("git_commit") or "")[:7] or None, "scores": score_rows(record),
        "loss": loss_points(log_history),
    }

