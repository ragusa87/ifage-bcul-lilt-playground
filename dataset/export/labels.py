from collections.abc import Iterable
from dataclasses import dataclass

from ifage_common.normalize import norm, norm_words
from ifage_common.pages import Page

from matching import find_spans, find_years, trigrams


@dataclass(frozen=True)
class Labels:
    title: str | None
    subtitle: str | None
    authors: tuple[str, ...]
    year: int | None


@dataclass(frozen=True)
class Target:
    field: str
    name: str
    words: tuple[str, ...]


@dataclass(frozen=True)
class Thresholds:
    title: float = 90
    author: float = 90
    author_min_chars: int = 4


@dataclass(frozen=True)
class Location:
    field: str
    target: str
    page: int
    word_start: int
    word_end: int
    score: float
    box: tuple[int, int, int, int]


def inverted(name: str) -> str | None:
    parts = name.split()
    return " ".join([parts[-1], *parts[:-1]]) if len(parts) > 1 else None


def targets(labels: Labels, thresholds: Thresholds) -> list[Target]:
    found = []
    title, subtitle = (labels.title or "").strip(), (labels.subtitle or "").strip()
    if title and subtitle:
        found.append(Target("title", "title+subtitle", tuple(norm_words(f"{title} {subtitle}"))))
    if title:
        found.append(Target("title", "title", tuple(norm_words(title))))
    if subtitle:
        found.append(Target("title", "subtitle", tuple(norm_words(subtitle))))
    for index, author in enumerate(labels.authors, start=1):
        for name, variant in ((f"author:{index}", author), (f"author:{index}:inverted", inverted(author))):
            words = tuple(norm_words(variant or ""))
            if len("".join(words)) >= thresholds.author_min_chars:
                found.append(Target("author", name, words))
    return [t for t in found if t.words]


def union(boxes: Iterable[tuple[int, int, int, int]]) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = zip(*boxes, strict=True)
    return min(x0), min(y0), max(x1), max(y1)


def locate_page(page: Page, labels: Labels, wanted: list[Target], thresholds: Thresholds) -> list[Location]:
    if not page.words:
        return []
    norms = [norm(w) for w in page.words]
    grams = trigrams("".join(norms))
    found = []
    for target in wanted:
        threshold = thresholds.title if target.field == "title" else thresholds.author
        for m in find_spans(norms, list(target.words), threshold, page_grams=grams):
            found.append(Location(target.field, target.name, page.number, m.start, m.end, m.score,
                                  union(page.boxes[m.start:m.end])))
    if labels.year:
        for m in find_years(list(page.words), norms, labels.year):
            found.append(Location("date", "year", page.number, m.start, m.end, m.score,
                                  union(page.boxes[m.start:m.end])))
    return found


def locate(pages: Iterable[Page], labels: Labels, thresholds: Thresholds = Thresholds()) -> list[Location]:
    wanted = targets(labels, thresholds)
    return [loc for page in pages for loc in locate_page(page, labels, wanted, thresholds)]
