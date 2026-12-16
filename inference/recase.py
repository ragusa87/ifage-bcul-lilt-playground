"""Restore the case of an all-caps prediction from a mixed-case copy of the same words in the document."""
import re
from collections.abc import Iterable, Mapping, Sequence

UPPER_SHARE = 0.8
NON_WORD = re.compile(r"\W+")


def mostly_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 2 and sum(c.isupper() for c in letters) / len(letters) >= UPPER_SHARE


def key(word: str) -> str:
    return NON_WORD.sub("", word.casefold())


def apply_case(token: str, model: str) -> str:
    letters = iter(c for c in model if c.isalpha())
    return "".join((next(letters, c) if c.isalpha() else c) for c in token)


def find_copy(keys: Sequence[str], pages: Iterable[Sequence[str]]) -> list[str] | None:
    n = len(keys)
    for words in pages:
        kept = [w for w in words if key(w)]
        page_keys = [key(w) for w in kept]
        for start in range(len(kept) - n + 1):
            if page_keys[start:start + n] == keys:
                found = kept[start:start + n]
                if not mostly_upper(" ".join(found)):
                    return found
    return None


def restore_case(text: str, words_by_page: Mapping[int, Sequence[str]]) -> str:
    tokens = text.split()
    keys = [key(t) for t in tokens if key(t)]
    if not keys or not mostly_upper(text):
        return text
    copy = find_copy(keys, (words_by_page[p] for p in sorted(words_by_page)))
    if copy is None:
        return text
    models = iter(copy)
    return " ".join(apply_case(t, next(models)) if key(t) else t for t in tokens)
