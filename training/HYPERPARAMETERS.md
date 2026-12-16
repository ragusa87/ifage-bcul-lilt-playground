# Hyperparameters

Every training choice is a knob of `core.Config`, set in a TOML file under `configs/` and overridable on the command
line (`just training run fast --learning-rate 3e-5 --run fast-lr3e5`). A knob left out keeps its default; the defaults
are the stage 1 settings, so an older run and a config with no changes train the same way. `run.json` stores the full
config of every run, and `just training experiments` lists what each run changed against `configs/baseline.toml`.

Numbers below come from `JOURNAL.md`, all on one NVIDIA L4: stage 1 (LiLT on SONAR `s2`, train 11,655 / val 1,414 / test
1,414 documents), then the epic D runs on SONAR `s3` (test 1,415) and DOAB `d3` (test 118). Scores are document
accuracy title / author / year.

## Data

| Knob | What it does | Default | Why | What we tried, what happened |
| --- | --- | --- | --- | --- |
| `source`, `export` | Source DB and export (group split, model-input files) to train on | `sonar`, `s2` | SONAR is the largest public labelled set; `s2` is the stage 1 export, kept so `stage1` stays re-evaluable | `baseline` and `fast` use `s3`, rebuilt with one tag per catalogue value (epic B) |
| `max_docs` | Seeded subset of the train documents (0: all) | 0 | Short runs to compare knobs | `fast` keeps 3,000 documents for a ~20-30 min run. SONAR `s3` test title / author / year, 1 epoch: 1,000 docs 0.724 / 0.765 / 0.555 (training 446 s), 3,000 docs 0.834 / 0.813 / 0.647 (800 s), 6,000 docs 0.852 / 0.826 / 0.704 (1,323 s); full train, 3 epochs (`baseline`) 0.871 / 0.858 / 0.725. DOAB `d3` 50 / 100 / 200 / 435 docs: see `init` |
| `max_eval_docs` | First N documents of val (span F1 during training) and of each document-level evaluation (0: all) | 0 | CPU smoke runs on a full export; scores on a subset are marked "(first N)" | Off for real runs: 1,414 val documents are what the runs are compared on |
| `empty_window_ratio` | Share of all-`O` train windows kept; every window with a tag is kept, val is never sampled | 1.0 | 57.2% of `s2` train windows (78,878 of 137,884) hold no tag: they cost time and teach mostly `O` | 0.2 gives 74,782 windows on `s2`, 9,348 steps per epoch instead of 17,236 (1.84x faster); on `s3` (88.9% all `O`) it keeps 40,153 of 138,907 windows, 5,020 steps per epoch (3.4x faster than `s2`); `baseline` uses it. `fast-empty` (1.0) against `fast` (0.2): 2,368 s instead of 1,067 s and worse on `s3` test (0.792 / 0.777 / 0.671 against 0.834 / 0.813 / 0.647), though its span F1 is the best (0.678): 0.2 is kept |
| `outside` | Other exports scored after training, each on its own, never pooled with the own split | none | The val set comes from the training domain and overestimates real use | `baseline` and `fast` score DOAB `d2`, never used for training. Once a model trains on DOAB (`doab-*`), DOAB `d3` test (118 documents) is the outside score and SONAR `s3` test measures forgetting |

## Optimisation

| Knob | What it does | Default | Why | What we tried, what happened |
| --- | --- | --- | --- | --- |
| `epochs` | Passes over the train windows | 5 | Stage 1 setting | Val loss rose after epoch 1 (0.0265 / 0.0277 / 0.0278 / 0.0328 / 0.0360) while span F1 rose to epoch 5 (0.727 → 0.787). Document-level year fell from 0.833 (epoch 1) to 0.787 (epoch 5), title gained less than a point after epoch 3: `baseline` stops at 3, `fast` at 1. `baseline` (3 epochs on fixed labels): val loss 0.0152 / 0.0092 / 0.0090, no longer rising. `doab-*` use 5 epochs on 435 documents (890 steps, 7 min) |
| `max_steps` | Stop after this many optimizer steps (-1: use `epochs`); evaluates once at the end | -1 | Smoke runs | `smoke` uses 4 steps on CPU |
| `batch_size` | Windows of 512 tokens per step | 8 | Fits LiLT base on 16 GB with bf16 | Not a speed lever on the L4 (journal, iteration speed) |
| `grad_accum` | Steps summed before one update (effective batch = `batch_size` × `grad_accum`) | 1 | Not needed at batch 8 | Not tried |
| `learning_rate` | Peak AdamW learning rate of the full fine-tuning | 5e-5 | Usual range for BERT-size encoders (1e-5 to 5e-5) | Stage 1: 5e-5, 2.45 steps/s, 10 h 25 min for 5 epochs (86,180 steps). `fast-lr` (2e-5): `s3` test 0.806 / 0.832 / 0.655 against `fast` 0.834 / 0.813 / 0.647, lower title, higher author (many names, strict author 0.498). 2e-5 is kept for fine-tuning on DOAB from `baseline`, so the SONAR knowledge is not overwritten |
| `lr_scheduler` | Decay after warm-up: `linear`, `cosine`, `constant` | `linear` | Hugging Face default | Linear decay reached 1.3e-5 at step 66,150 and 0 at the end of epoch 5 |
| `warmup_ratio` | Share of steps raising the learning rate from 0 | 0.1 | Avoids large updates while the new head is random | Not varied |
| `weight_decay` | AdamW decay on the weights | 0.01 | Light regularisation, usual value | Not varied |
| `seed` | Seed of head init, shuffling, document and window sampling | 42 | Runs repeat exactly | `fast` with seeds 42 / 7 / 123: `s3` test title 0.834 / 0.828 / 0.820, author 0.813 / 0.806 / 0.802, year 0.647 / 0.680 / 0.644 (spread 1.4 / 1.1 / 3.6 points); DOAB `d2` title 0.599 / 0.754 / 0.635, author 0.889 / 0.794 / 0.857, year 0.633 / 0.740 / 0.608 (spread 15.5 / 9.5 / 13.2). Gaps on DOAB between short runs below ~15 points are noise |
| `early_stopping_patience` | Stop after this many evaluations without a better span F1 (0: off); the best checkpoint is kept anyway | 0 | Off to keep stage 1 behaviour | Span F1 kept rising while document scores fell, so it would not have stopped stage 1: the selector matters more than the stop |
| `workers` | Data loader processes | 2 | Enough to feed the L4 | `smoke` uses 0 for CPU |
| mixed precision | bf16 when the GPU supports it, not a knob | on (GPU) | Halves memory, faster on the L4 | Always on for stage 1 |

