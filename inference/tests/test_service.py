import json
import subprocess

from fastapi.testclient import TestClient

import service
from models import Models

PDF = b"%PDF-1.7\n..."
FIELDS = {"title": {"text": "Les oiseaux", "display": "Les oiseaux", "confidence": 0.9, "page": 1}, "authors": [], "date": None, "year": None,
          "pages": 1, "pages_read": [1], "windows": 1, "seconds": 0.1, "run": "r", "device": "cpu"}
OCR = {"classification": "born_digital", "ocr": False, "ocr_seconds": 0}
SKIPPED = {"classification": None, "ocr": False, "ocr_seconds": 0}


class OneRun(Models):
    def __init__(self, predictor):
        super().__init__([], "r", lambda run: predictor)

    def available(self) -> list[str]:
        return ["r"]


def weights(tmp_path, *runs):
    for run in runs:
        (tmp_path / run / "model").mkdir(parents=True)
    return tmp_path


class FakeSamples:
    def __init__(self, pdf):
        self.path = pdf

    def options(self):
        return {"sources": {"s": ["e1"]}, "splits": ["val", "test"]}

    def documents(self, source, export, split):
        return [{"id": "a", "available": True}] if (source, export, split) == ("s", "e1", "val") else None

    def pdf(self, source, export, doc_id):
        return (self.path, "enriched") if (source, export, doc_id) == ("s", "e1", "a") else None


def client(predictor=lambda pdf: FIELDS, ocr=None, models=None, samples=None):
    def copy(src, dst):
        dst.write_bytes(src.read_bytes() + b"ocr")
        return OCR
    return TestClient(service.create_app(models or OneRun(predictor), ocr or copy, samples=samples))


def test_page_posts_to_predict():
    response = client().get("/")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    assert 'predict("predict"' in response.text and 'fetch("runs")' in response.text and 'fetch("samples")' in response.text
    assert 'class="site"' in response.text and 'href="theme.css"' in response.text
    assert client().get("/theme.css").headers["content-type"].startswith("text/css")


def test_health():
    assert client().get("/health").json() == {"status": "ok", "run": "r"}


def test_predict_reads_the_upload_as_is_by_default():
    seen = []
    response = client(lambda pdf: seen.append(pdf.read_bytes()) or FIELDS).post(
        "/predict", files={"file": ("d.pdf", PDF, "application/pdf")})
    assert response.status_code == 200 and seen == [PDF]
    assert response.json()["title"]["text"] == "Les oiseaux" and response.json()["run"] == "r"
    assert response.json()["ocr"] == {**SKIPPED, "read": "upload"}


def test_predict_with_ocr_passes_the_ocr_output_to_the_model():
    seen = []
    response = client(lambda pdf: seen.append(pdf.read_bytes()) or FIELDS).post(
        "/predict", files={"file": ("d.pdf", PDF, "application/pdf")}, data={"ocr": "true"})
    assert response.status_code == 200 and seen == [PDF + b"ocr"]
    assert response.json()["ocr"] == {**OCR, "read": "ocr"}


def test_rejects_non_pdf():
    assert client().post("/predict", files={"file": ("d.txt", b"hello", "text/plain")}).status_code == 415


def test_ocr_failure_is_422():
    def fail(src, dst):
        raise RuntimeError("ocrmypdf exited with 2")
    response = client(ocr=fail).post("/predict", files={"file": ("d.pdf", PDF, "application/pdf")}, data={"ocr": "1"})
    assert response.status_code == 422 and "ocrmypdf" in response.json()["detail"]


def test_openapi_documents_predict():
    schema = client().get("/openapi.json").json()
    assert "/predict" in schema["paths"] and "Prediction" in schema["components"]["schemas"]


def test_just_ocr_reads_the_last_stdout_line(monkeypatch, tmp_path):
    def run(args, **kwargs):
        assert args[1:4] == ["ocr", "file", str(tmp_path / "a.pdf")]
        return subprocess.CompletedProcess(args, 0, "noise\n" + json.dumps(OCR) + "\n", "")
    monkeypatch.setattr(service.subprocess, "run", run)
    assert service.just_ocr(tmp_path / "a.pdf", tmp_path / "b.pdf") == OCR


