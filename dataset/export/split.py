import random
import re
import warnings
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np
from ifage_common.normalize import norm

GRID = 16
SCALE = 1000
SPLITS = ("train", "val", "test")
VERSION_TOKEN = re.compile(r"[a-z]+")


@dataclass(frozen=True)
class DocInfo:
    id: str
    title: str | None = None
    author: str | None = None
    institution: str | None = None
    series: str | None = None
    producer: str | None = None
    year: int | None = None
    cluster: int | None = None
    sha256: str | None = None


@dataclass(frozen=True)
class Ratios:
    train: float = 0.8
    val: float = 0.1
    test: float = 0.1

    @classmethod
    def parse(cls, text: str) -> "Ratios":
        values = [float(v) for v in text.split(",")]
        if len(values) != 3 or any(v < 0 for v in values) or abs(sum(values) - 1) > 1e-6:
            raise ValueError(f"ratios must be three non-negative numbers summing to 1, got {text!r}")
        return cls(*values)


def fingerprint(boxes: Iterable[Sequence[int]], width: float, height: float) -> np.ndarray:
    grid = np.zeros((GRID, GRID))
    cell = SCALE / GRID
    for x0, y0, x1, y1 in boxes:
        for gy in range(int(y0 // cell), min(GRID, int(y1 // cell) + 1)):
            dy = min(y1, (gy + 1) * cell) - max(y0, gy * cell)
            for gx in range(int(x0 // cell), min(GRID, int(x1 // cell) + 1)):
                dx = min(x1, (gx + 1) * cell) - max(x0, gx * cell)
                if dx > 0 and dy > 0:
                    grid[gy, gx] += dx * dy / (cell * cell)
    aspect = width / height if height else 0.0
    return np.append(np.minimum(grid, 1).ravel(), aspect)


def cluster_layouts(fingerprints: np.ndarray, min_cluster_size: int = 10) -> list[int | None]:
    if len(fingerprints) < max(2, min_cluster_size):
        return [None] * len(fingerprints)
    from sklearn.cluster import HDBSCAN

    labels = HDBSCAN(min_cluster_size=min_cluster_size, copy=True).fit_predict(fingerprints)
    return [None if label < 0 else int(label) for label in labels]


def producer_family(*values: str | None) -> str | None:
    for value in values:
        tokens = [t for t in VERSION_TOKEN.findall((value or "").casefold()) if len(t) > 1]
        if tokens:
            return " ".join(tokens[:3])
    return None


def dedup_key(doc: DocInfo) -> str | None:
    title = norm(doc.title or "")
    return f"{title}|{norm(doc.author or '')}" if title else None


def content_key(doc: DocInfo) -> str | None:
    return doc.sha256


def layout_key(doc: DocInfo) -> str | None:
    if doc.cluster is None:
        return None
    return "|".join([str(doc.cluster), norm(doc.institution or ""), norm(doc.series or ""), doc.producer or ""])


class UnionFind:
    def __init__(self, items: Iterable[str]):
        self.parent = {item: item for item in items}

    def find(self, item: str) -> str:
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb, key=sort_key)] = min(ra, rb, key=sort_key)


def sort_key(doc_id: str) -> tuple[int, str]:
    return len(doc_id), doc_id


def group_ids(docs: Sequence[DocInfo]) -> dict[str, str]:
    uf = UnionFind(d.id for d in docs)
    for key_fn in (dedup_key, layout_key, content_key):
        first: dict[str, str] = {}
        for doc in docs:
            key = key_fn(doc)
            if key is not None:
                uf.union(first.setdefault(key, doc.id), doc.id)
    return {d.id: f"g{uf.find(d.id)}" for d in docs}


def decade(year: int | None) -> str:
    return f"{year // 10 * 10}s" if year else "none"


def assign(groups: dict[str, str], strata: dict[str, str], pinned: set[str], ratios: Ratios, seed: int,
           test_cap: float = 0.05) -> dict[str, str]:
    members: dict[str, list[str]] = defaultdict(list)
    for doc_id, group in groups.items():
        members[group].append(doc_id)
    result: dict[str, str] = {}
    pinned_groups = {groups[d] for d in pinned if d in groups}
    for group in pinned_groups:
        result.update(dict.fromkeys(members[group], "test"))
    cap = max(1, test_cap * ratios.test * len(groups))
    for group, ids in members.items():
        if group not in pinned_groups and len(ids) > cap:
            result.update(dict.fromkeys(ids, "train"))
    free = sorted((d for d in groups if d not in result), key=sort_key)
    result.update(_fold_split(free, groups, strata, ratios, seed))
    return result


def _fold_split(ids: list[str], groups: dict[str, str], strata: dict[str, str], ratios: Ratios,
                seed: int) -> dict[str, str]:
    if not ids:
        return {}
    folds = 20
    counts = {"test": round(ratios.test * folds), "val": round(ratios.val * folds)}
    distinct = len({groups[d] for d in ids})
    largest_stratum = max(Counter(strata[d] for d in ids).values())
    if distinct < folds or largest_stratum < folds or len({strata[d] for d in ids}) < 2:
        return _greedy_split(ids, groups, ratios, seed)
    from sklearn.model_selection import StratifiedGroupKFold

    splitter = StratifiedGroupKFold(n_splits=folds, shuffle=True, random_state=seed)
    fold_of = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        for fold, (_, held) in enumerate(splitter.split(ids, [strata[d] for d in ids], [groups[d] for d in ids])):
            for index in held:
                fold_of[ids[index]] = fold
    return {d: "test" if f < counts["test"] else "val" if f < counts["test"] + counts["val"] else "train"
            for d, f in fold_of.items()}


def _greedy_split(ids: list[str], groups: dict[str, str], ratios: Ratios, seed: int) -> dict[str, str]:
    members: dict[str, list[str]] = defaultdict(list)
    for doc_id in ids:
        members[groups[doc_id]].append(doc_id)
    order = sorted(members, key=sort_key)
    random.Random(seed).shuffle(order)
    targets = {"test": ratios.test * len(ids), "val": ratios.val * len(ids)}
    filled = {"test": 0, "val": 0}
    result = {}
    for group in order:
        split = next((s for s in ("test", "val") if filled[s] + len(members[group]) / 2 <= targets[s]), "train")
        if split != "train":
            filled[split] += len(members[group])
        result.update(dict.fromkeys(members[group], split))
    return result
