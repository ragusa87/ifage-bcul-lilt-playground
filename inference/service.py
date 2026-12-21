import argparse
import json
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from ifage_common import ui
from pydantic import BaseModel

from models import MissingWeights, Models, pick_default, runs

TEMPLATES = Jinja2Templates(Path(__file__).resolve().parent / "templates")
ROOT = Path(__file__).resolve().parent.parent
Ocr = Callable[[Path, Path], dict]
RunInfo = Callable[[str], dict | None]
STANDALONE = (ui.Link("model", "Try the model", "./"), ui.Link("docs", "API docs", "docs"))
HUB_URL = "https://huggingface.co/ragusa87/ifage-classify-documents"


class Samples(Protocol):
    def options(self) -> dict: ...

    def documents(self, source: str, export: str, split: str) -> list[dict] | None: ...

    def pdf(self, source: str, export: str, doc_id: str) -> tuple[Path, str] | None: ...


class Field(BaseModel):
    text: str
    display: str
    confidence: float
    page: int


class OcrInfo(BaseModel):
    classification: str | None
    ocr: bool
    ocr_seconds: float
    read: str


class Prediction(BaseModel):
    title: Field | None
    authors: list[Field]
    date: Field | None
    year: int | None
    pages: int
    pages_read: list[int]
    windows: int
    seconds: float
    run: str
    device: str
    ocr: OcrInfo


def just_ocr(src: Path, dst: Path) -> dict:
    done = subprocess.run([shutil.which("just") or "just", "ocr", "file", str(src), str(dst)], cwd=ROOT,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip()[-500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def create_app(models: Models, ocr: Ocr = just_ocr, nav: Sequence[ui.Link] = STANDALONE, home: str = "./",
               samples: Samples | None = None, run_info: RunInfo = lambda run: None,
               data_problem: str | None = None) -> FastAPI:
    app = FastAPI(title="IFAGE metadata extraction", version="0.2.0",
                  description="Title, authors and publication date of a PDF, each with a confidence score")
    lock = threading.Lock()
    header = ui.header(nav, "model", home)
    css = ui.theme_css()

    @app.get("/", include_in_schema=False, response_class=HTMLResponse)
    def page(request: Request):
        return TEMPLATES.TemplateResponse(request, "index.html", {"header": header, "data_problem": data_problem,
                                                                  "hub_url": HUB_URL})

    @app.get("/theme.css", include_in_schema=False)
    def theme() -> Response:
        return Response(css, media_type="text/css")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "run": models.default}

    @app.get("/runs")
    def runs() -> dict:
        return {"runs": models.available(), "default": models.default, "loaded": models.loaded}

    @app.get("/runs/info")
    def runs_info() -> dict:
        return {"runs": [{"run": run, **(run_info(run) or {})} for run in models.available()]}

    def run_model(src: Path, workdir: Path, run: str | None, with_ocr: bool, read: str) -> dict:
        dst = workdir / "input.pdf" if with_ocr else src
        info = {"classification": None, "ocr": False, "ocr_seconds": 0, "read": read}
        if with_ocr:
            try:
                info = {**ocr(src, dst), "read": "ocr"}
            except Exception as error:
                raise HTTPException(422, f"OCR failed: {error}") from error
        with lock:
            try:
                predictor = models.get(run)
            except MissingWeights as error:
                raise HTTPException(409, str(error)) from error
            result = predictor(dst)
        return {**result, "ocr": info}

    @app.post("/predict", response_model=Prediction)
    def predict_pdf(file: UploadFile, run: str | None = Form(None),
                    with_ocr: bool = Form(False, alias="ocr")) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "upload.pdf"
            with src.open("wb") as out:
                shutil.copyfileobj(file.file, out)
            if not src.read_bytes()[:1024].lstrip().startswith(b"%PDF"):
                raise HTTPException(415, "not a PDF")
            return run_model(src, Path(tmp), run, with_ocr, "upload")

    def sample_pdf(source: str, export: str, doc_id: str) -> tuple[Path, str]:
        found = samples.pdf(source, export, doc_id) if samples else None
        if found is None:
            raise HTTPException(404, "no local PDF for this document")
        return found

    @app.get("/samples")
    def sample_options() -> dict:
        return samples.options() if samples else {"sources": {}, "splits": []}

    @app.get("/samples/{source}/{export}/{split}")
    def sample_documents(source: str, export: str, split: str) -> dict:
        found = samples.documents(source, export, split) if samples else None
        if found is None:
            raise HTTPException(404, "unknown source, export or split")
        return {"documents": found}

    @app.get("/samples/{source}/{export}/pdf/{doc_id}", include_in_schema=False)
    def sample_file(source: str, export: str, doc_id: str) -> FileResponse:
        return FileResponse(sample_pdf(source, export, doc_id)[0], media_type="application/pdf")

    @app.post("/samples/{source}/{export}/predict/{doc_id}", response_model=Prediction)
    def predict_sample(source: str, export: str, doc_id: str, run: str | None = Form(None),
                       with_ocr: bool = Form(False, alias="ocr")) -> dict:
        src, layer = sample_pdf(source, export, doc_id)
        with tempfile.TemporaryDirectory() as tmp:
            return run_model(src, Path(tmp), run, with_ocr, layer)

    return app


def make_models(run: str, tokenizer: str, device: str | None, threads: int) -> Models:
    import predict

    roots = predict.weight_roots()
    return Models(roots, pick_default(run, runs(roots)),
                  lambda name: predict.load(name, tokenizer, device, threads))


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    import predict

    p = argparse.ArgumentParser(description="HTTP service: POST a PDF to /predict, get the fields as JSON")
    predict.add_model_options(p)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args(argv)
    models = make_models(args.run, args.tokenizer, args.device, args.threads)
    problem = None if len(models.weights) > 1 else "$IFAGE_DATA_DIR is not set or not accessible"
    uvicorn.run(create_app(models, data_problem=problem), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
