import pymupdf
import pytest
from ifage_common.pages import extract

from labels import Labels, Thresholds, inverted, locate, targets


@pytest.fixture
def pdf(tmp_path):
    doc = pymupdf.open()
    cover = doc.new_page(width=600, height=800)
    cover.insert_text((50, 100), "Les oiseaux du lac", fontsize=20)
    cover.insert_text((50, 140), "une étude de terrain")
    cover.insert_text((50, 200), "Marie Curie")
    cover.insert_text((50, 700), "Lausanne, 15 mars 2019")
    body = doc.new_page(width=600, height=800)
    body.insert_text((50, 30), "Les oiseaux du lac")
    body.insert_text((50, 100), "Selon Smith (2019) et Curie Marie")
    doc.new_page(width=600, height=800)
    path = tmp_path / "doc.pdf"
    doc.save(path)
    return path


LABELS = Labels("Les oiseaux du lac", "Une étude de terrain", ("Marie Curie", "Al"), 2019)


def test_inverted():
    assert inverted("Jean Paul Dupont") == "Dupont Jean Paul"
    assert inverted("Platon") is None


def test_targets_skip_short_names():
    names = [t.name for t in targets(LABELS, Thresholds())]
    assert names == ["title+subtitle", "title", "subtitle", "author:1", "author:1:inverted"]


def test_locate_finds_every_occurrence(pdf):
    found = {(loc.target, loc.page) for loc in locate(extract(pdf), LABELS)}
    assert found == {
        ("title+subtitle", 1), ("title", 1), ("subtitle", 1), ("title", 2),
        ("author:1", 1), ("author:1:inverted", 2), ("year", 1), ("year", 2),
    }


def test_location_box_covers_matched_words(pdf):
    date = next(loc for loc in locate(extract(pdf), LABELS) if loc.field == "date" and loc.page == 1)
    assert date.word_end - date.word_start == 3
    x0, y0, x1, y1 = date.box
    assert 80 <= x0 < x1 and 860 <= y0 < y1 <= 890


def test_missing_labels_give_no_location(pdf):
    assert locate(extract(pdf), Labels("Absent du document", None, (), 1850)) == []
