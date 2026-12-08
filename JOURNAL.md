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
