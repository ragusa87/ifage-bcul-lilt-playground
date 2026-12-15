import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

import predict

PAGE = Path(__file__).resolve().parent / "static" / "index.html"
Predictor = Callable[[Path], dict]
Ocr = Callable[[Path, Path], dict]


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
    done = subprocess.run([shutil.which("just") or "just", "ocr", "file", str(src), str(dst)], cwd=predict.ROOT,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip()[-500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def create_app(predictor: Predictor, ocr: Ocr = just_ocr, run: str = "") -> FastAPI:
    app = FastAPI(title="BCUL metadata extraction", version="0.1.0",
                  description="Title, authors and publication date of a PDF, each with a confidence score")
    lock = threading.Lock()

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(PAGE, media_type="text/html")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "run": run}

    @app.post("/predict", response_model=Prediction)
    def predict_pdf(file: UploadFile) -> dict:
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
                result = predictor(dst)
        return {**result, "ocr": info}

    return app


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    p = argparse.ArgumentParser(description="HTTP service: POST a PDF to /predict, get the fields as JSON")
    predict.add_model_options(p)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args(argv)
    try:
        loaded = predict.load(args.run, args.tokenizer, args.device, args.threads)
    except predict.SetupError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    uvicorn.run(create_app(loaded, run=args.run), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
