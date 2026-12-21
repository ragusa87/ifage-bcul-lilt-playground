"""Data of the results page charts: val span F1 per epoch and document accuracy per field, one series per run."""
from collections.abc import Callable, Sequence

F1_KEYS = {"all": "eval_f1", "title": "eval_f1_title", "author": "eval_f1_author", "date": "eval_f1_date"}
SCORE_FIELDS = ("title", "author", "author_exact", "year")
SPLITS = ("val", "test")


def epoch_f1(log_history: Sequence[dict]) -> dict[str, list[list[float]]]:
    """First eval of each epoch; the trainer logs the best checkpoint again at the end with the same epoch."""
    seen, evals = set(), []
    for entry in log_history:
        if "eval_f1" in entry and "epoch" in entry and round(entry["epoch"], 4) not in seen:
            seen.add(round(entry["epoch"], 4))
            evals.append(entry)
    return {name: [[e["epoch"], e[key]] for e in evals if key in e] for name, key in F1_KEYS.items()}


def split_scores(record: dict, field_scores: Callable[[dict], dict]) -> dict[str, dict]:
    own = {split: m for split, m in record["own"].items() if not m.get("limit")}
    return {split: {f: field_scores(own[split]).get(f) for f in SCORE_FIELDS} for split in SPLITS if split in own}


def is_smoke(record: dict) -> bool:
    return record["run"].startswith("smoke") or record.get("config") == "smoke"


def series(record: dict, log_history: Sequence[dict], field_scores: Callable[[dict], dict]) -> dict | None:
    f1, scores = epoch_f1(log_history), split_scores(record, field_scores)
    if not f1["all"] and not scores:
        return None
    return {"run": record["run"], "f1": f1, "scores": scores, "checked": not is_smoke(record)}


def chart_data(items: Sequence[dict | None]) -> list[dict]:
    """Real runs first, smoke runs last and unchecked, so colours go to the runs worth comparing."""
    kept = [s for s in items if s is not None]
    return sorted(kept, key=lambda s: not s["checked"])
