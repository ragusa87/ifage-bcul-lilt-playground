from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from ifage_common.pages import Page, extract, page_count
from ifage_common.window import PageWindow

from bio import TAG_FIRST_BODY, select, tags_for
from labels import Labels, Thresholds, locate
from parquet_out import sha256_of, write_document
from windows import load_tokenizer, windows


@dataclass(frozen=True)
class Settings:
    window: PageWindow
    tokenizer: str
    max_length: int = 512
    stride: int = 128
    thresholds: Thresholds = Thresholds()
    tagging: str = TAG_FIRST_BODY


@dataclass(frozen=True)
class BuildTask:
    id: str
    layer: str
    pdf: Path
    labels: Labels
    settings: Settings
    out: Path
    metadata: dict


@dataclass(frozen=True)
class BuildResult:
    pages: int = 0
    windows: int = 0
    sha256: str | None = None
    error: str | None = None


def page_rows(task: BuildTask, pages: list[Page], count: int, tokenizer) -> list[dict]:
    s = task.settings
    by_page = defaultdict(list)
    for loc in select(locate(pages, task.labels, s.thresholds), s.tagging):
        by_page[loc.page].append(loc)
    rows = []
    for page in pages:
        tags = tags_for(len(page.words), by_page[page.number])
        rows.append({
            "id": task.id, "layer": task.layer, "page": page.number, "page_count": count, "width": page.width,
            "height": page.height, "words": list(page.words), "bboxes": [list(b) for b in page.boxes], "tags": tags,
            "windows": windows(tokenizer, list(page.words), list(page.boxes), tags, s.max_length, s.stride),
        })
    return rows


def run(task: BuildTask) -> BuildResult:
    try:
        count = page_count(task.pdf)
        pages = list(extract(task.pdf, task.settings.window.pages(count)))
        rows = page_rows(task, pages, count, load_tokenizer(task.settings.tokenizer))
        windows = write_document(task.out, rows, task.metadata)
        return BuildResult(len(rows), windows, sha256_of(task.out))
    except Exception as exc:
        return BuildResult(error=f"{type(exc).__name__}: {exc}"[:300])
