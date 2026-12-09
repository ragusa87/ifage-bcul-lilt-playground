import os

import pymupdf
import pytest

from analysis import (
    Analysis, analyse, analyse_isolated, classify, count_chars, isolated, layout_changed, needs_ocr, visual_turns,
    visual_turns_isolated,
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


def scan_like(path, rotations):
    doc = pymupdf.open()
    for rotation in rotations:
        page = doc.new_page(width=300, height=500)
        page.draw_rect(pymupdf.Rect(20, 20, 140, 120), color=(0, 0, 0), fill=(0, 0, 0))
        page.draw_rect(pymupdf.Rect(20, 300, 60, 480), color=(0, 0, 0), fill=(0, 0, 0))
        page.set_rotation(rotation)
    doc.save(path)
    return path


def flattened(src, path):
    out = pymupdf.open()
    with pymupdf.open(src) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=72)
            new = out.new_page(width=page.rect.width, height=page.rect.height)
            new.insert_image(new.rect, pixmap=pix)
    out.save(path)
    return path


def test_analyse_records_rotation_flags(tmp_path):
    assert analyse(scan_like(tmp_path / "a.pdf", [0, 180])).rotations == (0, 180)


def test_visual_turns_ignores_a_storage_change(tmp_path):
    before = scan_like(tmp_path / "before.pdf", [90, 270, 0])
    after = flattened(before, tmp_path / "after.pdf")
    with pymupdf.open(before) as a, pymupdf.open(after) as b:
        assert [layout_changed(x, y) for x, y in zip(a, b)] == [True, True, False]
    assert visual_turns(before, after) == []


def test_visual_turns_finds_real_turns(tmp_path):
    before = scan_like(tmp_path / "before.pdf", [0, 0, 0])
    after = scan_like(tmp_path / "after.pdf", [90, 0, 180])
    assert visual_turns(before, after) == [(1, 90), (3, 180)]
    assert visual_turns_isolated(before, after) == [(1, 90), (3, 180)]


def test_visual_turns_ignores_blank_pages(tmp_path):
    doc = pymupdf.open()
    doc.new_page()
    doc.save(tmp_path / "before.pdf")
    doc[0].set_rotation(90)
    doc.save(tmp_path / "after.pdf")
    assert visual_turns(tmp_path / "before.pdf", tmp_path / "after.pdf") == []


def test_isolated_reports_mupdf_messages(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Synthetic page")
    good = tmp_path / "good.pdf"
    doc.save(good)
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(good.read_bytes().replace(b"xref", b"xrfe"))
    seen = []
    assert analyse_isolated(broken, on_warning=seen.append).pages == 1
    assert any("repair" in m for m in seen[0])
    seen.clear()
    analyse_isolated(good, on_warning=seen.append)
    assert seen == []


def test_isolated_turns_a_worker_crash_into_an_error():
    with pytest.raises(RuntimeError, match="abort crashed"):
        isolated(os.abort)
