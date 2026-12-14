import random
from collections import Counter

import numpy as np
import pytest

import split
from split import DocInfo, Ratios


def test_fingerprint_marks_covered_cells_and_aspect():
    fp = split.fingerprint([(0, 0, 62, 62), (500, 500, 1000, 1000)], 600, 800)
    grid = fp[:-1].reshape(16, 16)
    assert grid[0, 0] == pytest.approx(62 * 62 / 62.5**2)
    assert grid[15, 15] == 1 and grid[0, 15] == 0
    assert fp[-1] == pytest.approx(0.75)


def test_cluster_layouts_separates_templates():
    rng = np.random.default_rng(0)
    top = [split.fingerprint([(100, 50 + rng.integers(0, 10), 900, 150)], 600, 800) for _ in range(15)]
    bottom = [split.fingerprint([(100, 800 + rng.integers(0, 10), 900, 950)], 600, 800) for _ in range(15)]
    labels = split.cluster_layouts(np.array(top + bottom), min_cluster_size=5)
    assert len(set(labels[:15])) == 1 and len(set(labels[15:])) == 1 and labels[0] != labels[15]


def test_cluster_layouts_too_few_documents():
    assert split.cluster_layouts(np.zeros((3, 257)), min_cluster_size=10) == [None, None, None]


@pytest.mark.parametrize(("values", "expected"), [
    (("pdfTeX-1.40.21",), "pdftex"),
    (("Microsoft® Word 2016", None), "microsoft word"),
    ((None, "Adobe InDesign CS6 (Macintosh)"), "adobe indesign cs"),
    ((None, ""), None),
])
def test_producer_family(values, expected):
    assert split.producer_family(*values) == expected


def test_groups_join_duplicates_and_shared_layouts():
    docs = [
        DocInfo("1", "Les Oiseaux", "Marie Curie", cluster=0),
        DocInfo("2", "les oiseaux!", "marie curie"),
        DocInfo("3", "Autre", cluster=0),
        DocInfo("4", "Seul", institution="UNIL", producer="pdftex", cluster=1),
        DocInfo("5", "Encore", institution="unil", producer="pdftex", cluster=1),
        DocInfo("6", "Isolé"),
        DocInfo("7", "Ailleurs", institution="UNIL", producer="pdftex", cluster=2),
    ]
    groups = split.group_ids(docs)
    assert groups["1"] == groups["2"] == groups["3"] == "g1"
    assert groups["4"] == groups["5"] == "g4"
    assert groups["6"] == "g6" and groups["7"] == "g7"


def test_metadata_alone_does_not_join_unclustered_documents():
    docs = [DocInfo("1", "A", institution="UNIL", producer="pdftex"),
            DocInfo("2", "B", institution="UNIL", producer="pdftex")]
    groups = split.group_ids(docs)
    assert groups["1"] != groups["2"]


def make_corpus(n=2000, group_size=4):
    groups = {str(i): f"g{i // group_size}" for i in range(n)}
    strata = {str(i): split.decade(1990 + i % 30) for i in range(n)}
    return groups, strata


def test_assign_keeps_groups_together_with_ratios():
    groups, strata = make_corpus()
    result = split.assign(groups, strata, set(), Ratios(), seed=1)
    by_group = {}
    for doc_id, s in result.items():
        assert by_group.setdefault(groups[doc_id], s) == s
    counts = Counter(result.values())
    assert counts["test"] == pytest.approx(200, abs=20) and counts["val"] == pytest.approx(200, abs=20)


def test_assign_is_deterministic():
    groups, strata = make_corpus()
    assert split.assign(groups, strata, set(), Ratios(), 7) == split.assign(groups, strata, set(), Ratios(), 7)


def test_pins_pull_their_group_into_test():
    groups, strata = make_corpus()
    result = split.assign(groups, strata, {"9"}, Ratios(), seed=1)
    assert {result[str(i)] for i in range(8, 12)} == {"test"}


def test_large_groups_go_to_train():
    groups, strata = make_corpus()
    groups.update({str(i): "big" for i in range(100, 130)})
    result = split.assign(groups, strata, set(), Ratios(), seed=1, test_cap=0.05)
    assert {result[str(i)] for i in range(100, 130)} == {"train"}


def test_small_corpus_uses_greedy_split():
    groups = {str(i): f"g{i}" for i in range(10)}
    strata = dict.fromkeys(groups, "2000s")
    result = split.assign(groups, strata, set(), Ratios(0.6, 0.2, 0.2), seed=3)
    assert Counter(result.values()) == {"train": 6, "val": 2, "test": 2}


def test_ratios_parse():
    assert Ratios.parse("0.7,0.15,0.15") == Ratios(0.7, 0.15, 0.15)
    with pytest.raises(ValueError):
        Ratios.parse("0.5,0.5")


def test_random_order_does_not_change_groups():
    docs = [DocInfo(str(i), f"t{i % 5}") for i in range(20)]
    shuffled = docs[:]
    random.Random(0).shuffle(shuffled)
    assert split.group_ids(docs) == split.group_ids(shuffled)


def test_sparse_strata_fall_back_to_greedy():
    groups = {str(i): f"g{i}" for i in range(50)}
    strata = {str(i): split.decade(1900 + 10 * i) for i in range(50)}
    result = split.assign(groups, strata, set(), Ratios(), seed=1)
    assert Counter(result.values()) == {"train": 40, "val": 5, "test": 5}


def test_group_ids_joins_identical_pdfs():
    groups = split.group_ids([DocInfo("1", "A", sha256="h"), DocInfo("2", "B", sha256="h"), DocInfo("3", "C", sha256="k")])
    assert groups["1"] == groups["2"] != groups["3"]
