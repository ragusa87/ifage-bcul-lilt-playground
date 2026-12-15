# Slides

Instructions for agents editing the jury deck (22 December 2026). The audience is the IFAGE jury: they grade
the approach (goal and problem, dataset, challenges, metrics, code; see [EVALUATION.md](../EVALUATION.md)), so the deck
shows the problem and the scope change, why a general LLM falls short, how the model works, our pipeline and data,
training, results and obstacles, in about 10 minutes.

## Format

- `index.html` is a standalone [reveal.js](https://revealjs.com) 5.1 deck loaded from the CDN. Keep it a single file
  the user can adapt by hand.
- Diagrams are [Mermaid](https://mermaid.js.org) text in `<pre class="mermaid">`. They render once fonts are loaded and
  before reveal.js starts (all slides are forced visible meanwhile), otherwise hidden slides draw broken diagrams.
- Every slide text is in French. Use French typography: a space before `:` and `%`, and `&nbsp;` between a number and
  its unit (`76&nbsp;Go`). Prefer plain French words ("mentions d'édition", not "impressum").
- Each slide has a kicker (`<p class="kicker">N · Section</p>`) and a short `<h2>`.
- The main story is horizontal (12 slides for 10 minutes); detail goes into vertical sub-slides (the jury can skip
  them) and speaker notes (`<aside class="notes">`, `S` in reveal.js). The first slide of a vertical stack says there
  is more below when it matters.
- Numbers come from [JOURNAL.md](../JOURNAL.md), or from counts on the source DBs. Never put document text, titles or
  names on a slide. Mark illustrative values as such and not-yet-known numbers as "à compléter".
- Figures live in `assets/` as static SVG: the label heatmaps (SQL counts on `label_locations`) and the loss and score
  curves (journal numbers). Regenerate with `uv run --no-project python slides/figures.py` from the repo root (reads
  `dataset/sonar.ch/sonar.db` read-only); its tests run with `cd slides && uvx pytest test_figures.py`.

## Workflow

1. Edit `index.html`, and this README when the structure or an intent changes.
2. Render every slide at 1280×720 with Playwright (uvx, local Chromium in `~/.cache/ms-playwright`), look at the
   screenshots, and fix overflow, clipped diagram labels, overlap with the navigation arrows and console errors.
3. Commit each change on its own with a short message (`Slides: ...`), do not push.
4. `xdg-open slides/index.html` so the user sees the result.

## Slides and what we want on each

Horizontal number · vertical letter. Criteria from `EVALUATION.md` in brackets.

| # | Kicker · title | Intent |
|---|----------------|--------|
| 0 | Title | Course project, extraction of title / date / author with confidence, jury date |
| 1 | 1 · La problématique, "Du dépôt légal de la BCUL à un projet de cours" | [goal] BCUL's need (legal deposit PDFs catalogued by hand, ~80% born-digital); scope change: registered on periodicals, refocused on monographs, BCUL PDFs never accessible (NDA, API key ~1%), dropped; today same task and model on public data (SONAR train/val/test, DOAB outside test), goal = show the approach. Notes: 403/401 file levels |
| 2 | 2 · La solution précédente, "Concept avec un LLM généraliste" | [goal] Diagram of the LLM POC and its limits (no layout, made-up confidence, event vs publication date, no learning on our data) |
| 3a | 3 · Le modèle, "Modèles existants" | [method] Table: LLM, LayoutLMv3/LayoutXLM (non-commercial), XLM-R (fallback), Docling, **LiLT + XLM-R (MIT)** chosen; RoBERTa family line |
| 3b | Comment fonctionne LiLT 1/5, "Qu'est-ce que LiLT ?" | Language-independent Layout Transformer, encoder not chat LLM, word + box per token, text part and layout part talking at every layer. Notes: what BERT-style means |
| 3c | 2/5, "Pré-entraîné sans nous" | Text part by Meta on CommonCrawl ~100 languages; layout part on ~11M IIT-CDIP pages; layout transfers to French = transfer learning |
| 3d | 3/5, "Sa sortie : un vecteur par token" | The vector as a description of word, context and position (Lausanne examples); 960 = 768 text + 192 layout |
| 3e | 4/5, "Ce que nous ajoutons" | Diagram input → fine-tuned model → head **960 → 7** → probabilities → JSON; tags legend; head 6,727 params, all 284.2M fine-tuned, softmax as confidence |
| 3f | 5/5, "Pourquoi ce modèle pour nous" | Layout matters, multilingual + MIT, text + boxes without image (fast, local), real per-token probability (calibration later) |
| 4a | 4 · Le pipeline, "Le pipeline" | [method] PDF → OCR if needed → words + boxes → pages 1-5 + last 3 → 512-token windows → LiLT → JSON; calibrated threshold and review drawn dashed (future); key figures |
| 4b | "OCR : par document, puis par page" | [dataset] Document gate (PyMuPDF text per page; born-digital skipped, 87.6%) then `--skip-text` per page (1,754 docs, 22,458 pages); rotation, effect on scans, cost. Notes: modes, failures, rotation check, 1-character threshold limit |
| 4c | "Split par groupes" | [dataset] Train / val / test roles and sizes, group rules, 15% leakage of a random split |
| 5 | 4 · Les données, "Les données en chiffres" | [dataset] Documents, pages and windows per split (SONAR) and DOAB; languages; born-digital vs OCR; labels found per field; no augmentation |
| 6a | "Où sont le titre, l'auteur et la date ?" | [dataset] Three 10×10 heatmaps of the first match per document (`assets/heatmap-*.svg`): title top, author middle, date bottom |
| 6b | "Pourquoi les 5 premières et 3 dernières pages" | [challenge] Coverage table 5 / 5+3 / 10+3 per field and first-match page shares |
| 7 | 5 · L'entraînement, "Combien de temps, et le premier résultat" | [metrics] Time per step (download, OCR, locate, S3, split, extraction, training 10 h 25 min, inference) and `stage1` doc-level accuracy val/test and precision test |
| 8 | "Surapprentissage après l'époque 3" | [metrics] Loss and score curves (`assets/loss.svg`, `assets/scores.svg`): val loss up, span F1 up, year accuracy down; stop at 3 epochs |
| 9a | 6 · Résultats, "Expériences et baseline" | [metrics] Runs table (regex, `stage1`, `baseline`, `fast` variants) on SONAR test and DOAB. **To do**: fill from epic D (`training/EXPERIMENTS.md`) |
| 9b | "Les réglages de l'entraînement" | [method] Knobs grouped by duration, optimisation, head. **To do**: align with `training/HYPERPARAMETERS.md` |
| 10a | 7 · Difficultés, "Données et pipeline" | [challenge] ❌ / ➖ / ✅ points: BCUL access, WAF, SONAR + DOAB fallback, unprinted dates, MuPDF crash, rotation, 92/4/4 split, identical PDFs, two-column layouts |
| 10b | "Entraînement" | [challenge] Label copies (65/64/78%), F1 as wrong selector, 57% empty windows and 10 h runs, overfitting, outside-document gap (to fill) |
| 11 | 8 · Le code et la suite, "Le dépôt et la suite pour la BCUL" | [code] Repo map, recipes, 423 tests, journal and run tags; future: calibration, review app, BCUL documents, OpenVINO, Parquet dataset, multi-source |
