import multiprocessing
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from pathlib import Path

import pymupdf

MODES = ("skip", "redo", "force")


@dataclass(frozen=True)
class Analysis:
    chars_per_page: tuple[int, ...]
    blank_pages: frozenset[int] = frozenset()
    min_chars: int = 1
    rotations: tuple[int, ...] = ()

    @property
    def pages(self) -> int:
        return len(self.chars_per_page)

    @property
    def chars(self) -> int:
        return sum(self.chars_per_page)

    @property
    def textless_pages(self) -> tuple[int, ...]:
        return tuple(
            i + 1 for i, c in enumerate(self.chars_per_page) if c < self.min_chars and i + 1 not in self.blank_pages
        )

    @property
    def classification(self) -> str:
        content = [c for i, c in enumerate(self.chars_per_page) if i + 1 not in self.blank_pages]
        if self.chars_per_page and not content:
            return "born_digital"
        return classify(content, self.min_chars)

    def pages_to_ocr(self, mode: str) -> int:
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        return len(self.textless_pages) if mode == "skip" else self.pages


def classify(chars_per_page: tuple[int, ...] | list[int], min_chars: int = 1) -> str:
    with_text = sum(1 for c in chars_per_page if c >= min_chars)
    if chars_per_page and with_text == len(chars_per_page):
        return "born_digital"
    if with_text == 0:
        return "scanned"
    return "mixed"


def rotated_pages(before: tuple[int, ...], after: tuple[int, ...]) -> list[tuple[int, int]]:
    return [(i, (b - a) % 360) for i, (a, b) in enumerate(zip(before, after), start=1) if a != b]


def needs_ocr(classification: str) -> bool:
    return classification != "born_digital"


def count_chars(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


def is_blank(page: pymupdf.Page) -> bool:
    return not page.get_images() and not page.get_drawings()


def analyse(path: Path, min_chars: int = 1) -> Analysis:
    chars, blank, rotations = [], set(), []
    with pymupdf.open(path) as doc:
        for number, page in enumerate(doc, start=1):
            chars.append(count_chars(page.get_text("text")))
            rotations.append(page.rotation)
            if chars[-1] < min_chars and is_blank(page):
                blank.add(number)
    return Analysis(tuple(chars), frozenset(blank), min_chars, tuple(rotations))


def page_rotations(path: Path) -> tuple[int, ...]:
    with pymupdf.open(path) as doc:
        return tuple(page.rotation for page in doc)


def isolated(fn: Callable, *args):
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
        try:
            return pool.submit(fn, *args).result()
        except BrokenProcessPool as exc:
            raise RuntimeError(f"{fn.__name__} crashed its worker process") from exc


def analyse_isolated(path: Path, min_chars: int = 1) -> Analysis:
    return isolated(analyse, path, min_chars)


def rotation_change(before: Path, after: Path) -> list[tuple[int, int]]:
    return rotated_pages(page_rotations(before), page_rotations(after))


def rotation_change_isolated(before: Path, after: Path) -> list[tuple[int, int]]:
    return isolated(rotation_change, before, after)
