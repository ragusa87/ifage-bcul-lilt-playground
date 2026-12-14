# Slides

Instructions for agents editing the jury deck (22 December 2026). The audience is the IFAGE jury: they grade
fine-tuning on a dataset we built, so the deck shows the problem, why a general LLM falls short, the model we chose,
our pipeline and data, results, and obstacles.

## Format

- `index.html` is a standalone [reveal.js](https://revealjs.com) 5.1 deck loaded from the CDN. Keep it a single file
  the user can adapt by hand.
- Diagrams are [Mermaid](https://mermaid.js.org) text in `<pre class="mermaid">`. They render once fonts are loaded and
  before reveal.js starts (all slides are forced visible meanwhile), otherwise hidden slides draw broken diagrams.
- Every slide text is in French. Use French typography: a space before `:` and `%`, and `&nbsp;` between a number and
  its unit (`76&nbsp;Go`). Prefer plain French words ("mentions d'édition", not "impressum").
- Each slide has a kicker (`<p class="kicker">N · Section</p>`) and a short `<h2>`.
- Prefer horizontal slides: the user navigates with the right arrow and missed vertical sub-slides.
- Numbers come from [JOURNAL.md](../JOURNAL.md). Never put private document text, titles or names on a slide.
  Mark illustrative values as such.

## Workflow

1. Edit `index.html`, and this README when the structure or an intent changes.
2. Render every slide at 1280×720 with Playwright (uvx, local Chromium in `~/.cache/ms-playwright`), look at the
   screenshots, and fix overflow, clipped diagram labels, overlap with the navigation arrows and console errors.
3. Commit each change on its own with a short message (`Slides: ...`), do not push.
4. `xdg-open slides/index.html` so the user sees the result.

## Slides and what we want on each

| # | Kicker · title | Intent |
|---|----------------|--------|
| 0 | Title | Project, BCU Lausanne, jury date |
| 1 | 1 · La problématique, "Le dépôt légal numérique à la BCUL" | Legal deposit PDFs catalogued by hand (title, date, author); ~80% born-digital, ~20% scans; goal: pre-fill the record and send only doubtful cases to manual review. The privacy rules (Swiss GPU only, no private document sent to an LLM) are a constraint here, not a difficulty. Second box: scope moved from periodicals to monographs (DNLBooks, 7,380 MARC records used as labels). **To do**: the reason periodicals were dropped |
| 2 | 2 · La solution précédente, "Concept avec un LLM généraliste" | Diagram: PDF → scan? yes: OCR / no: native PDF text → prompt with pages 1-3 + last 2 → LLM (hint: Mistral 3 at Infomaniak) → JSON title, date, author + confidence. Limits: no idea where a field is on the page, no measurable confidence (the score is made up), event vs publication date, private documents sent out, no learning on our data |
| 3 | 3 · Le choix du modèle, "Modèles existants" (+ sub-slide "LiLT : entrées et sorties") | Table: general LLM (verdict "—"), LayoutLMv3/LayoutXLM (non-commercial licence), XLM-RoBERTa (fallback, no layout), **LiLT (MIT) + XLM-RoBERTa (MIT)** chosen. No Donut. Docling (MIT): converts a PDF into structure and reading order, but has no title/author/date extraction; possible upstream step for multi-column reading order. Family line under the table: RoBERTa = BERT trained longer and better, XLM-R = RoBERTa on ~100 languages, CamemBERT = RoBERTa on French only. Sub-slide: LiLT text and layout streams, output vector per token, then our head |
| 4 | 4 · Notre solution, "Le pipeline" (+ sub-slides "Split par groupes", "Performances") | Pipeline diagram up to pre-filled record or manual review; key figures, the split given as 80/10/10 with train / val / test sizes and marked SONAR. Split slide: role of each split (train learns the weights; val chooses hyperparameters, calibration and review thresholds; test is the final measure, used once), group rules, 15% leakage of a random split; each source is split separately with the same rules and the numbers are SONAR only. Results table: regex vs LLM POC vs LiLT. **To do**: fill after training |
| 5 | 4 · Le modèle, "Deux briques : XLM-RoBERTa + LiLT" | What a BERT-style model is (Google 2018, encoder only, reads both directions, does not generate text unlike GPT or Claude, pre-trained by guessing ~15% masked words, outputs one vector per token then a small task head). XLM-RoBERTa: multilingual, ~100 languages, text only. LiLT: a second small branch reads each token's box and mixes it with XLM-R, so the model knows a token is big, centred, at the top of page 1 |
| 6 | 4 · Le modèle, "LiLT + XLM-RoBERTa : avant et après fine-tuning" | Two diagrams, input → model → output: the pre-trained model (output illustrated as numbers per token, no label) and our fine-tuned one (classification head 768 → 7, output illustrated as tag + probability per token, then assembly into JSON with per-field confidence). List the 7 tags (O, B/I-TITRE, B/I-AUTEUR, B/I-DATE) and the meaning of B-, I-, O. Green marks our additions; fine-tuning retrains the whole model; assembly is code |
| 7 | 5 · Difficultés techniques, "Obstacles rencontrés" | Data and pipeline boxes; each point starts with ❌ (negative), ➖ (neutral) or ✅ (positive) instead of a bullet: Patrinum NDA ❌, SONAR fallback (14k documents, 76 Go) ✅, dates missing on scans ➖, titles repeated in running headers ➖, OCR ➖, train/test leakage fixed ✅, multi-column layouts (bulletins, magazines) probably weakly supported ➖: rare in the training data and the word reading order is uncertain |
