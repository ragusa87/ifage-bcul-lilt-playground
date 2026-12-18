# AGENTS.md

The IFAGE AI course project. We fine-tune a small layout-aware model (LiLT) that extracts **title**, **publication
date** and **author** (optional) from the first pages of book-like PDFs, each field with a confidence score.

The project started as a production tool for BCU Lausanne's digital legal deposit. Those documents never became
available, so the scope changed: the goal is now to pass the course jury (22 December 2026, see `EVALUATION.md`), which
grades the approach, the course concepts (transfer learning, epochs, overfitting, baseline, experiment tracking) and the
numbers. The model is trained on a dataset we prepared ourselves, so the project must not become a wrapper around a
general LLM.

## Guards

- Public data only: SONAR and DOAB (CC BY / BY-SA PDFs).
- Never delete downloaded PDFs or OCR output (data drive and S3).
- Never delete existing weights (`stage1-e1`, `stage1-e3`, `stage1`). New runs use new names.
- Keep export `s2` and its model-input files so `stage1` stays re-evaluable. New exports and a new `input_version`
  go beside it.
- Storage stays as is: SQLite source DBs and one Parquet file per document.
- Never commit secrets. They live in `.env`; agents never read or print it.

## Layout

Data flows one way: `dataset` → `training` → `inference`. No subproject imports from a later one, and
artifacts move between them as files (JSONL/HF exports, weights) rather than through imports. Exception: `inference` imports the windowing of `dataset/export` and the prediction of `training` so it never duplicates them. `portal` sits after all three and only assembles them on one server; pages share `ifage_common.ui` (header, theme).

| Folder       | Responsibility                                                                 |
| ------------ | ------------------------------------------------------------------------------ |
| `dataset/`   | Harvest metadata, download PDFs, OCR, locate labels, split, export model-input files |
| `training/`  | Fine-tune LiLT, evaluate                                                       |
| `inference/` | PDF → fields + confidence JSON, HTTP service                                   |
| `portal/`    | `just serve`: one site for the dashboard, slides, results and model testing; imports the others, imported by none |

## Data