def test_runs_lists_runs_with_weights_and_loads_lazily(tmp_path):
    loads = []
    models = Models([weights(tmp_path, "a", "b")], "a", lambda run: loads.append(run) or (lambda pdf: {**FIELDS, "run": run}))
    (tmp_path / "empty").mkdir()
    c = client(models=models)
    assert c.get("/runs").json() == {"runs": ["a", "b"], "default": "a", "loaded": None} and loads == []
    pdf = {"file": ("d.pdf", PDF, "application/pdf")}
    assert c.post("/predict", files=pdf).json()["run"] == "a"
    assert c.post("/predict", files=pdf, data={"run": "b"}).json()["run"] == "b"
    assert c.post("/predict", files=pdf, data={"run": "b"}).status_code == 200
    assert loads == ["a", "b"] and c.get("/runs").json()["loaded"] == "b"


def test_missing_weights_is_409_with_the_pull_hint(tmp_path):
    c = client(models=Models([weights(tmp_path, "a")], "a", lambda run: lambda pdf: FIELDS))
    response = c.post("/predict", files={"file": ("d.pdf", PDF, "application/pdf")}, data={"run": "nope"})
    assert response.status_code == 409 and "just training weights-pull nope" in response.json()["detail"]


def test_portal_nav_marks_the_model_page():
    from ifage_common import ui

    app = service.create_app(Models([], "r", lambda run: None), nav=ui.portal_links(), home="/")
    assert 'href="/model/" class="active"' in TestClient(app).get("/").text


def test_page_warns_when_the_data_dir_is_unreachable():
    problem = "$IFAGE_DATA_DIR is not set or /mnt/drive is not accessible"
    html = TestClient(service.create_app(Models([], "r", lambda run: None), data_problem=problem)).get("/").text
    assert problem + ": only the models whose weights can be reached are listed" in html


def test_page_has_the_no_model_help_with_the_hub_link():
    html = TestClient(service.create_app(Models([], "r", lambda run: None))).get("/").text
    assert '<dialog id="help">' in html and f'href="{service.HUB_URL}"' in html and "just model-pull" in html


def test_page_has_no_warning_when_the_data_dir_is_fine():
    html = TestClient(service.create_app(Models([], "r", lambda run: None))).get("/").text
    assert "whose weights can be reached" not in html


def test_samples_are_empty_without_a_provider():
    c = client()
    assert c.get("/samples").json() == {"sources": {}, "splits": []}
    assert c.get("/samples/s/e1/val").status_code == 404
    assert c.post("/samples/s/e1/predict/a").status_code == 404


def test_samples_list_serve_and_predict(tmp_path):
    (tmp_path / "a.pdf").write_bytes(PDF)
    seen = []
    c = client(lambda pdf: seen.append(pdf.read_bytes()) or FIELDS, samples=FakeSamples(tmp_path / "a.pdf"))
    assert c.get("/samples").json()["sources"] == {"s": ["e1"]}
    assert c.get("/samples/s/e1/val").json() == {"documents": [{"id": "a", "available": True}]}
    assert c.get("/samples/s/e1/test").status_code == 404
    pdf = c.get("/samples/s/e1/pdf/a")
    assert pdf.content == PDF and pdf.headers["content-type"] == "application/pdf"
    assert c.get("/samples/s/e1/pdf/b").status_code == 404
    response = c.post("/samples/s/e1/predict/a", data={"run": "r"})
    assert response.status_code == 200 and response.json()["ocr"] == {**SKIPPED, "read": "enriched"} and seen == [PDF]
    response = c.post("/samples/s/e1/predict/a", data={"run": "r", "ocr": "true"})
    assert response.json()["ocr"] == {**OCR, "read": "ocr"} and seen[-1] == PDF + b"ocr"


def test_runs_info_adds_the_provider_card_to_each_run(tmp_path):
    models = Models([weights(tmp_path, "a", "b")], "a", lambda run: None)
    app = service.create_app(models, samples=None, run_info=lambda run: {"epochs": 3} if run == "a" else None)
    assert TestClient(app).get("/runs/info").json() == {"runs": [{"run": "a", "epochs": 3}, {"run": "b"}]}
    assert client().get("/runs/info").json() == {"runs": [{"run": "r"}]}
