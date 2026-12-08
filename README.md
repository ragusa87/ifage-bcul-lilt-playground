# bcul-ifage

The IFAGE AI course project for BCU Lausanne. We fine-tune a small, layout-aware model that extracts the
**title**, **publication date** and **author** from the digital legal deposit (DLN) monographs. Each field comes
with a calibrated confidence score, and a low score sends the document to manual review.

The current proof of concept uses a general LLM. Its confidence scores have no mathematical basis, and it confuses
event dates with publication dates. A dedicated model trained on our own labelled dataset gives real per-field
probabilities.

The results are presented to the jury on 22 December 2026.

## Data

| Source | Documents | Role |
| ------ | --------- | ---- |
| BCUL DLN monographs (Patrinum, DNLBooks) | ~7,300 labelled, ~200 hand-checked for test | Fine-tuning and evaluation. Private, PDFs pending NDA + API key |
| [SONAR](https://sonar.ch) | 13,516 non-articles (theses, books, reports) + 1,500 sampled articles | Public augmentation for layout pre-training. 10,054 French records across the whole repository |

The BCUL labelled set is small, so public repositories with clean title, author and date metadata augment it.
French documents come first, and German and Italian add layout variety.

Agents and contributors: read [AGENTS.md](AGENTS.md) first. It holds the rules (private data, Swiss-only training),
the data sources, the pipeline and the conventions. [JOURNAL.md](JOURNAL.md) logs each session for the final slides.

## Layout

| Folder        | Purpose                                              |
| ------------- | ---------------------------------------------------- |
| `dataset/`    | Data collection, cleaning and versioning             |
| `training/`   | Model training and evaluation                        |
| `inference/`  | Running trained models on new inputs                 |

Each subproject is self-contained (its own dependencies, tests and README).
Data flows one way: `dataset` → `training` → `inference`.

## Usage

Commands go through [just](https://github.com/casey/just):

```sh
just            # list recipes
just in dataset ls
```
