from collections.abc import Iterable

from labels import Location

FIELDS = ("title", "author", "date")
LABELS = ("O", "B-TITLE", "I-TITLE", "B-AUTHOR", "I-AUTHOR", "B-DATE", "I-DATE")
LABEL_IDS = {label: index for index, label in enumerate(LABELS)}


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
