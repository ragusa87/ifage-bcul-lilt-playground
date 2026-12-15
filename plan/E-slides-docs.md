# Epic E: slides and docs

Goal: tell the approach with numbers, mapped to the criteria in `EVALUATION.md`.

Owns: `slides/`, `docs/`.

## Tasks

- [ ] `docs/MODEL.md`: LiLT + XLM-R, 284.2M parameters (192.0M word embeddings, 86.0M text transformer, 6.1M layout
  stream, 6.7k head 960 → 7), 512 tokens per window, 7 BIO tags, first sub-token rule, training and inference speeds
  from the journal.
- [ ] `docs/DATASET.md`: sources and licences, group split and the 15% leakage of a random split, counts per split,
  why the first 5 + last 3 pages (coverage 94.8 / 97.5 / 98.6% for 5 / 5+3 / 10+3; per field at 5+3 title 99.5%,
  author 99.3%, date 98.3%; OCR 94.0% vs born-digital 97.9%), 11.8 windows per document and 57.2% all `O`, label
  copies (65% title, 64% author, 78% date) and the fix (numbers after the fix come from epic B).
- [ ] Slides (`slides/index.html`, French, rules in `slides/README.md`), each mapped to a criterion:
  - scope change: BCUL goal → course project (Patrinum lost, public sources);
  - data in numbers: documents per source and split, pages and windows, languages, born-digital vs scanned, OCR
    counts, labels found per field (counts from the source DBs and the journal);
  - heatmap of label locations: where title, author and date sit on the page (10×10 grid of `label_locations` boxes,
    0-1000 coordinates, first match per document and field, SONAR model-input layer), one small map per field, drawn
    as static SVG or PNG from SQL counts (the dashboard `/labels` page has the same view to copy from);
  - why 5 + 3 pages (coverage table and the first-match-page histogram);
  - training knobs and what each does (from `training/HYPERPARAMETERS.md` once epic C writes it);
  - overfitting: train vs val loss and F1 over epochs 1-5, stop at 3;
  - problems: copied tags, 9 h runs, leakage 92/4/4 → 80/10/10, Patrinum lost, gap on outside documents;
  - experiments table and results vs the regex baseline (placeholders marked "à compléter" until epic D);
  - future work for BCUL: calibration, review app, BCUL documents.
  Fix the 768 → 7 head on the model slide (it is 960 → 7).
- [ ] Render every slide at 1280×720 with Playwright (uvx, local Chromium in `~/.cache/ms-playwright`), check overflow
  and console errors.

## Done when

- Docs written; every slide renders cleanly; numbers trace back to the journal.
