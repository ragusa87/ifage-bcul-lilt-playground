# patrinum

Harvests the BCUL digital legal deposit (DLN) monographs from [Patrinum](https://patrinum.ch) (TIND) into
`patrinum.db`. The DB is private: it lives only locally and in the encrypted bucket (`just patrinum db-push`).

## Channels

| Channel | Access | Use |
| ------- | ------ | --- |
| OAI-PMH `/oai2d`, set `Notices_bibliographiques` (14,810 records) | public | MARC metadata and labels, filtered at parse time |
| TIND API v1 (`Authorization: Token …`), collection `DNLBooks` (7,371 records) | API key | file lists and PDFs (not implemented yet) |

`/search`, `/rss` and `/record/*/export` are disallowed in `robots.txt` (`Crawl-Delay: 5`) and behind a WAF.
There is no `DNLBooks` OAI set and the records carry no `980`: `DNLBooks` is a query-defined TIND collection.
`BCULausanne` (278k records) is 97% articles, so the harvest uses `Notices_bibliographiques`.

## Rate limit

`robots.txt` sets `Crawl-Delay: 5`. No API rate limit is documented yet (asked BCUL, see Next steps), so every
channel waits 5 s before each request:

| Code | Delay | On errors |
| ---- | ----- | --------- |
| `harvest` (`http_client.Fetcher`) | `--delay 5` before every request, retries included | retries 429 / 5xx and network errors with exponential backoff |
| `api-smoke` (`api_smoke.py`) | fixed 5 s before each files and download request | none, one try per request |
| future API client | same 5 s default, configurable | must back off on 429 / 503 and honour `Retry-After` |

At 5 s per request, the ~149-page OAI harvest takes ~12 min, and downloading 7,371 PDFs (one files call + one
download each) takes ~20 h. Lower the delay only if BCUL allows it.

## DLN filter

A record is kept when all hold, otherwise it goes to `rejects` with the first failing reason:

| Reason | Check |
| ------ | ----- |
| `not_dln` | `983 $b` = `Dépôt légal numérique` |
| `not_bcul` | `972 $a` = `vdbcul` |
| `not_book` | `037 $a` starts with `BOOK` (`BOOK_B`); periodicals expected to fail here |
| `no_pdf` | a `856 4_ $u` link |
| `deleted` | OAI header `status="deleted"` |

Staff emails (`856 $f`, which sits alone in `856 0_`, and `951`) are stripped before anything is stored.

## Fields

| Column | MARC |
| ------ | ---- |
| `title`, `subtitle`, `author_statement` | 245 $a, $b, $c |
| `authors` | 100 $a + 700 $a (inverted) |
| `date_raw`, `publisher`, `place` | 260 $c/$b/$a, fallback 264 (ind2 1) |
| `year`, `year_source` | first year in `date_raw` (`imprint`), fallback 008/07-10 (`008`) |
| `language` | 041 $a, fallback 008/35-37 |
| `record_type` | 037 $a |
| `content_type`, `born_digital` | 336 $a (`Natifs numériques` → born-digital) |
| `extent`, `pages` | 300 $a |
| `series`, `series_number` | 490 $a, $v |
| `isbn` | 020 $a |
| `pdf_url`, `file_uuid`, `size_hint`, `pdf_count` | 856 4_ $u, $9, $s (bytes) |

Tables: `documents` (kept), `raw_records` (stripped MARCXML of every live record, so `reparse` can change the
filter without re-harvesting), `rejects`, `harvest_log` (resumption token, so an interrupted harvest resumes),
and `record_files` / `pdf_files` (keyed by sha256) for the API download step.

## Usage

```sh
just patrinum harvest --max-pages 2   # smoke run, 200 records
just patrinum harvest                 # ~149 pages, ~12 min at 5 s per request
just patrinum stats
just patrinum test
just patrinum api-smoke 3          # token check: 3 PDFs, prints no content
```

## Next steps

1. **Ask BCUL before harvesting.** OAI `Identify` says "contact the site administrators for metadata harvesting
   policy". Get an OK for the `Notices_bibliographiques` run (~149 requests at 5 s), and in the same message ask for:
   - the API token, scoped to read `DNLBooks` records and their restricted files;
   - how `/api/v1/search` paginates and whether it caps results;
   - the file download URL (a `url` field in `/api/v1/record/{recid}/files`, or `/files/{name}/download`);
   - the checksum algorithm in the files JSON (TIND usually sends `md5:…`);
   - any rate limit;
   - whether `037 $a` separates monographs (`BOOK_B`) from periodicals, and which other values exist.
2. **Smoke run**: `just patrinum harvest --max-pages 2`, then `just patrinum stats`. Check that nothing crashes
   on real records, and look at reject reasons and coverage (counts only, never record content).
3. **Full harvest**: `just patrinum harvest`, then `just patrinum stats`. Expect `documents` close to 7,371
   (DNLBooks). Periodicals should land in `not_book`. Investigate any large gap by reason, adjust `marc.py`,
   then `just patrinum reparse`. Sum `size_hint` to size the PDF download and the external drive.
   Push the DB with `just patrinum db-push`.
4. **API client** (once the token arrives): `PATRINUM_TOKEN` in `.env` and `.env.example`, sent as
   `Authorization: Token …`.
   - `ids`: page `/api/v1/search?c=DNLBooks` and diff the id list against `documents`. Records missing on
     either side become a reject reason or a filter fix.
   - `files`: `/api/v1/record/{recid}/files` into `record_files` (name, format, checksum, size) and the raw JSON
     into `raw_records` (`tind_files_json`). Note records with several PDFs.
   - `download`: PDFs into `$IFAGE_DATA_DIR/patrinum/pdf/<sha256>.pdf`, verify the TIND checksum, record pages
     in `pdf_files`. Reuse the SONAR `download.py` pattern (workers, `.part` files, resumable).
   - `pdfs-push`: rclone to `ifage_private:patrinum/pdf` only.
5. **OCR**: ready. `just ocr run patrinum` reads the `ocr_documents` view (ids are PDF hashes) from
   `$IFAGE_DATA_DIR/patrinum/pdf`, offline (`--network none`). Compare the ~20% expected scans with
   `born_digital = 0` against the OCR classifier.
6. **Labels and test set**: build title/author/date labels from `documents` (see the MARC → labels table in
   `AGENTS.md`), measure where the title and year first appear in the PDFs, and pick the ~200 hand-checked
   test documents (`just export pin patrinum --file ids.txt --note hand-checked`), then
   `just export split patrinum <name>`. The `split_metadata` view has no `institution` (DLN books have no
   institution field), so grouping relies on duplicates, layout clusters, publisher series and the PDF producer.
