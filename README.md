# bcul-ifage

The IFAGE AI course project. A fine-tuned layout-aware model (LiLT + XLM-RoBERTa) reads the words and boxes of a
PDF's first and last pages and extracts its **title**, **authors** and **publication date**, each with a confidence.

## Reviewer map

| Where | What |
| ----- | ---- |
| `training/` | Graded code: fine-tuning, evaluation, benchmark, one-command run (`run.py`). See [training/README.md](training/README.md) |
| `inference/` | Graded code: PDF → fields JSON (`just predict`) and an HTTP service. See [inference/README.md](inference/README.md) |
| `portal/` | `just serve`: one site on http://127.0.0.1:8000 with the dataset, label locations, slides, results and a page to try the model on a PDF. See [portal/README.md](portal/README.md) |
| `dataset/` | Produces the training data: harvests public metadata (SONAR, DOAB), downloads and OCRs the PDFs, locates the labels, splits by group and writes one model-input Parquet file per document (words, boxes, BIO tags, no labels) plus the split in the source DB. See [dataset/README.md](dataset/README.md) |
| `infra/` | GPU VM: create, bootstrap, delete ([infra/README.md](infra/README.md)) |
| [JOURNAL.md](JOURNAL.md) | One entry per session: decisions, difficulties, metrics |

Reproduce a run (needs the public bucket keys in `.env`, see `.env.example`):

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

## Layout

Each subproject is self-contained (its own dependencies, tests and README). Data flows one way:
`dataset` → `training` → `inference`, and `portal` only puts them on one server. Commands go through [just](https://github.com/casey/just) (`just` lists them).
Agents and contributors: read [AGENTS.md](AGENTS.md) first.
