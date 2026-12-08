from dataclasses import dataclass
from pathlib import Path

import pymupdf

MODES = ("skip", "redo", "force")


@dataclass(frozen=True)
class Analysis:
    chars_per_page: tuple[int, ...]
    min_chars: int = 1

    @property
    def pages(self) -> int:
        return len(self.chars_per_page)

    @property
    def chars(self) -> int:
        return sum(self.chars_per_page)

    @property
    def textless_pages(self) -> tuple[int, ...]:
        return tuple(i + 1 for i, c in enumerate(self.chars_per_page) if c < self.min_chars)

    @property
    def classification(self) -> str:
        return classify(self.chars_per_page, self.min_chars)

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


def needs_ocr(classification: str) -> bool:
    return classification != "born_digital"


def count_chars(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


def analyse(path: Path, min_chars: int = 1) -> Analysis:
    with pymupdf.open(path) as doc:
        return Analysis(tuple(count_chars(page.get_text("text")) for page in doc), min_chars)
