# dashboard

Cross-source pipeline dashboard on http://127.0.0.1:5001 (`just dashboard serve`). It reads every source in
`dataset/sources.toml`, opens each source DB read-only and only queries the tables shared by all sources, so a new
source shows up without code changes. The source selector filters every page ("All sources" sums them); on the browser pages it switches source, and
`/browse` opens the selected or first source.

| Page | Reads | Shows |
| --- | --- | --- |
| Overview (`/`) | `browse_documents`, label stats | per source: documents, years, kinds, languages, PDF status, labels found per field, links to browse it and to its label locations |
| OCR pipeline (`/pipeline`) | `<table>` from `sources.toml`, `ocr_runs`, `label_docs` | OCR status per source (pending = documents without a run), born-digital / mixed / scanned, pages OCRed, OCR hours, runs not yet checked for rotation, OCR failures with their error, locate status; rotated documents with pages and angles on `/pipeline/rotated` |
| Source browser (`/sources/<name>`) | `browse_documents`, `rejects`, `harvest_log`, `pdf_files`, `raw_records` | per source: filters (kind, language, organisation or publisher, years, PDF status, MARC and articles when the source has them), charts, field coverage, rejects, harvest log, a paginated list, and a detail page with the raw records and PDF files |
| Review (`/review`) | `exports`, `export_documents`, `browse_documents`, `label_documents`, `review_labels` | pick a source, export and split, filter it (kind, language, years, search, reviewed or not), open a document: its PDF embedded on the left (the layer the model reads, or the other one, with links to the pages it reads), the catalogue label and a form for what the PDF prints on the right; Save & next goes to the next unreviewed document of the filtered list |
| Label locations (`/labels`) | `label_*` views from `just export stats <source>`, `label_locations`; PDF toggle: model input (OCR when available), original, OCR, original of OCRed documents only | found rate per field, first match page, match closest to the end, vertical band, first N + last M coverage, heatmap of match box centres on a 10x10 page grid |

A source without a DB shows "no DB yet"; one without the stats views is listed with the command to create them.
Label stats take about 20 s per view on SONAR, so `just dashboard cache [source]` stores them for the 4 views in the
source DB (`dashboard_label_stats`, about 80 s for SONAR) and the page reads them in about 0.01 s. Run it after
`just export stats <source>` and before `just db-push <source>`: the stats travel inside the DB, so `just db-pull`
brings them too. Stored stats are ignored once `label_docs` changes (a new locate run); the page then computes them
live, keeps them in memory and says so.
With `$IFAGE_DATA_DIR` set, rotated documents link to their original and OCR PDFs, served locally only. For sources
with `fetch = true`, `/pdf/<source>/raw/<id>` downloads a missing PDF
once into the raw dir (this replaces SONAR's former `just sonar serve`). A DB without `browse_documents` gets a 409
asking for `just db-pull <source>`.

The review page is the only one that writes: it opens the source DB read-write to store `review_labels` (one row per
reviewed document: title, subtitle, authors, year, a `same` / `corrected` / `absent` status per field, note, export
and split it was picked from). These are hand-checked document labels, so they stay in the DB and never go into the
repo. `just db-push <source>` shares them; `just db-pull <source>` refuses to replace a local DB whose reviews are not
in the remote copy yet.
