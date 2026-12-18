import importlib.util
import json

import pymupdf
import pytest
from ifage_common.window import PageWindow

import predict
import core
from core import Span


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
    assert predict.fields_json(fields, {1: ["Les", "oiseaux"]}) == {
        "title": {"text": "Les oiseaux", "display": "Les oiseaux", "confidence": 0.9123, "page": 1},
        "authors": [], "date": None, "year": None}


def test_fields_json_restores_case_in_display_only():
    fields = {"title": Span("title", 1, 0, 2, "LES OISEAUX", 0.9), "authors": [Span("author", 1, 2, 4, "ANNE DUPUIS", 0.8)],
              "date": None, "year": None}
    out = predict.fields_json(fields, {1: ["LES", "OISEAUX", "ANNE", "DUPUIS"], 2: ["Les", "oiseaux", "Anne", "Dupuis"]})
    assert out["title"]["text"] == "LES OISEAUX" and out["title"]["display"] == "Les oiseaux"
    assert out["authors"][0]["display"] == "Anne Dupuis"


def test_predict_returns_fields_and_counts(tmp_path):
    pdf = make_pdf(tmp_path / "d.pdf", ["Les oiseaux du lac", "Marie Curie 2019"])
    model = core.LiltForTokenClassification.from_pretrained(training_fixtures.tiny_model(tmp_path / "tiny")).eval()
    result = predict.predict(pdf, model, OneTokenPerWord())
    assert set(result) == {"title", "authors", "date", "year", "pages", "pages_read", "windows", "seconds"}
    assert result["pages"] == 2 and result["pages_read"] == [1, 2] and result["windows"] == 2


@pytest.mark.parametrize("head", ["linear", "mlp"])
def test_load_runs_old_and_new_heads_on_a_synthetic_pdf(tmp_path, monkeypatch, head):
    run = tmp_path / "weights" / "r"
    tiny = training_fixtures.tiny_model(tmp_path / "tiny")
    cfg = training_fixtures.tiny_config(tiny, head=head, head_hidden=8)
    core.build_tagger(cfg.init, cfg).save_pretrained(run / "model")
    (run / "run.json").write_text(json.dumps({"head": cfg.head_config()}))
    monkeypatch.setenv("IFAGE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(predict, "load_tokenizer", lambda name: OneTokenPerWord())
    loaded = predict.load("r", device="cpu", threads=2)
    assert isinstance(loaded.model, core.LiltTagger) and core.torch.get_num_threads() == 2
    result = loaded(make_pdf(tmp_path / "d.pdf", ["Les oiseaux du lac", "Marie Curie 2019"]))
    assert result["run"] == "r" and result["device"] == "cpu" and result["windows"] == 2


def test_load_explains_missing_setup(tmp_path, monkeypatch):
    local = tmp_path / "local"
    monkeypatch.delenv("IFAGE_DATA_DIR", raising=False)
    with pytest.raises(predict.SetupError, match="just serve"):
        predict.load("r", local=local)
    monkeypatch.setenv("IFAGE_DATA_DIR", str(tmp_path))
    with pytest.raises(predict.SetupError, match="weights-pull r"):
        predict.load("r", local=local)


def test_load_falls_back_to_the_local_copy_with_its_tokenizer(tmp_path, monkeypatch):
    local = tmp_path / "local"
    tiny = training_fixtures.tiny_model(tmp_path / "tiny")
    core.LiltForTokenClassification.from_pretrained(tiny).save_pretrained(local / "r" / "model")
    (local / "r" / "model" / "tokenizer.json").write_text("{}")
    names = []
    monkeypatch.delenv("IFAGE_DATA_DIR", raising=False)
    monkeypatch.setattr(predict, "load_tokenizer", lambda name: names.append(name) or OneTokenPerWord())
    assert predict.load("r", device="cpu", local=local).run == "r"
    assert names == [str(local / "r" / "model")]


def test_weight_roots_put_the_drive_before_the_local_copy(tmp_path, monkeypatch):
    monkeypatch.delenv("IFAGE_DATA_DIR", raising=False)
    assert predict.weight_roots(tmp_path / "local") == [tmp_path / "local"]
    monkeypatch.setenv("IFAGE_DATA_DIR", str(tmp_path))
    assert predict.weight_roots(tmp_path / "local") == [tmp_path / "weights", tmp_path / "local"]


def test_bundled_tokenizer_only_replaces_the_default(tmp_path):
    (tmp_path / "model").mkdir()
    assert predict.bundled_tokenizer(tmp_path, core.BASE_MODEL) == core.BASE_MODEL
    (tmp_path / "model" / "tokenizer.json").write_text("{}")
    assert predict.bundled_tokenizer(tmp_path, core.BASE_MODEL) == str(tmp_path / "model")
    assert predict.bundled_tokenizer(tmp_path, "other/tokenizer") == "other/tokenizer"
