import re
from dataclasses import dataclass

from rapidfuzz import fuzz

MASK = "#"
MAX_MATCHES = 200
MONTHS = frozenset(
    "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre "
    "januar februar marz april mai juni juli august september oktober november dezember "
    "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre "
    "january february march april may june july august september october november december "
    "jan janv feb fev fevr mar apr avr jun jul juil aug sep sept oct okt ott nov dec dez dic".split()
)
DAY = re.compile(r"^(?:[1-9]|[12]\d|3[01])(?:er|st|nd|rd|th)?$")


@dataclass(frozen=True)
class Match:
    start: int
    end: int
    score: float


def concat(norms: list[str]) -> tuple[str, list[int]]:
    owner = []
    for index, token in enumerate(norms):
        owner.extend([index] * len(token))
    return "".join(norms), owner


def trigrams(text: str) -> set[str]:
    return {text[i:i + 3] for i in range(len(text) - 2)}


def plausible(page_grams: set[str], target: str, min_overlap: float) -> bool:
    grams = trigrams(target)
    return not grams or len(grams & page_grams) / len(grams) >= min_overlap


def best_snap(norms: list[str], target: str, first: int, last: int) -> Match | None:
    best = None
    for start in (first - 1, first, first + 1):
        for end in (last, last + 1, last + 2):
            if 0 <= start < end <= len(norms) and norms[start] and norms[end - 1]:
                score = fuzz.ratio(target, "".join(norms[start:end]))
                if best is None or score > best.score:
                    best = Match(start, end, score)
    return best


def find_spans(
    norms: list[str], target_words: list[str], threshold: float, min_overlap: float = 0.4,
    page_grams: set[str] | None = None,
) -> list[Match]:
    target = "".join(target_words)
    text, owner = concat(norms)
    if not target or not plausible(trigrams(text) if page_grams is None else page_grams, target, min_overlap):
        return []
    if len(text) < len(target):
        match = best_snap(norms, target, 0, len(norms) - 1) if norms else None
        return [match] if match and match.score >= threshold else []
    found: list[Match] = []
    for _ in range(MAX_MATCHES):
        hit = fuzz.partial_ratio_alignment(target, text, score_cutoff=threshold - 10)
        if hit is None or hit.dest_end <= hit.dest_start:
            break
        first, last = owner[hit.dest_start], owner[hit.dest_end - 1]
        match = best_snap(norms, target, first, last)
        lo, hi = hit.dest_start, hit.dest_end
        if match and match.score >= threshold and not any(m.start < match.end and match.start < m.end for m in found):
            found.append(match)
            lo = min(lo, owner.index(match.start))
            hi = max(hi, len(owner) - owner[::-1].index(match.end - 1))
        text = text[:lo] + MASK * (hi - lo) + text[hi:]
    return sorted(found, key=lambda m: m.start)


def short_date(word: str, year: int) -> bool:
    match = re.search(rf"(?<![\d./-])(\d{{1,2}})[./-](\d{{1,2}})[./-]{year % 100:02d}(?![\d./-])", word)
    if not match:
        return False
    a, b = int(match[1]), int(match[2])
    return (1 <= a <= 31 and 1 <= b <= 12) or (1 <= a <= 12 and 1 <= b <= 31)


def find_years(words: list[str], norms: list[str], year: int) -> list[Match]:
    pattern = re.compile(rf"(?<!\d){year}(?!\d)")
    found = []
    for index, word in enumerate(words):
        if not pattern.search(word) and not short_date(word, year):
            continue
        start = index
        if start > 0 and norms[start - 1] in MONTHS:
            start -= 1
            if start > 0 and DAY.match(norms[start - 1]):
                start -= 1
        found.append(Match(start, index + 1, 100.0))
    return found
