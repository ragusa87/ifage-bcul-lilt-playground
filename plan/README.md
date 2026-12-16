# Plan: pass the jury with the re-scoped project

Temporary folder, deleted once every epic is done.

## Context

Patrinum (BCUL's documents) is gone for good, so the project no longer delivers BCUL's production tool. It must meet the
course criteria in `EVALUATION.md` with the same project under a changed scope: goal and problem, dataset, challenges,
metrics, code repo. The jury (22 December 2026, 10 min + 5 min questions) grades the approach, the course concepts
(transfer learning, epochs, overfitting, baseline, experiment tracking) and the numbers.

Work: make the repo readable for a reviewer, make training choices easy to change and explain, run a few experiments
fast enough to compare, and tell the story with numbers. Out of scope, listed as future work on a slide: calibration,
OpenVINO deployment, publishable Parquet dataset, multi-source training.

## Guards

- Never delete downloaded PDFs or OCR output (data drive and S3).
- Never delete existing weights (`stage1-e1`, `stage1-e3`, the final `stage1` run on the GPU instance and on S3). New
  runs use new names.
- Keep export `s2` and its model-input files: `stage1` trained on it and must stay re-evaluable. New exports and a new
  `input_version` go beside it.
- Removing Patrinum deletes tracked code only. Its gitignored local DBs stay on disk.
- Storage stays as today: SQLite source DBs and one Parquet file per document. No data migration.
- Never read or print `.env`.

## Order and ownership

Agents share the main checkout. Each one edits and commits only the paths its epic owns (`git add <paths> && git commit`),
in small commits with a short message and no body, and never pushes. If `.git/index.lock` is busy, wait and retry.

| Epic | File | Owns | Starts | Status |
| ---- | ---- | ---- | ------ | ------ |
| A | removed (see journal) | `dataset/patrinum`, `dataset/sources.toml`, `dataset/ocr`, `dataset/dashboard`, `dataset/common`, `dataset/*/README.md`, `dataset/SOURCES.md`, `infra/`, `.env.example`, root `Justfile`, `AGENTS.md`, `README.md`, privacy code in `training/` and `inference/` | first, alone | done |
| B | removed (see journal) | `dataset/export` | after A | done |
| C | removed (see journal) | `training/`, `inference/` | after A | done |
| E | [E-slides-docs.md](E-slides-docs.md) | `slides/`, `docs/` | after A | done (experiment numbers wait on D) |
| D | [D-experiments.md](D-experiments.md) | runs on the GPU, `training/EXPERIMENTS.md`, `JOURNAL.md` | after B and C | in progress |
| F | [F-review.md](F-review.md) | `dataset/dashboard` review page, `review_labels`, reviewed scoring in `training/`, `db-pull` guard | after D starts | in progress |

Status values: todo, in progress, done.
