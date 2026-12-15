# Epic A: readable repo

Goal: drop Patrinum and every private-data or Swiss-GPU mechanism, rewrite AGENTS.md for the course scope, and give a
reviewer a map of the repo.

Owns: `dataset/patrinum`, `dataset/sources.toml`, `dataset/ocr`, `dataset/dashboard`, `dataset/common`,
`dataset/*/README.md`, `dataset/SOURCES.md`, `infra/`, `.env.example`, root `Justfile`, `AGENTS.md`, `README.md`,
`.idea/` module entry, and the privacy code in `training/` and `inference/` (only the lines listed below).

## Tasks

- [ ] Delete tracked files of `dataset/patrinum/` (`git rm`); leave its gitignored DBs on disk. Remove `mod patrinum`
  and the `mount-private` recipe from the root `Justfile`, `[patrinum]` from `dataset/sources.toml`, the `.idea` module.
- [ ] Remove the `private` key from `dataset/sources.toml` and its readers: OCR `is_private`
  (`dataset/ocr/source_config.py`; keep `--network none` for `fetch = false`), dashboard private branches
  (`dataset/dashboard/sources.py`, `browser.py`, `app.py`, templates).
- [ ] Delete `training/privacy.py`; move the public `weights_remote` into `training/weights.py`; drop `require_swiss`,
  `run_private`, `read_private`, `PrivacyError` in `train.py`, `run.py`, `evaluate.py`, `bench.py`, `fetch.py`,
  `main.py`, `inference/cli.py`; drop `--private` on `weights-pull` and `"private"` in `run.json` (still accept old
  `run.json` files that have it).
- [ ] `infra/gpu-setup.sh`: drop the private-key / `IFAGE_SWISS_HOST` check. `.env.example`: drop `IFAGE_SWISS_HOST`
  and every `IFAGE_PRIVATE*` / `RCLONE_CONFIG_IFAGE_PRIVATE*` key.
- [ ] Delete the matching tests (`training/tests/test_privacy.py`, private cases in test_transfer, test_train, test_run,
  test_gpu_setup, ocr test_source_config, dashboard test_app / test_browser); rename synthetic `patrinum` fixtures.
- [ ] Docs: `dataset/SOURCES.md` (Patrinum dropped, reason: no NDA or API key before the course ends), source READMEs
  ("stand-in for Patrinum" wording), `training/README.md` (remove Privacy and Two stages), `inference/README.md`,
  `dataset/ocr/README.md`, `dataset/dashboard/README.md`, `dataset/export/README.md`.
- [ ] Rewrite AGENTS.md: course goal and changed scope, public data only (SONAR, DOAB CC BY / BY-SA), guards from
  `plan/README.md`, keep the "Plans" section, conventions, journal rules, layout and inference import exception;
  remove private-document, Swiss-GPU, encrypted-remote and `private = true` rules; update the recipes table.
- [ ] Root `README.md` opens with a reviewer map: the problem in two lines, the graded code (`training/`,
  `inference/`), what `dataset/` produces, and the commands to reproduce (data-pull, run, predict).

## Done when

- `grep -rniE "patrinum|swiss|private" --exclude=JOURNAL.md --exclude-dir=plan --exclude-dir=slides .` (excluding
  `.venv`) only hits generic wording.
- `just <module> test` passes for common, ocr, dashboard, export, sonar.ch, doab, training, inference.
