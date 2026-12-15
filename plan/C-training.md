# Epic C: training you can tune and explain

Goal: every training choice lives in one config file, is explained, and can be changed without touching code; the
pipeline reads top to bottom; inference reuses the same prediction code.

Owns: `training/`, `inference/`.

## Tasks

- [x] Config: one TOML file per experiment in `training/configs/` (`smoke.toml`, `baseline.toml`, `fast.toml`), loaded
  into the config dataclass; CLI flags override. Knobs: `epochs`, `max_steps`, `batch_size`, `learning_rate`,
  `lr_scheduler`, `warmup_ratio`, `weight_decay`, `seed`, `freeze_epochs`, `head_lr`, `early_stopping_patience`,
  `hidden_dropout`, `head` (`linear` or `mlp`), `head_activation`, `head_init`, `max_docs`, `empty_window_ratio`.
- [x] Head module wrapping `LiltModel` (linear or Linear → activation → dropout → Linear, chosen init) returning
  `TokenClassifierOutput`, so the HF `Trainer` stays unchanged. `empty_window_ratio` keeps every tagged window and a
  seeded share of all-`O` windows in train only.
- [ ] Structure: `train.py` reads top to bottom (load config → load split → build model → train → evaluate → save);
  shared pieces in `core.py` (config, data, model and head, prediction, scoring); `storage.py` (rclone data and
  weights); `cli.py` (one sub-command per recipe). Merge or remove `report.py`, `rclone.py`, `assemble.py`,
  `evaluate.py`, `bench.py`, `fetch.py`, `weights.py`, `run.py`, `main.py`, `data.py`, `config.py`. Keep recipe names.
- [ ] Evaluation: own split, plus `--outside <source>:<export>` (e.g. `doab:d2`), each scored separately; per-document
  CSV (catalogue value, prediction, confidence, correct) next to the JSON.
- [ ] Regex baseline for the year (first 4-digit year 1500-2099 on the first pages, then the last pages), scored like
  the model: `just training baseline <source> <export> <split>`.
- [ ] `run.json` stores the full config and git commit; `just training plot <run>` saves train/val loss and F1 curves
  (PNG); `just training experiments` writes `training/EXPERIMENTS.md` from every local `run.json`.
- [ ] `training/HYPERPARAMETERS.md`: one row per knob (what it does, default, why, what we tried, what happened),
  using the journal (overfitting after epoch 3, batch 8, bf16, 57% empty windows, head-only phase needs a second Trainer).
- [x] Inference uses the shared model loading and prediction (no duplicates); CPU default 4 threads; upload page and
  API unchanged.
- [ ] Tests: config load and override, head variants (shape, init), empty-window sampling (seeded, keeps all tagged),
  regex baseline, CPU smoke run, inference on a synthetic PDF.
- [ ] Update `training/README.md` and `inference/README.md`.

## Done when

- `just training test` and `just inference test` pass; `just training run smoke` works on CPU end to end; `stage1-e1`
  re-evaluated on `s2` val still gives title 0.838, author 0.881, year 0.833 (if the data drive is mounted).