## Transfer learning

| Knob | What it does | Default | Why | What we tried, what happened |
| --- | --- | --- | --- | --- |
| `init` | Starting weights: Hugging Face id, local path or an earlier run name | `nielsr/lilt-xlm-roberta-base` | Pre-trained LiLT + XLM-RoBERTa, multilingual, text + layout, MIT | An earlier run chains training; the run it came from is kept in `run.json` (`init_run`). DOAB `d3` test title / author / year, from `baseline` (`doab-ft*`) against plain LiLT (`doab-scratch*`): 50 docs 0.754 / 0.652 / 0.831 vs 0.076 / 0.000 / 0.000; 100 docs 0.856 / 0.652 / 0.822 vs 0.593 / 0.152 / 0.000; 200 docs 0.873 / 0.652 / 0.831 vs 0.771 / 0.424 / 0.746; 435 docs 0.898 / 0.712 / 0.839 vs 0.822 / 0.636 / 0.822. `baseline` before stage 2: 0.390 / 0.682 / 0.822. Forgetting, `s3` test: `doab-ft` 0.859 / 0.838 / 0.725 against `baseline` 0.871 / 0.858 / 0.725 |
| `freeze_epochs` | Epochs training the head alone, LiLT frozen, before the full fine-tuning | 0 | The two-phase recipe of the course notebook | Needs a second `Trainer`: Hugging Face builds the optimizer from the parameters that require gradients, so frozen parameters would never join it. Head-only training alone was judged useless: one linear layer cannot tag tokens without the encoder adapting. `fast-freeze` (1 head-only epoch, then 1 full epoch): `s3` test 0.833 / 0.822 / 0.667, same as `fast`; DOAB `d2` 0.289 / 0.563 / 0.516 against 0.599 / 0.889 / 0.633; 1,259 s instead of 1,067 s. Not kept |
| `head_lr` | Learning rate of the head-only phase | 1e-3 | A fresh head can learn faster than the encoder | 1e-3 in `fast-freeze`, see `freeze_epochs` |
| `hidden_dropout` | Dropout inside LiLT | 0.1 | LiLT default | Candidate against the overfitting seen after epoch 1 |

## Head

The head maps each token's LiLT output (768 values) to the 7 BIO tags. `LiltTagger` wraps `LiltModel` and returns the
same `TokenClassifierOutput` as `LiltForTokenClassification`, so the `Trainer` is unchanged.

| Knob | What it does | Default | Why | What we tried, what happened |
| --- | --- | --- | --- | --- |
| `head` | `linear` (dropout, Linear 768 → 7) or `mlp` (dropout, Linear, activation, dropout, Linear) | `linear` | Same as `LiltForTokenClassification`, the stage 1 head | `mlp` adds capacity on top of the encoder, to compare with `fast` |
| `head_hidden` | Width of the `mlp` hidden layer | 256 | Between 768 and 7 | - |
| `head_activation` | `gelu`, `relu` or `tanh` (`mlp` only) | `gelu` | The activation used inside XLM-RoBERTa | - |
| `head_init` | Init of new head weights: `normal` (std 0.02), `xavier` (uniform), `zeros` (last layer only, every class equal at start) | `normal` | Hugging Face default for LiLT | Applied only when the head is new; a head loaded from an earlier run keeps its weights |
| `head_dropout` | Dropout before each head layer | 0.1 | LiLT default (`hidden_dropout_prob`) | - |

## Fixed choices (not knobs)

| Choice | Value | Why |
| --- | --- | --- |
| Checkpoint selection | best val span F1 (seqeval), `load_best_model_at_end` | Stage 1 kept epoch 5 (span F1 0.787) though document-level year was better at epoch 1: span F1 rewards copied header tags. Fixing the labels (epic B) is the planned answer |
| Windows | 512 tokens, stride 128, first 5 and last 3 pages | Set by the export (`dataset/export`), shared with inference |
| Document fields | best title span, authors ≥ 0.5 confidence (at least one), best date span with a year | Rules in `core.pick`, scored by `core.score_document` |
