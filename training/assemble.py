import re
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from config import LABELS

FIELDS = ("title", "author", "date")
AUTHOR_MIN_CONFIDENCE = 0.5
YEAR = re.compile(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)")
SHORT_DATE = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{2})(?!\d)")


@dataclass(frozen=True)
class Span:
    field: str
    page: int
    start: int
    end: int
    text: str
    confidence: float


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = np.exp(logits - logits.max(axis=-1, keepdims=True))
    return shifted / shifted.sum(axis=-1, keepdims=True)


def word_probs(word_ids: Sequence[Sequence[int]], logits: Sequence[np.ndarray], n_words: int) -> np.ndarray:
    total, seen = np.zeros((n_words, len(LABELS))), np.zeros(n_words)
    for ids, window_logits in zip(word_ids, logits, strict=True):
        probs, previous = softmax(np.asarray(window_logits)), None
        for position, word in enumerate(ids):
            if word >= 0 and word != previous:
                total[word] += probs[position]
                seen[word] += 1
            previous = word
    total[seen == 0, 0] = 1
    return total / np.maximum(seen, 1)[:, None]


def field_of(label: int) -> str | None:
    name = LABELS[label]
    return None if name == "O" else name[2:].lower()


def spans(words: Sequence[str], probs: np.ndarray, page: int) -> list[Span]:
    found, start, current = [], None, None
    tags = probs.argmax(axis=1)

    def close(end: int) -> None:
        if current is not None:
            b, i = LABELS.index(f"B-{current.upper()}"), LABELS.index(f"I-{current.upper()}")
            conf = float((probs[start:end, b] + probs[start:end, i]).mean())
            found.append(Span(current, page, start, end, " ".join(words[start:end]), conf))

    for index, tag in enumerate(tags):
        field = field_of(int(tag))
        if field is None or field != current or LABELS[tag].startswith("B-"):
            close(index)
            start, current = (index, field) if field else (None, None)
    close(len(tags))
    return found


def year_from(text: str, current_year: int = 2026) -> int | None:
    match = YEAR.search(text)
    if match:
        return int(match.group(1))
    short = SHORT_DATE.search(text)
    if short and 1 <= int(short.group(1)) <= 31 and 1 <= int(short.group(2)) <= 12:
        two = int(short.group(3))
        return 2000 + two if two <= current_year % 100 else 1900 + two
    return None


def pick(candidates: Sequence[Span]) -> dict:
    best = {f: max((s for s in candidates if s.field == f), key=lambda s: s.confidence, default=None) for f in FIELDS}
    authors, names = [], set()
    for span in sorted((s for s in candidates if s.field == "author"), key=lambda s: -s.confidence):
        if span.text.casefold() not in names and (span.confidence >= AUTHOR_MIN_CONFIDENCE or not authors):
            authors.append(span)
            names.add(span.text.casefold())
    dated = sorted((s for s in candidates if s.field == "date"), key=lambda s: -s.confidence)
    date = next((s for s in dated if year_from(s.text)), best["date"])
    return {"title": best["title"], "authors": authors, "date": date,
            "year": year_from(date.text) if date else None}
