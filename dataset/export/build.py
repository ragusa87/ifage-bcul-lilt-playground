from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from ifage_common.pages import Page, extract, page_count
from ifage_common.window import PageWindow

from bio import tags_for
from labels import Labels, Thresholds, locate
from windows import load_tokenizer, windows


@dataclass(frozen=True)
class Settings:
    window: PageWindow
    tokenizer: str
    max_length: int = 512
    stride: int = 128
    thresholds: Thresholds = Thresholds()


@dataclass(frozen=True)
class BuildTask:
    source: str
    id: str
    layer: str
    pdf: Path
    labels: Labels
    kind: str | None
    language: str | None
    settings: Settings


@dataclass(frozen=True)
class BuildResult:
    rows: list[dict]
    error: str | None = None


def page_rows(task: BuildTask, pages: list[Page], count: int, tokenizer) -> list[dict]:
    s = task.settings
    by_page = defaultdict(list)
    for loc in locate(pages, task.labels, s.thresholds):
        by_page[loc.page].append(loc)
    rows = []
    for page in pages:
        tags = tags_for(len(page.words), by_page[page.number])
        rows.append({
            "source": task.source, "id": task.id, "layer": task.layer, "kind": task.kind, "language": task.language,
            "title": task.labels.title, "subtitle": task.labels.subtitle, "authors": list(task.labels.authors),
            "year": task.labels.year, "page": page.number, "page_count": count, "width": page.width,
            "height": page.height, "words": list(page.words), "bboxes": [list(b) for b in page.boxes], "tags": tags,
            "windows": windows(tokenizer, list(page.words), list(page.boxes), tags, s.max_length, s.stride),
        })
    return rows


def run(task: BuildTask) -> BuildResult:
    try:
        count = page_count(task.pdf)
        pages = list(extract(task.pdf, task.settings.window.pages(count)))
        return BuildResult(page_rows(task, pages, count, load_tokenizer(task.settings.tokenizer)))
    except Exception as exc:
        return BuildResult([], f"{type(exc).__name__}: {exc}"[:300])
