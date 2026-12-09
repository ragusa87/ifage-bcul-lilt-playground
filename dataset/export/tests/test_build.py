import pyarrow.parquet as pq
from ifage_common.window import PageWindow

import build
from bio import LABEL_IDS
from labels import Labels
from parquet_out import count_windows, read_metadata, sha256_of, write_document
from tests.fixtures import make_pdf
from tests.test_windows import FakeEncoding


class OneTokenPerWord:
    def __call__(self, words, **kwargs):
        return FakeEncoding([[0, *range(10, 10 + len(words)), 2]], [[None, *range(len(words)), None]])


def task(pdf, out=None, first=1, last=1):
    settings = build.Settings(PageWindow(first, last), "fake")
    return build.BuildTask("7", "raw", pdf, Labels("Les oiseaux du lac", None, ("Marie Curie",), 2019), settings,
                           out or pdf.with_suffix(".parquet"), {"v": 1})


def test_run_writes_one_file_without_doc_labels(tmp_path, monkeypatch):
    pdf = tmp_path / "7.pdf"
    make_pdf(pdf, [[(100, "Les oiseaux du lac"), (150, "Marie Curie")], [(100, "milieu 2019")], [(700, "Lausanne 2019")]])
    monkeypatch.setattr(build, "load_tokenizer", lambda name: OneTokenPerWord())
    out = tmp_path / "in/7.parquet"
    result = build.run(task(pdf, out))
    assert result.error is None and (result.pages, result.windows) == (2, 2) and result.sha256 == sha256_of(out)
    table = pq.read_table(out)
    assert not {"title", "subtitle", "authors", "year", "kind", "language", "source"} & set(table.column_names)
    first, last = table.to_pylist()
    assert [first["page"], last["page"]] == [1, 3]
    assert first["tags"] == ["B-TITLE", "I-TITLE", "I-TITLE", "I-TITLE", "B-AUTHOR", "I-AUTHOR"]
    assert last["tags"] == ["O", "B-DATE"] and last["page_count"] == 3
    assert first["windows"][0]["labels"][1:3] == [LABEL_IDS["B-TITLE"], LABEL_IDS["I-TITLE"]]
    assert read_metadata(out) == {"v": 1} and count_windows(out) == (2, 2)


def test_run_reports_errors(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"nope")
    assert build.run(task(bad)).error


def test_write_document_roundtrip(tmp_path):
    path = tmp_path / "d/1.parquet"
    row = {"id": "1", "layer": "raw", "page": 1, "page_count": 3, "width": 600.0, "height": 800.0, "words": ["T"],
           "bboxes": [[1, 2, 3, 4]], "tags": ["B-TITLE"],
           "windows": [{"input_ids": [0, 5, 2], "bbox": [[0, 0, 0, 0], [1, 2, 3, 4], [0, 0, 0, 0]],
                        "labels": [-100, LABEL_IDS["B-TITLE"], -100], "word_ids": [-1, 0, -1]}]}
    assert write_document(path, [row, row], {"labels": ["O"]}) == 2
    assert not path.with_name("1.parquet.part").exists()
    assert pq.read_table(path).to_pylist()[0]["windows"][0]["labels"][1] == 1