- Main source: [SONAR](https://sonar.ch), theses, books and reports with their metadata as labels.
- [DOAB](https://www.doabooks.org) open books (CC BY / BY-SA, French, English, German, Italian) serve as an outside
  test set: a model trained on SONAR is also scored on DOAB.
- Periodicals are out of scope.
- Every source considered, with its status and the reason, is tracked in [dataset/SOURCES.md](dataset/SOURCES.md).
  Update that file whenever a source is investigated, adopted or dropped.

### MARC → labels

| Field     | Source                                                                         |
| --------- | ------------------------------------------------------------------------------ |
| Title     | 245 $a + $b                                                                    |
| Author    | 245 $c (natural order; 100 $a is inverted)                                     |
| Date      | 260 $c, fallback 008 pos 7-10; "[date de publication non identifiée]" → `no date` |
| Extra     | publisher 260 $b, place 260 $a, language 041, PDF 856 $u (size $s)            |
| Drop      | staff emails (856 $f, 951)                                                     |

## Model and pipeline

- Primary model: LiLT + XLM-RoBERTa base doing token classification with BIO tags (MIT licence, 8-16 GB VRAM).
- Fallback model: XLM-R base on text only. Baseline: regex.
- Pipeline: PDF → OCRmyPDF (`fra+deu+ita`, scans only) → PyMuPDF words + boxes normalised to 0-1000
  → tokenizer (sub-tokens inherit the word box) → tags → JSON assembled in code, with each field's confidence
  taken from the softmax. Calibration, a review app and deployment are future work.
- Dates are normalised by rules, not by the model.
- Input is the first and last pages (`IFAGE_FIRST_PAGES`, `IFAGE_LAST_PAGES`), cut into 512-token windows.

## Storage and reproducibility

- SQLite, keyed by the source record id (with the PDF sha256 kept per file to drop duplicates), is the source of truth.
  It is edited locally and replicated to S3.
- Each source has its own DB, listed in `dataset/sources.toml`. Keep their schemas aligned: a pipeline step (OCR,
  locate, ...) owns its tables and creates or migrates them identically in every source DB, and source-specific
  columns are mapped through a view with shared column names (`ocr_documents`, `label_documents`) rather than
  special-cased in the step. When a source cannot provide something, say so in its README instead of diverging silently.
- An S3 bucket (`ifage_public:`) holds the PDFs (`<source>/pdf/<id>.pdf`, sha256 kept in `pdf_files`), the source
  DBs, the model-input files and the weights.
- Train/val/test live in the source DB (`exports`, `export_documents`), split by group (same work, layout cluster,
  institution, series, PDF producer) so near-identical documents never sit on both sides. Model-input files hold one
  document each and never contain the document labels; training reads labels from the DB only to score predictions.
- Seeds are fixed, versions pinned and datasets versioned. A GPU run's commit gets a tag `<date>-<source>-<export>`.

## Conventions

- Every command goes through the root `Justfile`. Add a recipe rather than documenting an ad-hoc command.
- The root `Justfile` has `set dotenv-load`, so every recipe, module recipes included, gets the variables from `.env`
  (rclone remotes, keys). Agents never read or print `.env`; `.env.example` lists the keys.
- rclone uploads to S3 pass `--s3-no-check-bucket`: the keys are scoped to their bucket and may not create or
  list buckets, so without it rclone fails on `CreateBucket`.
- Long-running steps (harvest, download, OCR, ...) show a `rich` progress bar (done/total, elapsed). The step takes
  a `progress` argument that defaults to a no-op `NullProgress`, so tests run without a terminal.
- Python tooling is `uv` (`uvx` for one-off tools outside a container). The subprojects form one uv workspace with a
  shared root `uv.lock` and `.venv`; `dataset/ocr` is excluded and keeps its own lock for its Docker image. Add a
  dependency to the subproject that uses it, never to the root `pyproject.toml`.
- Write small, independently testable units with no hidden global state, and write their tests alongside them
  in each subproject's `tests/`. Tests use synthetic fixtures, never real documents.
- Keep comments to the strict minimum.
- Commit each logical step separately, with the ticket number and a short message and no body. Do not push.

## Plans

Active multi-step work lives in `plan/`, one file per epic, until it is done.

- Read `plan/README.md` (context, guards, ownership) and your epic file before starting.
- Edit and commit only the paths your epic owns.
- Tick a task (`- [x]`) in the same commit as the work, and keep the status table in `plan/README.md` current.
- When an epic is done, write its outcome to `JOURNAL.md` and delete its file. Delete `plan/` when the last epic is done.
- Plans follow the hard rules: no document text.

## Slides

The jury deck is `slides/index.html`. Read `slides/README.md` before editing it: that file holds only the rules for
editing and creating slides (ids, French, one level, layout, checks), never the slide content. Keep it that way.

## Session journal

The jury slides are built from `JOURNAL.md`. At the end of every session, add an entry at the bottom of
`JOURNAL.md`, even when the session was short:

```markdown
## YYYY-MM-DD: short title

- **Problem**: what we tried to solve or understand
- **Dataset**: sources, sizes, labels, splits, augmentation (say "none" when none)
- **Difficulties**: what broke or surprised us, and how it was handled
- **Metrics**: numbers with their units and the split they were measured on
- **Code**: main files, recipes or commits added
```

- Leave out any bullet the session did not touch.
- Write concrete facts: counts, scores, file names, decisions. Do not narrate.
- The journal follows the guards too: no document text.

## Recipes

| Area      | Recipes                                                                 |
| --------- | ----------------------------------------------------------------------- |
| Sync      | `sync` (uv workspace), `db-pull` `db-push` `pdfs-push` `mount-public` (root, driven by `dataset/sources.toml`) |
| Dataset   | `fetch` `stats` (root); per source `harvest` `download` `stats`; `ocr run`, `export locate` `split` `build` `push` |
| Training  | `data-pull` `train` `eval` `bench` `run` `weights-push` `weights-pull` `hub-export` `tensorboard` |
| Inference | `predict` (root)                                                        |
| Site      | `serve` (root, `portal/`), `dashboard cache` (label stats stored in the source DB) |
| Infra     | `gpu-up` `gpu-down` (root), `infra/gpu-setup.sh` bootstrap, TensorBoard; see `infra/README.md` |
