# Slides

Jury presentation (22 December 2026), in French. `index.html` is a standalone
[reveal.js](https://revealjs.com) 5.1 deck: open it in a browser (internet needed for the CDN).
Diagrams are [Mermaid](https://mermaid.js.org) code inside `<pre class="mermaid">`, so they are edited as text.

Keys: arrows to navigate (down arrow for sub-slides; space goes through every slide in order), `S` speaker notes, `F` full screen, `Esc` overview,
`?print-pdf` in the URL then print to export a PDF.

## Structure

| # | Slide | Content | Status |
|---|-------|---------|--------|
| 0 | Title | Project, BCUL, jury date | done |
| 1 | La problématique | Legal deposit (DLN) cataloguing by hand, 80% born-digital / 20% scans; constraint: private documents, Swiss GPU only, none sent to an LLM; scope moved from periodicals to monographs (DNLBooks, 7,380 MARC records used as labels) | reason for dropping periodicals to add |
| 2 | La solution précédente | Diagram PDF → OCR if scan, else native text → prompt with the text of pages 1-3 + last 2 → LLM → JSON; limits: no position on the page, no real confidence, event vs publication date, private data sent out | done |
| 3.1 | Le choix du modèle | Table of existing models (LLM, LayoutLMv3/LayoutXLM, XLM-R, LiLT) by input, licence, languages; LiLT chosen; family note (RoBERTa, XLM-R, CamemBERT) | done |
| 3.2 | Le modèle d'origine | Diagram of LiLT inputs (tokens + 0-1000 boxes) and outputs (768-d vector per token, then our head: 7 BIO scores per token) | done |
| 4.1 | Notre solution | Pipeline diagram PDF → OCR if scan → words + boxes → pages 1-5 + last 3 → 512-token windows → fine-tuned LiLT → JSON + confidence → threshold → pre-filled record or manual review; key numbers | done |
| 4.2 | Split par groupes | Each source split separately with the same rules; current numbers are SONAR only. Role and size of train (11,655, learns the weights), val (1,414, hyperparameters, calibration, review thresholds) and test (1,414, final measure, will hold the ~200 hand-checked documents); group criteria (same work, first-page layout cluster refined by institution, series, PDF producer); 15% leakage with a random split | done |
| 4.3 | Mesures | Regex vs LLM POC vs LiLT on test: title, author, year, ECE, share accepted without review, precision on accepted | to fill after training |
| 4b | Deux briques | What a BERT-style model is (encoder only, masked-word pre-training, one vector per token + task head); XLM-RoBERTa reads text in ~100 languages; LiLT adds a layout branch on each token's box | done |
| 4c | Avant et après fine-tuning | Two diagrams: pre-trained LiLT + XLM-RoBERTa (tokens + boxes → 768-d vector per token, no label) vs our fine-tuned one (same input on pages 1-5 + last 3 → classification head 768 → 7 → BIO probabilities → JSON assembled in code with per-field confidence); list of the 7 tags and their legend (B-, I-, O, TITRE, AUTEUR, DATE) | done |
| 5 | Difficultés techniques | Data (Patrinum NDA/API, SONAR fallback, missing dates on scans, running headers) and pipeline (OCR failures and rotation, split leakage) | done |

Numbers come from [JOURNAL.md](../JOURNAL.md).
