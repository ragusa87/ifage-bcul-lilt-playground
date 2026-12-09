from bio import LABELS, tags_for
from labels import Location


def loc(field, start, end):
    return Location(field, field, 1, start, end, 100.0, (0, 0, 0, 0))


def test_tags_bio_and_adjacent_spans_merge():
    tags = tags_for(8, [loc("title", 1, 3), loc("title", 3, 4), loc("date", 6, 8)])
    assert tags == ["O", "B-TITLE", "I-TITLE", "I-TITLE", "O", "O", "B-DATE", "I-DATE"]


def test_title_wins_over_author_and_date():
    assert tags_for(4, [loc("date", 0, 2), loc("author", 1, 3), loc("title", 2, 4)]) == [
        "B-DATE", "B-AUTHOR", "B-TITLE", "I-TITLE"]


def test_out_of_range_spans_are_clipped():
    assert tags_for(2, [loc("author", 1, 9)]) == ["O", "B-AUTHOR"]
    assert set(tags_for(3, [])) == {"O"} and LABELS[0] == "O"
