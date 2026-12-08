# Journal

## 2026-12-08: project scaffold

- **Problem**: extract title, publication date and author from DLN monographs with calibrated per-field confidence; periodicals out of scope
- **Dataset**: target ~7,300 DNLBooks monographs from Patrinum, PDFs pending NDA + API key; MARC → labels mapping defined
- **Code**: `dataset/`, `training/`, `inference/` subprojects, root `README.md`, `AGENTS.md`, `Justfile`

## 2026-12-08: SONAR as public augmentation source

- **Problem**: the BCUL labelled set (~7,300 monographs, ~200 to hand-check for test) is small and its PDFs are not yet accessible; we need public, mostly French documents with title/author/date labels to pre-train layout learning
- **Dataset**: SONAR (sonar.ch) has 323,377 records: 309,861 journal articles (96%), 13,516 non-articles (bachelor theses 6,083, doctoral 1,534, book parts 1,353, master 1,260, books 298, others in the hundreds). Languages: 308,623 English, 10,054 French, 4,025 German, 446 Italian; French doctoral theses: 312. Decision: harvest all non-articles in every language plus 1,500 articles (1,000 French, 300 German, 200 Italian), PDF-only. Augmentation: real public documents, no synthetic augmentation yet
- **Difficulties**: OAI-PMH only offers Dublin Core, so the REST JSON is the primary record; the API stops at 10,000 results per query, so the harvest is sliced per document type; MARC is only available via swisscovery SRU and is sparse (books 13/50, doctoral 2/50, master 1/50, bachelor/book part/report/article 0/50 in random samples); the MARC records use RDA field 264 (6/7) instead of 260 (0/7), language sits in 008 (7/7) rather than 041 (1/7), 245 $c is noisy ("edited by", "O.P."), and 9XX fields hold cataloguer signatures to drop
- **Metrics**: field coverage on 7 sampled MARC records: 245 7/7, 245 $b 5/7, 100 6/7, 264 6/7, 300 6/7, 502 4/7, 856 2/7
- **Code**: harvester + Flask dashboard planned in `dataset/sonar.ch/` (SQLite with raw SONAR JSON and swisscovery MARCXML per document); S3 design: buckets `dataset-bcul` (encrypted, Swiss only) and `dataset-public`, layers `raw/`, `enriched/`, `curated/`, local SQLite as manifest

## 2026-12-08: SONAR harvest and dashboard

- **Problem**: harvest SONAR metadata locally and check whether it fits as public pre-training data before downloading PDFs
- **Dataset**: SONAR REST JSON + swisscovery MARCXML in `dataset/sonar.ch/sonar.db` (144 MB, PDFs not harvested). 14,527 documents kept with an open local PDF: 13,110 non-articles across 31 kinds (bachelor 6,057, doctoral 1,508, book part 1,299, master 1,254, conference paper 583, research report 571, preprint 515, book 283) and 1,417 sampled articles (fre 993, ger 300, ita 124, seed 42). Languages: fre 8,933, eng 2,928, ger 2,120, ita 432. Skipped: 785 no file, 763 external, 49 not PDF, 33 restricted. MARC for 323 documents (2.2%; doctoral 257, book 29, master 23), 1 MMS id not found
- **Difficulties**: French and Italian articles are exhausted below the quota (993/1,000, 124/200) because 802 French articles have no file or an external link; 14 kept document types (e.g. coar:c_998f, coar:R60J-J5BD, habilitation_thesis) are outside the label dict and keep the code as label; SONAR `extent` is filled for 60.5% and parses to pages for 47.3%
- **Metrics**: field coverage over 14,527 documents: title 100%, subtitle 45.4%, author 99.5%, year 99.6%, pages 47.3%, publisher 25.9%, MARC 2.2%. Over the 323 MARC records: 264 98.1%, 300 97.5%, 100 94.1%, 245 $b 72.1%, 700 8.7%, 041 4.3%, 260 0%
- **Code**: `dataset/sonar.ch/` (`main.py` harvest/serve/reparse, `sonar_api.py`, `swisscovery.py`, `store.py`, `harvest.py`, `dashboard.py`, `FIELDS.md`, 39 tests); recipes `just sonar harvest|serve|reparse|test`

## 2026-12-08: SONAR series, S3 sync and page selection

- **Problem**: a "No 30, 2025" line on a SONAR title page looked like a periodical issue number; checked whether it is usable metadata
- **Dataset**: PDF size estimated from 389 HEAD requests on a random sample: median 1.6 MB, mean 5.1 MB, p95 16 MB, max 277 MB; about 76 GB for all 14,527 (bachelor ~29 GB, doctoral ~26 GB). Page count missing for 7,656 documents (5,739 without `extent`, 1,917 unparsed). Series: it is a series number on a book (SONAR `series[].number`), not a periodical issue (`partOf[].numbering*`, mostly on articles and conference papers). Coverage over 14,527 documents: series 635 (4.4%), series number 530 (3.6%); research reports 346/571, books 140/283, doctoral theses 60/1,508. Decision: store as extra metadata only, not a model field; later use it to tag series lines as `O` so they are not mistaken for title or date
- **Difficulties**: first push of `sonar.db` to S3 failed three ways: rclone tried `CreateBucket` (scoped key, fixed with `--s3-no-check-bucket`), the IAM rule used `resources.bucket` instead of `parameters.bucket`, and the public bucket `ifage-public` is in ch-gva-2, not ch-dk-2 (found via the `x-amz-bucket-region` header). Pushed 137 MiB to `ifage-public/sonar.ch/sonar.db`. Open question: which pages to send to the model. LiLT reads 512 tokens per window, so not the whole PDF, but a fixed "first N pages" cut fails when ads, blank covers, "du même auteur" lists or a table of contents push the title page back, and the date may only be in a colophon on the last page. Decision so far: store full PDFs (no trimming), start with a generous window (first ~10 + last 2 pages, keep the highest-confidence answer per field), and measure on SONAR where the labelled title and year first appear before considering page scoring (ISBN, ©, "achevé d'imprimer", large fonts)
- **Code**: `series` and `series_number` columns in `documents`, `parse_series` in `sonar_api.py`, column migration in `store.connect`, `FIELDS.md` updated (MARC 490/830 noted as the BCUL candidate), 42 tests; commits "Store SONAR series name and number", "Numbered pagination in the SONAR dashboard" (`page_links` in `dashboard.py`); recipes `just sonar db-push|db-pull`
