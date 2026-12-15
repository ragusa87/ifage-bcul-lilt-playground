# Dataset

Public PDFs whose catalogue records give the labels (title, authors, year). We locate where each label is printed,
tag those words, and train on words + boxes. Numbers come from [JOURNAL.md](../JOURNAL.md) and from counts on the
source DBs (`dataset/sonar.ch/sonar.db`, `dataset/doab/doab.db`) on 2026-12-15.

## Sources

| Source | Role | Documents | Licence | Labels from |
| --- | --- | ---: | --- | --- |
| [SONAR](https://sonar.ch) (Swiss open archive) | train / val / test | 14,527 PDFs downloaded (66.2 GB, 1,267,528 pages), 14,483 usable | open access; licence per record, mostly undefined (8,881 "License undefined", 3,176 none, 1,137 CC BY-NC-SA, 670 CC BY, ...). PDFs are not redistributed | SONAR REST JSON (title, subtitle, authors, year) |
| [DOAB](https://www.doabooks.org) via [biglam/doab-metadata-extraction](https://huggingface.co/datasets/biglam/doab-metadata-extraction) | outside test set, never trained on | 8,086 records harvested, 603 PDFs downloaded (4.9 GB), 581 usable | CC BY / BY-SA only | MARC (245, 720 with role, 008) |

Every source considered and why it was kept or dropped: [dataset/SOURCES.md](../dataset/SOURCES.md). BCU Lausanne's
DLN monographs, the original target, never became available (no NDA, API key reaching ~1% of the files).

SONAR selection: every non-article (bachelor 6,046, doctoral 1,493, book parts 1,299, master 1,246, conference
papers 583, reports 569, preprints 514, books 279, ...) plus 1,417 sampled French, German and Italian articles.

### Languages (usable documents)

| Language | SONAR `s2` | DOAB `d1` |
| --- | ---: | ---: |
| French | 8,912 | 3 |
| English | 2,910 | 365 |
| German | 2,118 | 63 |
| Italian | 430 | 139 |
| Other or empty | 113 | 11 |

### Born-digital and scanned (OCR)

PDFs are classified by PyMuPDF characters per page; OCRmyPDF (`fra+deu+ita`, Tesseract) runs on the others.

| | SONAR | DOAB |
| --- | ---: | ---: |
| Born-digital, no OCR | 12,729 (87.6%) | 334 |
| Mixed, OCR done | 1,191 | 246 |
| Scanned, OCR done | 563 | 0 |
| OCR failed (broken streams, blacklisted) | 44 | 4 |

SONAR OCR: 1,754 documents, 22,458 pages OCRed, 64 documents with 550 rotated pages, about 10 h.

## Labels located on the page

`just export locate` searches every page for each label (fuzzy title and author at `fuzz.ratio` ≥ 90 on normalised
text, exact year) and stores every match with its box in `label_locations` (no text). The model reads the OCR layer
when it exists, else the original PDF.

| Field | SONAR found / labelled | DOAB found / labelled |
| --- | ---: | ---: |
| Title | 14,090 / 14,483 (97.3%) | 579 / 581 (99.7%) |
| Author | 14,019 / 14,411 (97.3%) | 471 / 476 (98.9%) |
| Date (year) | 13,261 / 14,422 (91.9%) | 572 / 581 (98.5%) |

On SONAR scans the year is found for 62.4% only: book chapters, articles and posters do not print it (it sits on the
volume's imprint page). OCR raises the found rate on scans from 0 to 92.3% (title), 94.8% (author), 62.4% (date).

### Where the labels sit

First match per document and field (first page with a match, topmost box), SONAR model-input layer, 0-1000
coordinates on a 10 × 10 grid. Colour: square root of the count, scaled per map.

| Title (14,090) | Author (14,019) | Date (13,261) |
| :---: | :---: | :---: |
| ![title](../slides/assets/heatmap-title.svg) | ![author](../slides/assets/heatmap-author.svg) | ![date](../slides/assets/heatmap-date.svg) |
| 61.5% top 30% of the page | 57.9% middle 40% | 59.0% bottom 30% |

Regenerate with `uv run --no-project python slides/figures.py` (reads the DB read-only, writes `slides/assets/`).

## Why the first 5 + last 3 pages

LiLT reads 512 tokens at a time, so not the whole PDF. Share of found labels whose first match falls inside the page
window (SONAR model-input layer, journal 2026-12-09):

| Window | All fields | Title | Author | Date |
| --- | ---: | ---: | ---: | ---: |
| First 5 | 94.8% | | | |
| **First 5 + last 3** | **97.5%** | **99.5%** | **99.3%** | **98.3%** |
| First 10 + last 3 | 98.6% | | | |

At 5 + 3, OCR PDFs reach 94.0% against 97.9% for born-digital ones. A re-query after the two-digit date rule
(2026-12-15) gives the same within 0.3 point (94.5 / 97.5 / 98.6%; title 99.1% on the first 5 alone, author 98.2%,
date 96.2%). The last pages catch colophons and imprint dates; going to 10 + 3 adds 1.1 point for up to 5 more
pages per document.

First page with a match, by field:

| Field | Found | p. 1 | p. 2 | p. 3 | p. 4-5 | p. 6-10 | p. > 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| title | 14,090 | 93.9% | 2.4% | 1.7% | 1.1% | 0.7% | 0.2% |
| author | 14,019 | 90.8% | 4.3% | 1.9% | 1.3% | 0.7% | 1.1% |
| date | 13,261 | 86.4% | 5.9% | 2.1% | 1.7% | 1.6% | 2.3% |

## Split

Train / val / test live in the source DB (`exports`, `export_documents`). Documents are grouped so near-identical ones
never sit on both sides:

- same work: normalised title + first author;
- same first-page layout: 16 × 16 word-box occupancy + aspect ratio, HDBSCAN clusters, refined by institution, series
  and PDF producer (metadata only refines a cluster, it never joins unclustered documents);
- groups assigned whole, large groups to train, the rest by `StratifiedGroupKFold` on the publication decade.

A random per-document split leaks: measured with the `s2` groups, 219 of its 1,449 test documents (15.1%) and 204 of
1,448 val (14.1%) share a group with a train document. The first group split came out 92/4/4 because metadata chained
unrelated documents into groups of up to 1,792; fixed in `s2`.

| Export | Split | Documents | Groups | Pages (window) | Windows |
| --- | --- | ---: | ---: | ---: | ---: |
| SONAR `s2` | train | 11,655 | 10,113 | 89,468 | 137,884 |
| | val | 1,414 | 1,251 | 10,897 | 17,150 |
| | test | 1,414 | 1,219 | 10,874 | 17,056 |
| DOAB `d1` | train / val / test | 536 / 23 / 22 | | 4,645 | 4,771 |

DOAB `d1` is used whole as an outside test set: `stage1` never saw it. Known issue: 11 identical PDFs sit across `s2`
splits (6 train/val, 4 train/test, 1 val/test).

## Model input

One Parquet file per document (`input_version` `p5-3-t512-s128-f3bf36`): words, boxes (0-1000), BIO tags and the
tokenized windows (512 tokens, stride 128). Document labels are never written to these files; evaluation reads them
from the DB. Extraction of 14,433 files: 3 min 36 s on 12 workers (~15 ms per document).

SONAR `s2` train: 137,884 windows, 11.8 per document; 59,006 (42.8%) hold at least one tag, 78,878 (57.2%) are all
`O`.

## Label copies and the fix

`s2` tags every match on every page of the window, not only the printed metadata:

| Field | Matches | First match per catalogue value | Copies |
| --- | ---: | ---: | ---: |
| Title | 61,028 | 21,267 | 65% |
| Author | 53,795 | 19,407 | 64% |
| Date | 47,611 | 10,481 | 78% |

22,102 title and 20,758 author copies sit in the top or bottom 10% of the page (running headers); 21,031 date copies
are on the last 3 pages (likely bibliography years). This teaches the model that headers and cited years are metadata
and lets span F1 reward them; year accuracy fell from 0.833 (epoch 1) to 0.787 (epoch 5) on val.

Fix (epic B): tag only the first match per catalogue value outside the top and bottom 10% of the page, keep identical
PDFs in one split, new `input_version`. Counts after the fix: *to be filled from epic B*.

## Augmentation

None: real public documents only, no synthetic pages.
