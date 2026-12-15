# inference

Runs a trained run on one PDF and prints the fields as JSON on stdout.

```
just predict doc.pdf [--run stage1-e1 --threads 8 --device cpu]
```

1. `just ocr file` (Docker, `--network none`): OCRmyPDF `fra+deu+ita+eng` in `skip` mode when some pages have no text,
   else the PDF is copied as is. Its summary (`classification`, `ocr_seconds`) goes to stderr.
2. `predict.py`: words and boxes of the first 5 and last 3 pages (`ifage_common.pages`), 512-token windows with a
   128 stride (`dataset/export/windows.py`, same settings as the exports), then the model and field assembly
   (`training/evaluate.py` `predict_pages`).
3. Output: `title`, `authors`, `date` (text, confidence, page), `year`, `pages`, `pages_read`, `windows`, `seconds`
   (extraction and model), `load_seconds`.

Weights come from `$IFAGE_DATA_DIR/weights/<run>` (`just training weights-pull <run>`); the tokenizer is
`nielsr/lilt-xlm-roberta-base` from the Hugging Face cache. Private runs run only where `IFAGE_SWISS_HOST=1`.
The code imports `training/` and `dataset/export/` rather than copying them, so predictions use exactly the
training-time windowing. The output holds document text: never run it on private PDFs inside an agent session.

## HTTP service

`just serve [--port 8000 --host 0.0.0.0 --run stage1-e1 --threads 8]` loads the model once and serves:

| Route | Does |
| --- | --- |
| `POST /predict` | multipart field `file` (a PDF): `just ocr file`, then the model; the JSON above plus `ocr` (`classification`, `ocr`, `ocr_seconds`). 415 when not a PDF, 422 when OCR fails |
| `GET /` | upload page (French): drop a PDF, see each field with its confidence bar, "à vérifier" below 0.5, timings and the raw JSON, next to the PDF itself (shown by the browser from the picked file, never sent back by the server); "page N" jumps the viewer to that page |
| `GET /health` | `{"status": "ok", "run": ...}` |
| `GET /docs`, `/openapi.json` | Swagger UI and the OpenAPI schema |

```
curl -F file=@doc.pdf localhost:8000/predict
```

Requests run the model one at a time. It binds to 127.0.0.1 by default and has no authentication.
