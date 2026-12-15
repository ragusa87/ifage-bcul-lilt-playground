import importlib.util

import pymupdf
import torch
from ifage_common.window import PageWindow
from transformers import LiltForTokenClassification

import predict
from assemble import Span


def load(name: str, path):
    spec = importlib.util.spec_from_file_location(name, predict.ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


training_fixtures = load("training_fixtures", "training/tests/fixtures.py")
export_windows = load("export_test_windows", "dataset/export/tests/test_windows.py")


class OneTokenPerWord:
    def __call__(self, words, **kwargs):
        return export_windows.FakeEncoding([[0, *range(10, 10 + len(words)), 2]], [[None, *range(len(words)), None]])


def make_pdf(path, pages: list[str]):
    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_text((72, 72), text)
    doc.save(path)
    return path


def test_document_windows_reads_the_page_window(tmp_path):
    pdf = make_pdf(tmp_path / "d.pdf", ["Les oiseaux du lac", "milieu", "Lausanne 2019"])
    items, words, count = predict.document_windows(pdf, OneTokenPerWord(), predict.build.Settings(PageWindow(1, 1), ""))
    assert count == 3 and sorted(words) == [1, 3] and words[3] == ["Lausanne", "2019"]
    assert [w["page"] for w in items] == [1, 3] and items[0]["word_ids"] == [-1, 0, 1, 2, 3, -1]


def test_fields_json():
    fields = {"title": Span("title", 1, 0, 2, "Les oiseaux", 0.912345), "authors": [], "date": None, "year": None}
    assert predict.fields_json(fields) == {"title": {"text": "Les oiseaux", "confidence": 0.9123, "page": 1},
                                           "authors": [], "date": None, "year": None}


def test_predict_returns_fields_and_counts(tmp_path):
    pdf = make_pdf(tmp_path / "d.pdf", ["Les oiseaux du lac", "Marie Curie 2019"])
    model = LiltForTokenClassification.from_pretrained(training_fixtures.tiny_model(tmp_path / "tiny")).eval()
    result = predict.predict(pdf, model, OneTokenPerWord(), torch.device("cpu"))
    assert set(result) == {"title", "authors", "date", "year", "pages", "pages_read", "windows", "seconds"}
    assert result["pages"] == 2 and result["pages_read"] == [1, 2] and result["windows"] == 2


def test_load_explains_missing_setup(tmp_path, monkeypatch):
    import pytest

    import cli

    monkeypatch.delenv("IFAGE_DATA_DIR", raising=False)
    with pytest.raises(cli.SetupError, match="just serve"):
        cli.load("r")
    monkeypatch.setenv("IFAGE_DATA_DIR", str(tmp_path))
    with pytest.raises(cli.SetupError, match="weights-pull r"):
        cli.load("r")
