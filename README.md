# bcul-ifage

The IFAGE AI course project. A fine-tuned layout-aware model (LiLT + XLM-RoBERTa) reads the words and boxes of a
PDF's first and last pages and extracts its **title**, **authors** and **publication year**, each with a confidence.

**Slides (French):** https://ragusa87.github.io/ifage-bcul-lilt-playground (published from `slides/` on every push to
`main`, see [slides/README.md](slides/README.md)).

**Model:** the `baseline` run is published at https://huggingface.co/ragusa87/ifage-classify-documents (MIT, with its
training document list and scores; `just training hub-export`). A git-ignored copy in `inference/weights/baseline` lets
`just serve` and `just predict` run it without the data drive.

## Quick start

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/).
2. Clone the repository and run, from its root:

   ```sh
   uvx --from rust-just just serve
   ```

   or `just serve` if [just](https://github.com/casey/just) is installed.
3. Open http://127.0.0.1:8000 for the slides, dataset, results and the model test page.

No `.env` is needed to start the site. Results then come from the snapshot committed in `training/results/`. To
try the model, `just model-pull` (or `uvx --from rust-just just model-pull`) downloads the published `baseline` from
Hugging Face into `inference/weights/baseline` (1.1 GB); the model page explains this when it finds no weights.

## Reviewer map

| Where | What |
| ----- | ---- |
| `training/` | Graded code: fine-tuning, evaluation, benchmark, one-command run (`run.py`). See [training/README.md](training/README.md) |
| `inference/` | Graded code: PDF → fields JSON (`just predict`) and an HTTP service. See [inference/README.md](inference/README.md) |
| `portal/` | `just serve`: one site on http://127.0.0.1:8000 with the dataset, label locations, slides, results and a page to try the model on a PDF. See [portal/README.md](portal/README.md) |
| `dataset/` | Produces the training data: harvests public metadata (SONAR, DOAB), downloads and OCRs the PDFs, locates the labels, splits by group and writes one model-input Parquet file per document (words, boxes, BIO tags, no labels) plus the split in the source DB. See [dataset/README.md](dataset/README.md) |
| `infra/` | GPU VM: create, bootstrap, delete ([infra/README.md](infra/README.md)) |
| [JOURNAL.md](JOURNAL.md) | One entry per session: decisions, difficulties, metrics |

## Setup

Tools on the host:

| Tool | Used for |
| ---- | -------- |
| [just](https://github.com/casey/just) | Every command (`just` lists the recipes, `just training` those of one subproject) |
| [uv](https://docs.astral.sh/uv/) (with `uvx`) | Python 3.12 and the dependencies: one uv workspace: each subproject has its own `pyproject.toml`, all share the root `uv.lock` and `.venv` (`just sync` installs them all), and recipes run through `uv run`. `dataset/ocr` stays outside with its own lock, built into the OCR image. `uvx` runs one-off tools such as Playwright |
| Docker | OCR: an [OCRmyPDF](https://ocrmypdf.readthedocs.io) image with French, German, Italian and English, used by `just fetch`, `just ocr …` and by `just predict` on a scan |
| [rclone](https://rclone.org) | Pull and push the source DBs, model-input files and weights from the S3 bucket |
| `sqlite3` CLI | `just db-push` (consistent DB snapshot) |
| `openstack` CLI | Only for the GPU VM, see [infra/README.md](infra/README.md) |

Steps:

```sh
cp .env.example .env                  # then fill it in, see below
just sync                             # shared .venv for every subproject but OCR
just ocr build                        # build the OCR image bcul-ocr:17.15.1 (from jbarlow83/ocrmypdf-ubuntu)
just training data-pull sonar s3      # source DB + model-input files of export s3
just training weights-pull baseline   # weights of a run, under $IFAGE_DATA_DIR/weights
just serve                            # http://127.0.0.1:8000: dataset, slides, results, try the model
just training test                    # tests of one subproject (also inference, portal, ocr, export, ...)
```

`.env` (never committed; `.env.example` lists every key):

- `IFAGE_DATA_DIR`: an existing, writable folder for the PDFs, OCR output, model-input files and weights, e.g. an
  external drive. When it is missing or unplugged, the portal says so and "Try the model" lists no model.
- `RCLONE_CONFIG_IFAGE_PUBLIC_ACCESS_KEY_ID` and `…_SECRET_ACCESS_KEY`: keys of the `ifage-public` bucket (Exoscale
  SOS, `ch-gva-2`). The other `RCLONE_CONFIG_IFAGE_PUBLIC_*` values are already set: rclone reads the remote from the
  environment, no `rclone.conf` needed.
- `IFAGE_FIRST_PAGES` / `IFAGE_LAST_PAGES`: pages sent to the model (5 first, 3 last).

The root `Justfile` loads `.env` for every recipe, module recipes included.

## Reproduce a run

Needs the bucket keys in `.env`:

```sh
just training data-pull sonar s2      # source DB with the split + the export's model-input files
just training run stage1 --source sonar --export s2   # check, pull, train, eval on val and test, push weights
just predict doc.pdf --run stage1     # fields of one PDF as JSON
```

## Data

| Source | Documents | Role |
| ------ | --------- | ---- |
| [SONAR](https://sonar.ch) | 13,516 non-articles (theses, books, reports) + 1,500 sampled articles | Main source: train, val and test |
| [DOAB](https://www.doabooks.org) | sample of 8,086 open books, CC BY / BY-SA only | Outside test set |

All data is public. [dataset/SOURCES.md](dataset/SOURCES.md) lists every source considered and why it was kept or
dropped.

## Tags

A GPU run's commit gets a tag `<date>-<source>-<export>`.

| Tag | Commit | Run |
| --- | ------ | --- |
| `2026-12-15-sonar-s2` | `172c73a` | `just training run stage1 --source sonar --export s2`: SONAR export `s2` (group split, train 11,655 / val 1,414 / test 1,414 documents), 5 epochs on the Infomaniak L4. Weights `stage1-e1`, `stage1-e3` and the final `stage1` |
| `2026-12-16-sonar-s3` | `07e9c62` | `just training run baseline`: SONAR export `s3` (first occurrence of each label only; train 11,655 / val 1,413 / test 1,415 documents), 3 epochs, 1 empty window in 5 kept (40,153 train windows), ~2 h on the L4, DOAB `d2` scored as outside set. Weights `baseline` |

Later runs (the `fast` variants, `doab-ft`, `doab-scratch` and the follow-ups) were not tagged: each run's
`run.json` records the commit it ran on (`git_commit`).

## Layout

Each subproject is self-contained (its own dependencies, tests and README). Data flows one way:
`dataset` → `training` → `inference`, and `portal` only puts them on one server. Commands go through [just](https://github.com/casey/just) (`just` lists them).
Agents and contributors: read [AGENTS.md](AGENTS.md) first.

## Licence

[MIT](LICENSE). Files copied from other projects keep their own licence: reveal.js 5.1.0 (MIT, Hakim El Hattab) and
mermaid 10.9.1 (MIT) in `slides/assets/vendor/`, and the Source Sans Pro fonts of the reveal.js theme (SIL Open Font
License 1.1). The published model weights carry their own `LICENSE` (MIT, with the LiLT and XLM-RoBERTa notices),
written by `just training hub-export`. The SONAR and DOAB documents are not part of the repository and keep their own
terms.
