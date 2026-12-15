import pytest

from bio import LABELS, TAG_ALL, TAG_FIRST_BODY, select, tags_for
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


def at(field, page, start, y0, target=None):
    return Location(field, target or field, page, start, start + 1, 100.0, (10, y0, 200, y0 + 20))


def test_header_copy_becomes_o_and_first_body_match_is_kept():
    header, body, later = at("title", 1, 0, 30), at("title", 1, 5, 400), at("title", 2, 0, 400)
    assert select([later, body, header], TAG_FIRST_BODY) == [body]
    assert tags_for(6, select([header, body], TAG_FIRST_BODY)) == ["O"] * 5 + ["B-TITLE"]


def test_value_only_in_header_or_footer_stays_untagged():
    assert select([at("author", 1, 0, 50), at("author", 3, 2, 950)], TAG_FIRST_BODY) == []


def test_each_field_and_target_keeps_its_own_first_match():
    title, inverted = at("author", 1, 1, 300, "author:1"), at("author", 1, 3, 300, "author:1:inverted")
    date = at("date", 1, 4, 300, "year")
    assert select([title, inverted, at("author", 2, 0, 300, "author:1"), date], TAG_FIRST_BODY) == [
        title, inverted, date]


def test_overlap_order_kept_after_selection():
    locs = [at("date", 1, 0, 300), Location("author", "author", 1, 0, 2, 100.0, (0, 300, 9, 320)),
            Location("title", "title", 1, 1, 3, 100.0, (0, 300, 9, 320))]
    assert tags_for(3, select(locs, TAG_FIRST_BODY)) == ["B-AUTHOR", "B-TITLE", "I-TITLE"]


def test_all_rule_keeps_every_match():
    locs = [at("title", 1, 0, 30), at("title", 2, 0, 400)]
    assert select(locs, TAG_ALL) == locs
    with pytest.raises(ValueError):
        select(locs, "nope")
