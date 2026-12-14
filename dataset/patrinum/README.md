# patrinum

Harvests the BCUL digital legal deposit (DLN) monographs from [Patrinum](https://patrinum.ch) (TIND) into
`patrinum.db`. The DB is private: it lives only locally and in the encrypted bucket (`just patrinum db-push`).

## Channels

| Channel | Access | Use |
| ------- | ------ | --- |
| TIND API v1 `/api/v1/search?c=DNLBooks&format=xml` (`Authorization: Token …`) | API key | MARC metadata and labels of the 7,380 DNLBooks records |
| TIND API v1 `/api/v1/record/{recid}/files` | API key | file lists and PDFs (not implemented yet) |

`DNLBooks` is a query-defined TIND collection with no OAI set, so the harvest reads it from the API, which applies
the collection definition server side. `format=xml` returns 100 MARCXML records per page inside
`<response><total/><search_id/><collection/></response>`; the next page is requested with `search_id`, and `size`
is ignored. `just patrinum api-search <collection>` lists the ids of any collection (e.g. `Articles`, 267,833).

The earlier OAI-PMH harvest of `Notices_bibliographiques` filtered on 983 $b, 972 $a and 037 $a and wrongly
rejected 29 DNLBooks records, so it was dropped. `/search`, `/rss` and `/record/*/export` are disallowed in
`robots.txt` (`Crawl-Delay: 5`) and behind a WAF.

## Rate limit

`robots.txt` sets `Crawl-Delay: 5`. No API rate limit is documented yet (asked BCUL, see Next steps), so every
channel waits 5 s before each request:

| Code | Delay | On errors |
| ---- | ----- | --------- |
| `harvest` (`http_client.Fetcher`) | `--delay 5` before every request, retries included | retries 429 / 5xx and network errors with exponential backoff |
| `api-search`, `api-smoke` | fixed 5 s before each files and download request | none, one try per request |
| future files client | same 5 s default, configurable | must back off on 429 / 503 and honour `Retry-After` |

The harvest is 74 pages. Downloading 7,380 PDFs (one files call + one download each) takes ~20 h at 5 s per
request. Lower the delay only if BCUL allows it.

## Filter

Membership in `DNLBooks` decides what is harvested. A record is then kept unless it has no `856 4_ $u` PDF link
(`no_pdf` in `rejects`). A complete run (not `--max-pages`) prunes `documents`, `rejects` and `raw_records` rows
whose record left the collection.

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

Tables: `documents` (kept), `raw_records` (stripped MARCXML of every collection record, so `reparse` can change
the filter without re-harvesting), `rejects`, `harvest_log` (collection size, pages, finished time),
and `record_files` / `pdf_files` (keyed by sha256) for the API download step.

## Content types

The `record_type` is `BOOK_B` for every harvested record (monographs only).
The formal `content_type` taxonomy covers 11 categories:

| Content type | Count |
| --- | ---: |
| Brochures | 3,863 |
| E-books | 3,054 |
| Prospectus | 164 |
| Mémoires niveau bachelor | 126 |
| Mémoires niveau master | 55 |
| Mémoires de formation approfondie et/ou continue | 45 |
| Audio | 23 |
| Documents numérisés | 17 |
| Actes de congrès | 17 |
| Partitions | 5 |
| Revues | 1 |

These values come from MARC field 336 $a. There is no formal field for more specific labels such as "rapport d'activité" or "magazine"; those appear in individual titles when present.


## Usage

```sh
just patrinum harvest --max-pages 2   # smoke run, 200 records, no pruning
just patrinum harvest                 # 74 pages, needs PATRINUM_TOKEN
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
