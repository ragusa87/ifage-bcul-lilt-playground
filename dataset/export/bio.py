from collections.abc import Iterable

from labels import Location

FIELDS = ("title", "author", "date")
LABELS = ("O", "B-TITLE", "I-TITLE", "B-AUTHOR", "I-AUTHOR", "B-DATE", "I-DATE")
LABEL_IDS = {label: index for index, label in enumerate(LABELS)}
TAG_ALL, TAG_FIRST_BODY = "all", "first-body"
TAGGING = TAG_FIRST_BODY
MARGIN_TOP, MARGIN_BOTTOM = 100, 900


def in_margin(box: tuple[int, int, int, int]) -> bool:
    return box[3] < MARGIN_TOP or box[1] > MARGIN_BOTTOM


def first_in_body(locations: Iterable[Location]) -> list[Location]:
    kept: dict[tuple[str, str], Location] = {}
    for loc in sorted(locations, key=lambda loc: (loc.page, loc.word_start, loc.word_end)):
        if not in_margin(loc.box):
            kept.setdefault((loc.field, loc.target), loc)
    return list(kept.values())


def select(locations: Iterable[Location], rule: str) -> list[Location]:
    if rule == TAG_ALL:
        return list(locations)
    if rule == TAG_FIRST_BODY:
        return first_in_body(locations)
    raise ValueError(f"unknown tagging rule {rule}")


def tags_for(word_count: int, locations: Iterable[Location]) -> list[str]:
    owner: list[str | None] = [None] * word_count
    for field in reversed(FIELDS):
        for loc in locations:
            if loc.field == field:
                for index in range(max(0, loc.word_start), min(word_count, loc.word_end)):
                    owner[index] = field
    tags = []
    for index, field in enumerate(owner):
        if field is None:
            tags.append("O")
        else:
            prefix = "I" if index > 0 and owner[index - 1] == field else "B"
            tags.append(f"{prefix}-{field.upper()}")
    return tags
