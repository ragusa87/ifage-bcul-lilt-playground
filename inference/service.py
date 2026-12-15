import argparse
import json
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from ifage_common import ui
from pydantic import BaseModel

from models import MissingWeights, Models

TEMPLATES = Jinja2Templates(Path(__file__).resolve().parent / "templates")
ROOT = Path(__file__).resolve().parent.parent
Ocr = Callable[[Path, Path], dict]
STANDALONE = (ui.Link("model", "Try the model", "./"), ui.Link("docs", "API docs", "docs"))


class Field(BaseModel):
    text: str
    confidence: float
    page: int


class OcrInfo(BaseModel):
    classification: str
    ocr: bool
    ocr_seconds: float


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


def create_app(models: Models, ocr: Ocr = just_ocr, nav: Sequence[ui.Link] = STANDALONE, home: str = "./") -> FastAPI:
    app = FastAPI(title="IFAGE metadata extraction", version="0.2.0",
                  description="Title, authors and publication date of a PDF, each with a confidence score")
    lock = threading.Lock()
    header = ui.header(nav, "model", home)
    css = ui.theme_css()

    @app.get("/", include_in_schema=False, response_class=HTMLResponse)
    def page(request: Request):
        return TEMPLATES.TemplateResponse(request, "index.html", {"header": header})

    @app.get("/theme.css", include_in_schema=False)
    def theme() -> Response:
        return Response(css, media_type="text/css")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "run": models.default}

    @app.get("/runs")
    def runs() -> dict:
        return {"runs": models.available(), "default": models.default, "loaded": models.loaded}

    @app.post("/predict", response_model=Prediction)
    def predict_pdf(file: UploadFile, run: str | None = Form(None)) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "upload.pdf", Path(tmp) / "input.pdf"
            with src.open("wb") as out:
                shutil.copyfileobj(file.file, out)
            if not src.read_bytes()[:1024].lstrip().startswith(b"%PDF"):
                raise HTTPException(415, "not a PDF")
            try:
                info = ocr(src, dst)
            except Exception as error:
                raise HTTPException(422, f"OCR failed: {error}") from error
            with lock:
                try:
                    predictor = models.get(run)
                except MissingWeights as error:
                    raise HTTPException(409, str(error)) from error
                result = predictor(dst)
        return {**result, "ocr": info}

    return app


def weights_dir() -> Path | None:
    from predict import core

    try:
        return core.data_dir() / "weights"
    except core.ConfigError:
        return None


def make_models(run: str, tokenizer: str, device: str | None, threads: int) -> Models:
    import predict

    return Models(weights_dir(), run, lambda name: predict.load(name, tokenizer, device, threads))


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    import predict

    p = argparse.ArgumentParser(description="HTTP service: POST a PDF to /predict, get the fields as JSON")
    predict.add_model_options(p)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args(argv)
    uvicorn.run(create_app(make_models(args.run, args.tokenizer, args.device, args.threads)), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
