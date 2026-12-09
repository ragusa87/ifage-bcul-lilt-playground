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
- **Code**: `series` and `series_number` columns in `documents`, `parse_series` in `sonar_api.py`, column migration in `store.connect`, `FIELDS.md` updated (MARC 490/830 noted as the BCUL candidate), 42 tests; commits "Store SONAR series name and number", "Numbered pagination in the SONAR dashboard" (`page_links` in `dashboard.py`); recipes `just sonar db-push|db-pull`; root `just mount-public|mount-private` (read-only rclone mounts); `just sonar download` (`download.py`, `datadir.py`: PDFs into `$IFAGE_DATA_DIR/sonar.ch/pdf`, which must exist and be writable, with size, sha256 and page count in a `pdf_files` table) and `just sonar pdfs-push`; 56 tests

## 2026-12-08: OCR command

- **Problem**: give every PDF a text layer before word + box extraction; run OCRmyPDF on one document or a filtered source, record results in the source DB as pending S3 push
- **Dataset**: SONAR, French documents ordered by pid. Dry run on the first 20: 3,457 pages; classification by PyMuPDF chars per page, blank pages (no text, images or drawings) ignored: born_digital 16, mixed 2, scanned 2; 332 pages to OCR in skip mode. Without the blank-page rule the split was 9/9/2 (7 "mixed" documents only had blank pages)
- **Difficulties**: `jbarlow83/ocrmypdf-ubuntu:v17.15.1` ships fra/deu/eng but not ita, and has no CA certificates (HTTPS downloads failed); both added with apt. `ocrmypdf --skip-text` on 299638 exited 4 (output invalid: 14 undecodable JPXDecode streams already in the input), recorded as failed. `$(test -t 1)` in a just recipe is always false, so the TTY check moved out of the substitution. The only network code in OCRmyPDF 17 is the RapidOCR model download, so `--ocr-engine tesseract` is pinned
- **Metrics**: `--jobs 2` (8 threads each, 16-CPU host) on 4 needs-OCR documents: 3 done, 1 failed, 489 pages in 3 min 55 s, 2.07 pages/s, 0.59 s/page, peak RSS 1,249 MB. Scanned 291 pages: 212.8 s, 1,406 CPU s (4.8 CPU s/page), peak RSS 701 MB; scanned 36 pages with rotate + deskew: 60.0 s, 301 CPU s, 1,249 MB. Redo of the 36-page scan alone (16 threads, `--mode redo`): 17.6 s, 2.04 pages/s, 153 CPU s, 1,498 MB, 66,422 chars after vs 0 before. Unit tests 69, integration test 1 (image-only PDF, inside the image)
- **Code**: `dataset/ocr/` (`main.py`, `selection.py`, `analysis.py`, `fetch.py`, `ocr.py`, `procs.py`, `scheduler.py`, `state.py`, `progress.py`, `sources.toml`, `Dockerfile`, tests); tables `ocr_runs` and `objects` in `sonar.db`; outputs in `dataset/sonar.ch/enriched/pdf/` (gitignored); recipes `just ocr build|run|test|test-slow`

## 2026-12-08: 21:30-23:30, storage setup and SONAR PDF download

- **Problem**: explore storage and data options, set up the private S3 bucket, inspect the SONAR dataset and prepare local storage for the PDFs
- **Dataset**: SONAR, 14,527 documents with an open PDF, downloading onto an external drive (~76 GB estimated)
- **Code**: private S3 bucket set up; external drive prepared as `$IFAGE_DATA_DIR`; download run with `just sonar download`

## 2026-12-09: 00:00-00:40, Patrinum source preparation: access channels and DLN filter

- **Problem**: find how to get the BCUL DLN monograph metadata and PDFs from Patrinum (TIND), and how to select only BCUL DLN books
- **Dataset**: Patrinum `BCULausanne` 278,048 records, of which Legal Deposit 276,630: DNLBooks 7,371, articles 267,833, periodicals 1,404, scores 22. OAI sets: `BCULausanne` 278,127, `Notices_bibliographiques` 14,810 (contains the DLN books, no articles). DLN book markers, constant on 4/4 live sampled records and absent from archive records: 983 $b "Dépôt légal numérique", 972 $a vdbcul, 040 $a "Books DLN" + "RNV vdbcul", 037 $a BOOK_B, 336 $a content type + "Natifs numériques". PDF in 856 4_ ($u, $9 file UUID, $s size in bytes); staff email alone in 856 0_ $f. Decision: harvest MARC over OAI `Notices_bibliographiques` and filter at parse time; PDFs later through the TIND API v1 with a token
- **Difficulties**: `/search`, `/rss` and record exports are disallowed in robots.txt (Crawl-Delay 5) and behind an AWS WAF (403); `/api/v1/search` needs a token; DNLBooks is a query-defined collection with no OAI set and no 980 field; OAI Identify asks harvesters to contact the admins, so the full harvest waits for BCUL's OK; PDF links return 403 without the key
- **Code**: `dataset/patrinum/` (`oai.py`, `marc.py`, `store.py`, `harvest.py`, `http_client.py`, `main.py`, README with filter and field mapping, 28 tests on synthetic MARCXML); tables `documents`, `raw_records`, `rejects`, `harvest_log`, `record_files`, `pdf_files` (sha256 key); recipes `just patrinum harvest|reparse|stats|test|db-push|db-pull` (private encrypted remote only); OCR made source-generic on `$IFAGE_DATA_DIR`: `just ocr run <source>` mounts it on `/data`, `sources.toml` paths are data-dir relative, `fetch = false` sources never download and run with `--network none`; Patrinum feeds OCR through an `ocr_documents` view keyed by PDF sha256 (`dataset/ocr/README.md`, 88 + 29 tests, offline container OCR of a synthetic 1-page scan: 0 → 22 chars in 3 s); `just ocr push <source>` uploads the enriched layer to the source's remote, `objects` keyed by data-dir path; SONAR `documents.pages` filled from the PDF page count when extent and MARC 300 give none (59 tests)

## 2026-12-09: SONAR PDF download and OCR run

- **Problem**: download every SONAR PDF and give each one a text layer before word + box extraction
- **Dataset**: SONAR, 14,527 PDFs downloaded onto the external drive (`$IFAGE_DATA_DIR/sonar.ch/pdf`), then OCR over the whole source (still in progress)
- **Difficulties**: a MuPDF crash during PDF analysis took down the whole OCR run; analysis now runs in a subprocess so a crash fails one document only
- **Metrics**: download of 14,527 PDFs: 1 h 21 min; OCR: about 10 h so far, not finished
- **Code**: `just sonar download`, `just ocr run sonar.ch`; commit "Analyse PDFs in a subprocess so a MuPDF crash fails one document, not the run"
