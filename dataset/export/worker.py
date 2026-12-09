from dataclasses import dataclass
from pathlib import Path

from ifage_common.pages import extract, page_count

from labels import Labels, Location, Thresholds, locate


@dataclass(frozen=True)
class Task:
    id: str
    layer: str
    pdf: Path
    labels: Labels
    thresholds: Thresholds


@dataclass(frozen=True)
class Result:
    pages: int | None
    locations: list[Location]
    error: str | None = None


def run(task: Task) -> Result:
    try:
        pages = page_count(task.pdf)
        return Result(pages, locate(extract(task.pdf), task.labels, task.thresholds))
    except Exception as exc:
        return Result(None, [], f"{type(exc).__name__}: {exc}"[:300])
