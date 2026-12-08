import re

PAGES_RE = re.compile(
    r"(\d+)\s*(?:pages?\b|p\.|pp\.|S\.|Seiten|pagine|f\.|feuillets|Bl\.|Blätter)", re.IGNORECASE
)


def parse_pages(extent: str | None) -> int | None:
    numbers = [int(n) for n in PAGES_RE.findall(extent or "")]
    return max(numbers) if numbers else None
