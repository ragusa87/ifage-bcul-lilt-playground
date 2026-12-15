import json
import subprocess

from fastapi.testclient import TestClient

import service

PDF = b"%PDF-1.7\n..."
FIELDS = {"title": {"text": "Les oiseaux", "confidence": 0.9, "page": 1}, "authors": [], "date": None, "year": None,
          "pages": 1, "pages_read": [1], "windows": 1, "seconds": 0.1, "run": "r", "device": "cpu"}
OCR = {"classification": "born_digital", "ocr": False, "ocr_seconds": 0}


def client(predictor=lambda pdf: FIELDS, ocr=None):
    def copy(src, dst):
        dst.write_bytes(src.read_bytes())
        return OCR
    return TestClient(service.create_app(predictor, ocr or copy, run="r"))


def test_page_posts_to_predict():
    response = client().get("/")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    assert 'fetch("predict"' in response.text and 'fetch("health")' in response.text


def test_health():
    assert client().get("/health").json() == {"status": "ok", "run": "r"}


def test_predict_passes_the_ocr_output_to_the_model():
    seen = []
    response = client(lambda pdf: seen.append(pdf.read_bytes()) or FIELDS).post(
        "/predict", files={"file": ("d.pdf", PDF, "application/pdf")})
    assert response.status_code == 200 and seen == [PDF]
    assert response.json()["title"]["text"] == "Les oiseaux" and response.json()["ocr"] == OCR
    assert response.json()["run"] == "r"


def test_rejects_non_pdf():
    assert client().post("/predict", files={"file": ("d.txt", b"hello", "text/plain")}).status_code == 415


def test_ocr_failure_is_422():
    def fail(src, dst):
        raise RuntimeError("ocrmypdf exited with 2")
    response = client(ocr=fail).post("/predict", files={"file": ("d.pdf", PDF, "application/pdf")})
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
