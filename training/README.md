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

Everything lives under `$IFAGE_DATA_DIR`: `training/<source>.db` (pulled DB), `<source dir>/model-input/<version>/`
(document files), `weights/<run>/` (`model/`, `run.json`, `eval-*.json`, `eval-*-documents.parquet`, TensorBoard `logs/`;
checkpoints are kept locally and never pushed).

| Recipe | Does |
| --- | --- |
| `just training run <run> --source S --export E [train options] [--skip-pull] [--no-push]` | everything below in five steps: check privacy, `data-pull`, `train`, `eval` on val and test, `weights-push` (`run.py`) |
| `just training data-pull <source> <export>` | pull the source DB, then only the export's built files; check sha256 |
| `just training db-local <source>` | snapshot the repo DB instead (machine that built the export) |
| `just training train <run> --source S --export E [--init X --epochs 5 --lr 5e-5 --batch-size 8 --max-steps N --freeze-epochs 1]` | fine-tune `LiltForTokenClassification` on train (`--freeze-epochs` trains the head alone first, at `--head-lr`), keep the best val token F1 checkpoint |
| `just training eval <run> --source S --export E [--split test]` | extract fields and score them against the DB labels |
| `just training weights-push <run>` / `weights-pull <run> [--private]` | rclone a run to / from its remote |
| `just training tensorboard` | TensorBoard on port 6006 over every run's `logs/` (scalars and hyperparameters only) |
| `just training test` | unit tests with synthetic files and a tiny LiLT |

`--init` takes a Hugging Face id (default `nielsr/lilt-xlm-roberta-base`), a local path, or an earlier run name.

Evaluation: per document, the best title span, every author span with confidence ≥ 0.5 (at least one), and the
best date span that yields a year (rule-based: four-digit year, else a valid `dd/mm/yy`). Title is correct at
`fuzz.ratio` ≥ 90 on normalised text against title or title + subtitle (`exact` is reported too), author when any
predicted name matches a labelled one in either name order, year when equal. Reported for all and for pinned
documents: accuracy (correct / labelled) and precision (correct / predicted). The per-document file keeps field,
correctness and confidence only, for calibration later.

## Privacy

A run is private when its source is private in `dataset/sources.toml` (missing key = private) or its `--init` run is.
Private training, evaluation, data pulls and weight transfers refuse to run unless `IFAGE_SWISS_HOST=1` is set in
`.env`, which only the Swiss GPU host does. Private weights go to `ifage_private:weights/<run>` (encrypted), public
ones to `ifage_public:<bucket>/weights/<run>`; the remote follows `run.json`, so a private run cannot be pushed to the
public bucket.

## Two stages

1. Local CPU: `just export split sonar s1 --jobs 8`, `just export build sonar s1 --jobs 8`, `just export push sonar s1`,
   `just db-push sonar`.
2. Any GPU (public data may train abroad): `just training run stage1 --source sonar --export s2`.
3. Swiss GPU (`IFAGE_SWISS_HOST=1`): `just training weights-pull stage1`, then
   `just training run stage2 --source patrinum --export p1 --init stage1`.
4. Leakage check: `just export split sonar r1 --strategy random` (same input version, files reused), train and
   evaluate the same config on it, compare test scores with the group split.

## GPU VM

`infra/gpu-setup.sh` turns a fresh Ubuntu GPU VM into a training host: it installs `git`, `sqlite3`, `tmux`, `uv`, `just`
(`rust-just`) and `rclone`, clones the repo through the forwarded SSH agent into `~/bcul-ifage`, moves `~/.env` there
with `IFAGE_DATA_DIR=~/ifage-data`, runs `uv sync` and checks that torch sees the GPU. It needs the NVIDIA driver
already installed (GCP Deep Learning VM image, or `sudo ubuntu-drivers install`). Running it again pulls and resyncs.

```
scp infra/gpu-setup.sh .env user@vm:
ssh -A user@vm bash gpu-setup.sh
ssh -L 6006:localhost:6006 user@vm
cd bcul-ifage && just training run stage1 --source sonar --export s2
```

| Host | `.env` |
| --- | --- |
| Abroad (Google, ...) | public keys only; the script aborts if any `RCLONE_CONFIG_IFAGE_PRIVATE*` key has a value |
| Infomaniak (Swiss) | add `IFAGE_SWISS_HOST=1` and keep the private keys |

Run inside `tmux` so the run survives a dropped connection; `just training tensorboard` in a second window shows the
curves on the laptop at http://localhost:6006 through the tunnel. Monitoring stays local: no third-party tracker,
since logs of private runs are pushed only with their weights to the encrypted remote.
