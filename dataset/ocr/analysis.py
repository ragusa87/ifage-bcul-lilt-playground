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


Warnings = Callable[[list[str]], None]


def with_mupdf_messages(fn: Callable, *args):
    pymupdf.TOOLS.mupdf_display_errors(False)
    pymupdf.TOOLS.mupdf_warnings(reset=True)
    result = fn(*args)
    messages = pymupdf.TOOLS.mupdf_warnings(reset=True).splitlines()
    return result, list(dict.fromkeys(m for m in messages if m.strip()))


def isolated(fn: Callable, *args, on_warning: Warnings = lambda messages: None):
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
        try:
            result, messages = pool.submit(with_mupdf_messages, fn, *args).result()
        except BrokenProcessPool as exc:
            raise RuntimeError(f"{fn.__name__} crashed its worker process") from exc
    if messages:
        on_warning(messages)
    return result


def analyse_isolated(path: Path, min_chars: int = 1, on_warning: Warnings = lambda messages: None) -> Analysis:
    return isolated(analyse, path, min_chars, on_warning=on_warning)


def is_landscape(page: pymupdf.Page) -> bool:
    box = page.mediabox
    return box.width > box.height


def layout_changed(before: pymupdf.Page, after: pymupdf.Page) -> bool:
    return before.rotation != after.rotation or is_landscape(before) != is_landscape(after)


def thumbnail(page: pymupdf.Page, dpi: int, angle: int = 0) -> pymupdf.Pixmap:
    zoom = dpi / 72
    return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom).prerotate(angle), colorspace=pymupdf.csGRAY, alpha=False)


def difference(a: pymupdf.Pixmap, b: pymupdf.Pixmap) -> float:
    if abs(a.width - b.width) > 2 or abs(a.height - b.height) > 2:
        return float("inf")
    width, height = min(a.width, b.width), min(a.height, b.height)
    total = 0
    for y in range(height):
        row_a = a.samples[y * a.stride:y * a.stride + width]
        row_b = b.samples[y * b.stride:y * b.stride + width]
        total += sum(abs(x - z) for x, z in zip(row_a, row_b))
    return total / (width * height) if width and height else float("inf")


def visual_turn(before: pymupdf.Page, after: pymupdf.Page, dpi: int = 16, margin: float = 0.8) -> int:
    target = thumbnail(after, dpi)
    scores = {angle: difference(thumbnail(before, dpi, angle), target) for angle in (0, 90, 180, 270)}
    best = min(scores, key=scores.get)
    runner_up = min(v for k, v in scores.items() if k != best)
    return best if best and scores[best] < margin * runner_up else 0


def visual_turns(before: Path, after: Path, dpi: int = 16) -> list[tuple[int, int]]:
    turns = []
    with pymupdf.open(before) as a, pymupdf.open(after) as b:
        for number, (page_a, page_b) in enumerate(zip(a, b), start=1):
            if layout_changed(page_a, page_b):
                angle = visual_turn(page_a, page_b, dpi)
                if angle:
                    turns.append((number, angle))
    return turns


def visual_turns_isolated(
    before: Path, after: Path, on_warning: Warnings = lambda messages: None
) -> list[tuple[int, int]]:
    return isolated(visual_turns, before, after, on_warning=on_warning)
