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
```
