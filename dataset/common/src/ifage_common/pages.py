from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pymupdf

SCALE = 1000


@dataclass(frozen=True)
class Page:
    number: int
    width: float
    height: float
    words: tuple[str, ...]
    boxes: tuple[tuple[int, int, int, int], ...]


def scale_box(box: tuple[float, float, float, float], width: float, height: float) -> tuple[int, int, int, int]:
    def clamp(value: float, size: float) -> int:
        return max(0, min(SCALE, int(SCALE * value / size))) if size > 0 else 0

    x0, y0, x1, y1 = box
    sx0, sy0, sx1, sy1 = clamp(x0, width), clamp(y0, height), clamp(x1, width), clamp(y1, height)
    return min(sx0, sx1), min(sy0, sy1), max(sx0, sx1), max(sy0, sy1)


def read_page(page: pymupdf.Page) -> Page:
    rect = page.rect
    words, boxes = [], []
    for x0, y0, x1, y1, text, *_ in page.get_text("words"):
        words.append(text)
        boxes.append(scale_box((x0 - rect.x0, y0 - rect.y0, x1 - rect.x0, y1 - rect.y0), rect.width, rect.height))
    return Page(page.number + 1, rect.width, rect.height, tuple(words), tuple(boxes))


def extract(path: Path, pages: Iterable[int] | None = None) -> Iterator[Page]:
    with pymupdf.open(path) as doc:
        numbers = range(1, doc.page_count + 1) if pages is None else [n for n in pages if 1 <= n <= doc.page_count]
        for number in numbers:
            yield read_page(doc[number - 1])


def page_count(path: Path) -> int:
    with pymupdf.open(path) as doc:
        return doc.page_count
