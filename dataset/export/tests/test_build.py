import pyarrow.parquet as pq
from ifage_common.window import PageWindow

import build
from bio import LABEL_IDS
from labels import Labels
from parquet_out import PageWriter, read_metadata, sha256_of
from tests.fixtures import make_pdf
from tests.test_windows import FakeEncoding


class OneTokenPerWord:
    def __call__(self, words, **kwargs):
        return FakeEncoding([[0, *range(10, 10 + len(words)), 2]], [[None, *range(len(words)), None]])


def task(pdf, first=1, last=1):
    settings = build.Settings(PageWindow(first, last), "fake")
    return build.BuildTask("sonar", "7", "raw", pdf, Labels("Les oiseaux du lac", None, ("Marie Curie",), 2019),
                           "book", "fre", settings)


def test_run_uses_window_and_tags_labels(tmp_path, monkeypatch):
    pdf = tmp_path / "7.pdf"
    make_pdf(pdf, [[(100, "Les oiseaux du lac"), (150, "Marie Curie")], [(100, "milieu 2019")], [(700, "Lausanne 2019")]])
    monkeypatch.setattr(build, "load_tokenizer", lambda name: OneTokenPerWord())
    result = build.run(task(pdf))
    assert result.error is None
    assert [r["page"] for r in result.rows] == [1, 3]
    first, last = result.rows
    assert first["tags"] == ["B-TITLE", "I-TITLE", "I-TITLE", "I-TITLE", "B-AUTHOR", "I-AUTHOR"]
    assert last["tags"] == ["O", "B-DATE"] and last["page_count"] == 3
    assert first["windows"][0]["labels"][1:3] == [LABEL_IDS["B-TITLE"], LABEL_IDS["I-TITLE"]]
    assert all(len(b) == 4 for b in first["bboxes"])


def test_run_reports_errors(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"nope")
    assert build.run(task(bad)).error


def test_writer_roundtrip(tmp_path):
    path = tmp_path / "pages.parquet"
    row = {"source": "sonar", "id": "1", "layer": "raw", "kind": "book", "language": "fre", "title": "T",
           "subtitle": None, "authors": ["A"], "year": 2019, "page": 1, "page_count": 3, "width": 600.0,
           "height": 800.0, "words": ["T"], "bboxes": [[1, 2, 3, 4]], "tags": ["B-TITLE"],
           "windows": [{"input_ids": [0, 5, 2], "bbox": [[0, 0, 0, 0], [1, 2, 3, 4], [0, 0, 0, 0]],
                        "labels": [-100, LABEL_IDS["B-TITLE"], -100], "word_ids": [-1, 0, -1]}]}
    writer = PageWriter(path, {"labels": ["O"]}, batch_rows=1)
    writer.write([row, row])
    writer.close()
    assert (writer.rows, writer.windows) == (2, 2)
    table = pq.read_table(path)
    assert table.num_rows == 2 and table.to_pylist()[0]["windows"][0]["labels"][1] == 1
    assert read_metadata(path) == {"labels": ["O"]} and len(sha256_of(path)) == 64
