import pymupdf
import pytest

from ifage_common.pages import extract, page_count, scale_box


@pytest.fixture
def pdf(tmp_path):
    doc = pymupdf.open()
    first = doc.new_page(width=500, height=1000)
    first.insert_text((50, 100), "Synthetic Title")
    doc.new_page(width=500, height=1000)
    third = doc.new_page(width=500, height=1000)
    third.insert_text((250, 900), "2019")
    path = tmp_path / "doc.pdf"
    doc.save(path)
    return path


def test_scale_box_clamps_and_orders():
    assert scale_box((50, 100, 100, 200), 500, 1000) == (100, 100, 200, 200)
    assert scale_box((-10, 900, 600, 1200), 500, 1000) == (0, 900, 1000, 1000)
    assert scale_box((1, 1, 2, 2), 0, 0) == (0, 0, 0, 0)


def test_extract_all_pages(pdf):
    pages = list(extract(pdf))
    assert [p.number for p in pages] == [1, 2, 3]
    assert pages[0].words == ("Synthetic", "Title")
    assert pages[1].words == ()
    x0, y0, x1, y1 = pages[2].boxes[0]
    assert 490 <= x0 < x1 <= 1000 and 850 <= y0 < y1 <= 910


def test_extract_selected_pages_ignores_out_of_range(pdf):
    assert [p.number for p in extract(pdf, [3, 1, 9])] == [3, 1]
    assert page_count(pdf) == 3
