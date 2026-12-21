# training

Trains and evaluates models on the outputs of `dataset/`.

## Model choice

Inputs are words with boxes from French (plus German and Italian) PDFs, no page images.

| Model        | Inputs                | Languages              | Licence     | Fit                                                        |
| ------------ | --------------------- | ---------------------- | ----------- | ---------------------------------------------------------- |
| LiLT + XLM-R | text + boxes          | multilingual           | MIT         | Primary: layout-aware, no images needed                    |
| LayoutXLM    | text + boxes + image  | multilingual           | CC BY-NC-SA | Strong, but needs page images and is non-commercial        |
| LayoutLMv3   | text + boxes + image  | English only           | CC BY-NC-SA | Not a fit for French                                       |
| XLM-R        | text only             | multilingual           | MIT         | Fallback and baseline without layout                       |
| CamemBERT    | text only             | French only            | MIT         | Text-only French baseline                                  |

## Pipeline

The CPU side (`dataset/export`) does all PDF work: `just export split` assigns documents to train / val / test in the
source DB, `just export build` writes one model-input Parquet file per document (words, boxes, BIO tags, token
windows, no document labels), `just export push` uploads them, and `just db-push <source>` publishes the DB with the
split. The GPU host never opens a PDF or runs the tokenizer: it downloads the DB and those files, feeds the model
`input_ids`, `bbox` and `labels` only, and reads the DB labels (`label_documents`) only in `eval`.

## Code

| File | Holds |
| --- | --- |
| `train.py` | the pipeline, top to bottom like a notebook: config → data → model → trainer → train → evaluate → save |
| `core.py` | shared pieces: `Config` (every knob, documented), data (export files, windows, label-leak guard, empty-window sampling, collate), model (`LiltTagger`: `LiltModel` + linear or MLP head), prediction (spans to fields), scoring |
| `storage.py` | rclone: source DBs and model-input files down, weights up and down |
| `tools.py` | `bench`, regex year `baseline`, `plot`, `experiments` |
| `cli.py` | one sub-command per recipe |
| `configs/*.toml` | one file per experiment; every knob is explained in [HYPERPARAMETERS.md](HYPERPARAMETERS.md) |

`inference/` imports `core` for model loading and prediction, so a PDF goes through exactly the code that scored the runs.

Everything lives under `$IFAGE_DATA_DIR`: `training/<source>.db` (pulled DB), `<source dir>/model-input/<version>/`
(document files), `weights/<run>/` (`model/`, `run.json`, `trainer_state.json`, `eval-<source>-<export>-<split>.json`
and `-documents.csv`, TensorBoard `logs/`, `curves.png`; checkpoints are kept locally and never pushed),
`baselines/regex-year/` (baseline scores), `baselines/catalogue/` (catalogue labels scored against the hand-checked ones).

## Configs

| Config | Use |
| --- | --- |
| `smoke` | CPU check of the whole pipeline on the `smoke` export, 4 steps, head warm-up; scores mean nothing |
| `baseline` | stage 1 settings on SONAR `s3`, 3 epochs, 20% of the all-`O` windows, DOAB `d2` scored as outside data |
| `fast` | `baseline` on 3,000 train documents for 1 epoch, ~20-30 min on the L4: copy it, change one knob, compare |
| `fast-freeze`, `fast-lr`, `fast-empty` | `fast` with one knob changed: one head-only epoch first, learning rate 2e-5, every all-`O` window kept |

A run is named after its config unless `--run` is given; any knob can be overridden on the command line
(`--learning-rate 3e-5`, `--head mlp`, `--outside doab:d2`). An existing run is never overwritten.

## Recipes

