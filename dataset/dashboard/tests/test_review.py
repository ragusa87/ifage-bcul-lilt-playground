import sqlite3

import pytest

import review
from tests.fixtures import add_exports


@pytest.fixture
def conn():
    return add_exports(sqlite3.connect(":memory:"))


def values(title="Title 1", subtitle="Sub", authors=("Author 1",), year=2001):
    return {"title": title, "subtitle": subtitle, "authors": list(authors), "year": year}


def test_exports_newest_first_and_split_ids_built_only(conn):
    assert review.exports(conn, "sonar") == ["e2", "e1"]
    assert review.exports(sqlite3.connect(":memory:"), "sonar") == []
    assert review.split_ids(conn, "sonar", "e2", "test") == ["1", "2", "3"]
    assert review.layer(conn, "sonar", "e2", "2") == "enriched"


def test_catalogue_reads_the_labels_view(conn):
    assert review.catalogue(conn, "label_documents", "1") == values()
    assert review.catalogue(conn, "label_documents", "x") is None


def test_statuses_ignore_case_and_accents_and_respect_absent():
    cat = values(title="Économie", authors=("Jean Dupont",))
    same = values(title="economie", authors=("JEAN DUPONT",))
    assert review.statuses(cat, same, ()) == {"title": "same", "author": "same", "year": "same"}
    changed = values(title="Economie politique", authors=("Marie Curie",), year=1999)
    assert review.statuses(cat, changed, {"year"}) == {"title": "corrected", "author": "corrected", "year": "absent"}
    assert review.statuses(cat, values(title="Économie", subtitle=None, authors=("Jean Dupont",)), ())["title"] == "corrected"


def test_clean_parses_the_form():
    assert review.clean(" T ", "", "A\n\n B \n", " 2001 ") == {"title": "T", "subtitle": None, "authors": ["A", "B"],
                                                              "year": 2001}
    assert review.clean("", "", "", "n.d.")["year"] is None


def test_save_get_delete_round_trip(conn):
    assert review.get(conn, "sonar", "1") is None
    assert review.reviewed_ids(conn, "sonar") == set()
    status = {"title": "corrected", "author": "same", "year": "absent"}
    review.save(conn, "sonar", "1", values(title="Real"), status, "note", "e2", "test", "2026-12-16T10:00:00+00:00")
    got = review.get(conn, "sonar", "1")
    assert got["title"] == "Real" and got["authors"] == ["Author 1"] and got["year_status"] == "absent"
    assert got["export"] == "e2" and got["note"] == "note"
    review.save(conn, "sonar", "1", values(), {f: "same" for f in review.FIELDS})
    assert review.get(conn, "sonar", "1")["title"] == "Title 1"
    assert review.reviewed_ids(conn, "sonar") == {"1"}
    review.delete(conn, "sonar", "1")
    assert review.reviewed_ids(conn, "sonar") == set()


def test_summary_counts_reviews_of_the_split_only(conn):
    review.save(conn, "sonar", "1", values(), {"title": "same", "author": "corrected", "year": "same"})
    review.save(conn, "sonar", "4", values(), {"title": "same", "author": "same", "year": "same"})
    s = review.summary(conn, "sonar", "e2", "test")
    assert (s["total"], s["reviewed"]) == (3, 1)
    assert s["fields"]["author"] == {"corrected": 1}


def test_next_unreviewed_wraps_and_skips_reviewed():
    ids = ["1", "2", "3", "4"]
    assert review.next_unreviewed(ids, "2", {"3"}) == "4"
    assert review.next_unreviewed(ids, "4", {"1"}) == "2"
    assert review.next_unreviewed(ids, "1", {"2", "3", "4"}) is None
    assert review.next_unreviewed(ids, "x", set()) == "1"
