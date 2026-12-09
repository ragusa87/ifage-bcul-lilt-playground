import os

import pymupdf
import pytest

from analysis import (
    Analysis, analyse, analyse_isolated, classify, count_chars, isolated, needs_ocr, page_rotations,
    rotated_pages, rotation_change, rotation_change_isolated,
)


@pytest.mark.parametrize(
    "chars, expected",
    [
        ([120, 80, 3], "born_digital"),
        ([0, 0, 0], "scanned"),
        ([], "scanned"),
        ([500, 0, 300], "mixed"),
    ],
)
def test_classify(chars, expected):
    assert classify(chars) == expected


def test_classify_threshold():
    assert classify([5, 50], min_chars=10) == "mixed"


def test_needs_ocr():
    assert not needs_ocr("born_digital")
    assert needs_ocr("scanned")
    assert needs_ocr("mixed")


def test_analysis_pages_to_ocr():
    analysis = Analysis((100, 0, 0, 40))
    assert analysis.pages == 4
    assert analysis.chars == 140
    assert analysis.textless_pages == (2, 3)
    assert analysis.pages_to_ocr("skip") == 2
    assert analysis.pages_to_ocr("redo") == 4
    assert analysis.pages_to_ocr("force") == 4
    with pytest.raises(ValueError):
        analysis.pages_to_ocr("strip")


def test_blank_pages_do_not_need_ocr():
    analysis = Analysis((100, 0, 0, 40), blank_pages=frozenset({2}))
    assert analysis.textless_pages == (3,)
    assert analysis.classification == "mixed"
    assert analysis.pages_to_ocr("skip") == 1
    assert Analysis((100, 0), blank_pages=frozenset({2})).classification == "born_digital"
    assert Analysis((0, 0), blank_pages=frozenset({1, 2})).classification == "born_digital"
    assert Analysis((0, 0), blank_pages=frozenset({1})).classification == "scanned"


def test_count_chars_ignores_whitespace():
    assert count_chars(" a b\n\tc ") == 3


def test_analyse_synthetic_pdf(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Synthetic page")
    doc.new_page()
    doc.new_page().draw_rect(pymupdf.Rect(10, 10, 100, 100))
    path = tmp_path / "mixed.pdf"
    doc.save(path)
    analysis = analyse(path)
    assert analyse_isolated(path) == analysis
    assert analysis.chars_per_page == (13, 0, 0)
    assert analysis.blank_pages == {2}
    assert analysis.textless_pages == (3,)
    assert analysis.classification == "mixed"
    assert analysis.rotations == (0, 0, 0)


def test_rotated_pages():
    assert rotated_pages((0, 0, 90, 0), (0, 90, 90, 270)) == [(2, 90), (4, 270)]
    assert rotated_pages((90,), (0,)) == [(1, 270)]
    assert rotated_pages((0, 0), (0, 0)) == []


def test_page_rotations(tmp_path):
    doc = pymupdf.open()
    doc.new_page()
    doc.new_page().set_rotation(180)
    path = tmp_path / "rotated.pdf"
    doc.save(path)
    assert page_rotations(path) == (0, 180)
    assert analyse(path).rotations == (0, 180)
    doc[0].set_rotation(90)
    turned = tmp_path / "turned.pdf"
    doc.save(turned)
    assert rotation_change(path, turned) == [(1, 90)]
    assert rotation_change_isolated(path, turned) == [(1, 90)]


def test_isolated_turns_a_worker_crash_into_an_error():
    with pytest.raises(RuntimeError, match="abort crashed"):
        isolated(os.abort)
