# sonar.ch

Public stand-in for the Patrinum monographs: theses, books and a sample of articles from
[SONAR](https://sonar.ch), with their swisscovery MARCXML when SONAR links one.

## Harvest

`just sonar harvest` splits the SONAR API into **slices**, one per document kind plus one per article language. Each
slice has its own total, an optional quota (articles: `--articles-fr 1000 --articles-de 300 --articles-it 200`) and a
page order shuffled with the seed, so the article sample is balanced and reproducible. `--limit N` spreads N documents
over the slices for a smoke run. Each slice is logged in `harvest_log` and skipped next time once it finished without
page errors and its API total is unchanged (`--refresh` forces it). Records SONAR cannot use (restricted, no file) go
to `rejects`. A last pass fetches the swisscovery MARCXML of every document that has an MMS id.

## Recipes

| Recipe | Does |
| --- | --- |
| `just sonar harvest` | slices + swisscovery MARC into `sonar.db` |
| `just sonar download --per-kind 20` | PDFs into `$IFAGE_DATA_DIR/sonar.ch/pdf/<pid>.pdf` (shared engine, `--retry` for failures) |
| `just sonar reparse` | rebuild `documents` from `raw_records` |
| `just sonar stats` | counts, rejects, downloads, swisscovery MARC tag coverage |
| `just sonar migrate` | port an older `sonar.db` to the shared schema (writes `sonar-pre-migrate.db` first) |
| `just dashboard serve` → `/sources/sonar` | browse and filter the documents, view or fetch their PDFs |
| `just db-push sonar`, `just pdfs-push sonar` | publish the DB and PDFs to the public bucket |

`ocr_documents` keeps one id per PDF sha256: 55 SONAR records share their PDF with another record, so they are OCRed
once. `label_documents` still lists every record, and `split_metadata` exposes the sha256 so new splits keep
identical PDFs together. Field mapping: [FIELDS.md](FIELDS.md).