| Recipe | Does |
| --- | --- |
| `just training run <config> [--run NAME] [--knob value ...] [--skip-pull] [--no-push]` | the whole pipeline: pull the DB and files (own and outside exports), train, evaluate on val, test and each outside export, write `run.json`, upload |
| `just training train <config> [...]` | train only, no download, evaluation or upload |
| `just training data-pull <source> <export>` | pull the source DB, then only the export's built files; check sha256 |
| `just training db-local <source>` | snapshot the repo DB instead (machine that built the export) |
| `just training eval <run> [--source S --export E] [--split val\|test\|all] [--outside S:E] [--limit N]` | extract fields and score them against the DB labels; source and export default to the run's own; works on older runs too |
| `just training baseline <source> <export> <split>` | regex year baseline: first 4-digit year 1500-2099 on the first pages, then the last pages, scored like the model |
| `just training bench <run> --source S --export E [--limit 100 --threads 4 --device cpu]` | inference time per document from model-input files |
| `just training plot <run>` | train/val loss and val span F1 per epoch from `trainer_state.json`, saved as `curves.png` |
| `just training experiments` | write `EXPERIMENTS.md`: one row per local run (config, changes against `baseline`, val, test and outside scores, duration) plus the regex baseline |
| `just training results-snapshot` | copy `run.json`, `trainer_state.json`, `curves.png` and `eval-*.json` of every non-smoke run, and the baseline scores, to `training/results/` (committed; no per-document CSV). The portal reads it when `$IFAGE_DATA_DIR` is missing |
| `just training weights-push <run>` / `weights-pull <run>` | rclone a run to / from `ifage_public:<bucket>/weights/<run>` |
| `just training hub-export <run> <user/repo> [--public] [--no-upload]` | stage the run under `$IFAGE_DATA_DIR/hub/<run>` as a standard `LiltForTokenClassification` (logits checked against the run), with tokenizer, `documents.csv` (`id`, `url`, `model`, `split`; a duplicate PDF takes its twin's URL), eval files and model card, then upload it to Hugging Face (private by default, needs `HF_TOKEN`); only the `linear` head converts |
| `just training tensorboard` | TensorBoard on port 6006 over every run's `logs/` (scalars and hyperparameters only) |
| `just training test` | unit tests with synthetic files and a tiny LiLT |

`run.json` keeps the full config, the head, the git commit, the device, the window counts (kept and total), the
val span metrics, the document scores and the duration of each step.

Evaluation: per document, the best title span, every author span with confidence ≥ 0.5 (at least one), and the
best date span that yields a year (rule-based: four-digit year, else a valid `dd/mm/yy`). Title is correct at
`fuzz.ratio` ≥ 90 on normalised text against title or title + subtitle (`exact` is reported too), author when any
predicted name matches a labelled one in either name order, year when equal. Reported for all and for pinned
documents: accuracy (correct / labelled) and precision (correct / predicted). Each outside export is scored on all
its splits, on its own file, never pooled with the training source. The CSV keeps, per document and field, whether the
catalogue has a value, the predicted text, the confidence and whether it is correct (calibration input). With
`--limit N` (or the `max_eval_docs` knob) only the first N documents are scored, the files get a `-firstN` suffix and
`experiments` marks the scores "(first N)".

## Steps

1. Local CPU: `just export split sonar s1 --jobs 8`, `just export build sonar s1 --jobs 8`, `just export push sonar s1`,
   `just db-push sonar`.
2. Any GPU: `just training run baseline` (or `fast` to try one knob).
3. Leakage check: `just export split sonar r1 --strategy random` (same input version, files reused), train and
   evaluate the same config on it, compare test scores with the group split.

## GPU VM

Setting up the Infomaniak GPU instance, training in `tmux`, live curves and stopping the bill: see
[infra/README.md](../infra/README.md).

## Hand-checked labels

The review page of the portal (`/data/review`) stores the title, subtitle, authors and year printed in the PDF in
`review_labels` of the source DB, with a status per field (`same` as the catalogue, `corrected`, `absent`). Refresh
the training copy with `just training db-local <source>` (or `db-push` then `data-pull` on the GPU), then:

| Recipe | Does |
| --- | --- |
| `just training eval <run> --split test --reviewed` | scores the run on the reviewed documents only, against the hand-checked labels; writes `eval-...-reviewed.json` |
| `just training baseline <source> <export> <split> --reviewed` | the regex year baseline on the same documents |
| `just training label-noise <source> <export> <split>` | scores the catalogue labels themselves: accuracy is 1 - label noise |

A field marked `absent` counts as unlabelled. `just training experiments` lists these scores in their own section.
