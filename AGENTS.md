# AGENTS.md

BCUL metadata extraction, the IFAGE AI course project. We fine-tune a small model that extracts
**title**, **publication date** and **author** (optional) from the digital legal deposit (DLN) monographs
of BCU Lausanne. Each field gets a calibrated confidence score, and a low score sends the document to manual review.
The course grades fine-tuning on a dataset we prepared ourselves, so the project must not become a wrapper around a general LLM.

## Hard rules

- **Private documents never reach an LLM**, coding agents included. Do not open, print, cat, grep or paste
  the contents of private PDFs, text extracted from them (OCR output, words and boxes, located labels) or dataset
  exports. Work on schemas, counts, metrics and public samples only. When you need to see real data, ask the user
  to run the command and share an anonymised summary.
- Patrinum's catalogue metadata (MARC records: titles, authors, dates, publishers) is public, as on patrinum.ch, so its
  `documents`, `raw_records` and `rejects` rows may be read and browsed. Its PDFs are not: they are downloaded and opened
  only locally, never served by the dashboard, never pushed outside the encrypted private remote.
- Training on private data runs only on a Swiss GPU (no Colab). Weights trained on private data stay in Switzerland.
  Pre-training on public data may run abroad, and its weights may move to Switzerland, never back out.
- Monitoring logs metrics only and never document text.
- Never commit secrets. They live in `.env`.

## Layout

Data flows one way: `dataset` → `training` → `inference`. No subproject imports from a later one, and
artifacts move between them as files (JSONL/HF exports, weights) rather than through imports. Exception: `inference` imports the windowing of `dataset/export` and the prediction of `training` so it never duplicates them.

| Folder       | Responsibility                                                                 |
| ------------ | ------------------------------------------------------------------------------ |
| `dataset/`   | Harvest MARC, download PDFs, OCR, extract words + boxes, build labels, split, export |
| `training/`  | Fine-tune LiLT, evaluate, calibrate (temperature scaling)                      |
| `inference/` | PDF → fields + confidence JSON, comparison against the baselines               |

## Data

- Main source: ~7,300 labelled monographs in the Patrinum (TIND) collection
  [DNLBooks](https://patrinum.ch/search?c=DNLBooks&cc=DNLBooks&ln=fr). The PDFs are not public. Access is
  waiting on an NDA and an API key from BCUL.
- Periodicals are out of scope.
- About 80% of the documents are born-digital and 20% are scans that need OCR. MARC 336 "Natifs numériques" marks born-digital ones.
- Public pre-training data: every source considered, with its status and the reason, is tracked in
  [dataset/SOURCES.md](dataset/SOURCES.md). Update that file whenever a source is investigated, adopted or dropped.
- Target size: a few thousand auto-labelled documents plus ~200 hand-checked test documents.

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
- Fallback model: XLM-R base on text only. Baselines: regex and the existing LLM POC.
- Pipeline: PDF → OCRmyPDF (`fra+deu+ita`, scans only) → PyMuPDF words + boxes normalised to 0-1000
  → tokenizer (sub-tokens inherit the word box) → tags → JSON assembled in code, with each field's confidence
  taken from the softmax → temperature scaling on the validation set → review thresholds.
- Dates are normalised by rules, not by the model.
- Input is the first pages plus the imprint page, cut into 512-token windows.

## Storage and reproducibility

- SQLite, keyed by the source record id (with the PDF sha256 kept per file to drop duplicates), is the source of truth.
  It is edited locally and replicated to S3.
- Each source (SONAR, Patrinum, ...) has its own DB, listed in `dataset/sources.toml`. Keep their schemas aligned:
  a pipeline step (OCR, locate, ...) owns its tables and creates or migrates them identically in every source DB,
  and source-specific columns are mapped through a view with shared column names (`ocr_documents`,
  `label_documents`) rather than special-cased in the step. When a source cannot provide something, say so in
  its README instead of diverging silently.
- Mark every source under NDA `private = true` in `dataset/sources.toml` (a missing key counts as private): its OCR
  runs offline and the dashboard never serves its PDFs (it may still browse the source's metadata).
- An encrypted Swiss S3 bucket holds the PDFs (stored as `<source>/pdf/<id>.pdf`, with the sha256 kept in `pdf_files`),
  frozen dataset exports and the weights.
- Train/val/test live in the source DB (`exports`, `export_documents`), split by group (same work, layout cluster,
  institution, series, PDF producer) so near-identical documents never sit on both sides. The ~200 hand-checked
  documents are pinned to test (`test_pins`). Model-input files hold one document each and never contain the
  document labels; training reads labels from the DB only to score predictions.
- Training on a private source, or from weights trained on one, runs only where `IFAGE_SWISS_HOST=1`; such weights
  go only to the encrypted private remote.
- Seeds are fixed, versions pinned and datasets versioned.

## Conventions

- Every command goes through the root `Justfile`. Add a recipe rather than documenting an ad-hoc command.
- The root `Justfile` has `set dotenv-load`, so every recipe, module recipes included, gets the variables from `.env`
  (rclone remotes, keys). Agents never read or print `.env`; `.env.example` lists the keys.
- rclone uploads to S3 pass `--s3-no-check-bucket`: the keys are scoped to their bucket and may not create or
  list buckets, so without it rclone fails on `CreateBucket`.
- Long-running steps (harvest, download, OCR, ...) show a `rich` progress bar (done/total, elapsed). The step takes
  a `progress` argument that defaults to a no-op `NullProgress`, so tests run without a terminal.
- Python tooling is `uv` (`uvx` for one-off tools outside a container).
- Write small, independently testable units with no hidden global state, and write their tests alongside them
  in each subproject's `tests/`. Tests use synthetic fixtures, never private data.
- Keep comments to the strict minimum.
- Commit each logical step separately, with the ticket number and a short message and no body. Do not push.

## Plans

Active multi-step work lives in `plan/`, one file per epic, until it is done.

- Read `plan/README.md` (context, guards, ownership) and your epic file before starting.
- Edit and commit only the paths your epic owns.
- Tick a task (`- [x]`) in the same commit as the work, and keep the status table in `plan/README.md` current.
- When an epic is done, write its outcome to `JOURNAL.md` and delete its file. Delete `plan/` when the last epic is done.
- Plans follow the hard rules: no document text.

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
- The journal follows the hard rules too: never include document text, titles or names from private data.

## Planned recipes

| Area      | Recipes                                                                 |
| --------- | ----------------------------------------------------------------------- |
| Sync      | `db-pull` `db-push` `pdfs-push` (root, driven by `dataset/sources.toml`) |
| Dataset   | `harvest` `download` `ocr` `extract` `label`                            |
| Training  | `calibrate` (done: `data-pull` `train` `eval` `run` `weights-push` `tensorboard`) |
| Inference | `compare` (done: `predict`)                                             |
| Infra     | `gpu-down` `check-region` (done: `infra/gpu-setup.sh` bootstrap, local TensorBoard monitoring) |
