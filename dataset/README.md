# dataset

Collects, cleans and versions the data used to train the models.

## Sources

- **Patrinum** – BCU digital legal deposit (DLN) monographs harvested from Patrinum (TIND). See [`patrinum/README.md`](patrinum/README.md) for channel details, content types, and harvest instructions.
- **DOAB** – open-access books from Hugging Face, public stand-in for the Patrinum e-books. See [`doab/README.md`](doab/README.md).
- **SONAR** – Swiss open-access repository, harvested in seeded slices per kind and article language. See [`sonar.ch/README.md`](sonar.ch/README.md).

## Source contract

Every source subproject is wired the same way, so a new one only writes its harvest and its views.

| Shared (`dataset/common/src/ifage_common`) | What it gives |
| --- | --- |
| `sourcedb` | the bookkeeping tables, identical in every DB and keyed by `id`: `raw_records`, `rejects`, `harvest_log`, `pdf_files` (`id`, `record_id`, sha256, pages, error), the `pdf_documents` view (one id per sha256), and `open_db` (refuses an old shape and asks for `just db-pull <source>`) |
| `download` + `cli` | the download engine: candidates from `download_candidates`, filters, per-column caps counting earlier runs, `--retry`, `--timeout`, `--retries`, files written atomically as `<raw_dir>/<id>.pdf`, reuse of files already on disk, progress with an errors column, top errors at the end |
| `http`, `progress` | the `Fetcher` (user agent, headers, delay, retries) and the rich progress bars (`NullProgress` for tests) |
| `browse` | the queries behind `just dashboard serve` → `/sources/<name>` and behind `stats` |

| A source provides | |
| --- | --- |
| `documents` | its own columns and key (`pid`, `record_id`, `recid`) |
| `download_candidates` | `id`, `record_id`, `pdf_url`, `sort_key`, plus the columns it filters or caps on |
| `ocr_documents`, `label_documents`, `split_metadata` | the shared OCR / export / training columns; `split_metadata` exposes `sha256` |
| `browse_documents` | `id, kind, kind_label, title, subtitle, authors, author_count, language, year, publisher, groups (JSON), pages, pdf_url, license, pdf_status, is_article, has_marc, sort_key` |

Every source module has the recipes `harvest`, `download`, `reparse`, `stats` and `test`. The root `Justfile` reads `dataset/sources.toml` for `just db-push <source>`, `just db-pull <source>`,
`just pdfs-push <source>` and `just stats <source>`. `just fetch <source> [download options]` downloads new PDFs,
OCRs every pending one, then locates the labels (`OCR_ARGS` / `LOCATE_ARGS` for `just ocr run` / `just export locate`),
so it can run unattended and be restarted; `just export stats <source>` then reports the found rates.

