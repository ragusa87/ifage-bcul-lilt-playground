import os
from collections.abc import Mapping
from dataclasses import dataclass

FIRST_VAR = "IFAGE_FIRST_PAGES"
LAST_VAR = "IFAGE_LAST_PAGES"
DEFAULT_FIRST = 5
DEFAULT_LAST = 3


@dataclass(frozen=True)
class PageWindow:
    first: int = DEFAULT_FIRST
    last: int = DEFAULT_LAST

    def pages(self, page_count: int) -> list[int]:
        head = range(1, min(self.first, page_count) + 1)
        tail = range(max(1, page_count - self.last + 1), page_count + 1) if self.last else range(0)
        return sorted({*head, *tail})


def _count(environ: Mapping[str, str], name: str, default: int) -> int:
    raw = environ.get(name, "").strip()
    if not raw:
        return default
    if not raw.isdigit():
        raise ValueError(f"{name}={raw!r} must be a whole number of pages")
    return int(raw)


def from_env(environ: Mapping[str, str] = os.environ) -> PageWindow:
    window = PageWindow(_count(environ, FIRST_VAR, DEFAULT_FIRST), _count(environ, LAST_VAR, DEFAULT_LAST))
    if window.first + window.last == 0:
        raise ValueError(f"{FIRST_VAR} and {LAST_VAR} cannot both be 0")
    return window
