# inference

Runs a trained run on one PDF and prints the fields as JSON on stdout.

```
just predict doc.pdf [--run stage1-e1 --threads 4 --device cpu]
```

1. `just ocr file` (Docker, `--network none`): OCRmyPDF `fra+deu+ita+eng` in `skip` mode when some pages have no text,
   else the PDF is copied as is. Its summary (`classification`, `ocr_seconds`) goes to stderr.
2. `predict.py`: words and boxes of the first 5 and last 3 pages (`ifage_common.pages`), 512-token windows with a
   128 stride (`dataset/export/windows.py`, same settings as the exports), then the model and field assembly
   (`training/core.py`: `load_model`, `predict_pages`, the same code that scores the runs).
3. Output: `title`, `authors`, `date` (text, display, confidence, page), `year`, `pages`, `pages_read`, `windows`,
   `seconds` (extraction and model), `load_seconds`. `text` is the span as on the page; `display` (`recase.py`) takes
   the case of a mixed-case copy of the same words elsewhere in the pages read when `text` is mostly capitals, and is
   `text` unchanged when there is no such copy. Scoring ignores case, so it uses `text`.

Weights come from `$IFAGE_DATA_DIR/weights/<run>` (`just training weights-pull <run>`), then from
`inference/weights/<run>` (git-ignored), so a model runs without the drive. That folder holds the Hugging Face export of
`baseline` (`$IFAGE_DATA_DIR/hub/baseline` copied to `inference/weights/baseline/model`, plus `run.json` and
`README.md`); `just model-pull` downloads the same files from Hugging Face. With no weights at all, the page opens a
help dialog with both ways to get them. When the default run has no weights, the first available run is used. The tokenizer is the run's own
copy when `model/tokenizer.json` exists, else `nielsr/lilt-xlm-roberta-base` from the Hugging Face cache. `core.load_model` reads older runs (`stage1`, `stage1-e1`,
`stage1-e3`, saved as `LiltForTokenClassification`) and newer runs with a configurable head (named in `run.json`).
PyTorch uses 4 CPU threads by default, the fastest setting on the laptop's 4 performance cores (journal, 2026-12-15).
The code imports `training/` and `dataset/export/` rather than copying them, so predictions use exactly the
training-time windowing. The output holds document text.

## HTTP service

`just serve` mounts this service at `/model/` of the portal (see `portal/README.md`). Alone, for the API only:
`cd inference && uv run python service.py [--port 8000 --host 0.0.0.0 --run stage1-e1 --threads 4]`. No model is
loaded at start: the first request for a run loads it, and only the last loaded run stays in memory.

| Route | Does |
| --- | --- |
| `POST /predict` | multipart field `file` (a PDF), optional fields `run` (default `--run`) and `ocr` (default false): the model on the PDF as uploaded, or with `ocr=true` on the output of `just ocr file` (OCR only when pages lack text, a Docker start each time); the JSON above plus `ocr` (`classification` or null, `ocr`, `ocr_seconds`, `read`: `upload`, `ocr`, `enriched` or `raw`). 415 when not a PDF, 422 when OCR fails, 409 when the run has no weights (with the `just training weights-pull` hint) |
| `GET /` | upload page: pick a run, tick "Run OCR first" (off by default), drop a PDF or click a document of an export split (with what train, val and test are for), see a spinner with the elapsed time, then each field with its confidence bar, "check" below 0.5, timings and the raw JSON, next to the PDF itself (an upload is shown by the browser from the picked file, never sent back by the server); "page N" jumps the viewer to that page. A split document also shows its expected labels with match / differs |
| `GET /samples` | sources with exports, and the splits, from the `samples` provider passed to `create_app` (the portal gives one; alone the list is empty and the page hides it) |
| `GET /samples/<source>/<export>/<split>` | documents of that split: id, expected `title` / `authors` / `year` (hand-checked when `reviewed`), `available` when the PDF is on disk |
| `GET /samples/<source>/<export>/pdf/<id>`, `POST /samples/<source>/<export>/predict/<id>` | that document's local PDF (the OCR'd `enriched` copy when the export used it, else `raw`), and the same prediction as `POST /predict` on it (fields `run`, `ocr`), without OCR by default since that copy is what the model was trained on; 404 when no local PDF |
| `GET /runs` | runs with weights under `$IFAGE_DATA_DIR/weights` or `inference/weights`, the default and the loaded one |
| `GET /runs/info` | one entry per run with weights, plus the card from the `run_info` provider (the portal reads `run.json`, the eval files and `trainer_state.json`): data, start, settings changed from `configs/baseline.toml`, accuracy per field on its test (or val) set and the first outside set, loss per epoch. The page shows them as a column of cards on wide screens (a sideways strip on narrow ones); clicking a card picks the run |
| `GET /health` | `{"status": "ok", "run": <default run>}` |
| `GET /docs`, `/openapi.json` | Swagger UI and the OpenAPI schema |

```
curl -F file=@doc.pdf localhost:8000/predict
```

Requests run the model one at a time. It binds to 127.0.0.1 by default and has no authentication.
