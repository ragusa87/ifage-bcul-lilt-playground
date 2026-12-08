# SONAR source documentation

SONAR (sonar.ch) is the Swiss national open-access repository. We harvest its REST API as public
pre-training data whose layout resembles the BCUL DLN monographs.

Coverage numbers below come from the full harvest in `sonar.db` (2026-12-08, 14,527 documents). The dashboard overview shows
the same table, recomputed for any filter.

## Two raw records per document

- **SONAR REST JSON** (`/api/documents/?document_type=…`, `hits.hits[].metadata`): every document has one.
  It provides the PDF link and the document kind. Stored in `raw_records` with `source = 'sonar_json'`.
- **swisscovery MARCXML** (SRU, joined by `identifiedBy[source=swisscovery]`): only some documents have one.
  URL: `https://swisscovery.slsp.ch/view/sru/41SLSP_NETWORK?version=1.2&operation=searchRetrieve&recordSchema=marcxml&query=alma.mms_id=<id>`.
  The inner MARC21 `<record>` (namespace `http://www.loc.gov/MARC21/slim`) is stored with `source = 'swisscovery_marcxml'`.
  When MARC exists, it is the preferred label source because it matches the BCUL MARC labels.

MARC records per kind (documents with a swisscovery id / with MARC stored): doctoral thesis 257/257 of 1,508,
book 29/29 of 283, master thesis 23/23 of 1,254, book part 5/5 of 1,299, habilitation thesis 4/4 of 6, thesis 3/2 of 144,
conference paper 2/2 of 583, journal article 1/1 of 1,417; bachelor thesis, report, preprint and the other kinds 0.
Overall 323 of 14,527 documents (2.2%) have MARC; one MMS id was not found in swisscovery.

## Harvest scope

- Every non-article type in every language, one query slice per `document_type` (each slice stays under the API's
  10,000-result cap).
- Articles (`coar:c_6501`) are sampled: 1,000 French, 300 German, 200 Italian, from seeded random pages (`--seed 42`).
- Only documents with a non-restricted, non-external PDF are kept. Skipped documents are counted per slice in
  `harvest_log.skipped` (`no_file`, `not_pdf`, `external`, `restricted`, plus `page_error` for failed page fetches).

Full harvest of 2026-12-08: 14,527 documents kept (13,110 non-articles, 1,417 articles: 993 fre, 300 ger, 124 ita;
French articles are exhausted at 993, Italian at 124). Skipped: 785 `no_file`, 763 `external`, 49 `not_pdf`, 33 `restricted`.
Kept per kind: bachelor thesis 6,057 · doctoral thesis 1,508 · journal article 1,417 · book part 1,299 · master thesis 1,254 ·
conference paper 583 · research report 571 · preprint 515 · coar:c_998f 315 · book 283 · other 176 · thesis 144 ·
book review 102 · journal 54 · advanced_studies_thesis 42 · coar:R60J-J5BD 42 · conference object 31 · 15 smaller kinds 134.
Languages (first code): fre 8,933 · eng 2,928 · ger 2,120 · ita 432 · none 65 · spa 34 · others 15.

## SONAR JSON fields used

| Field | Use | Rule | Coverage |
| --- | --- | --- | --- |
| `pid` | document id, S3 key | as is | 100% |
| `documentType` | kind (COAR) | code + label dict; unknown codes keep the code as label | 100% |
| `title[0].mainTitle[0].value` + `subtitle` | title label (fallback) | stored as `title` and `subtitle`; join with " : " | title 100.0%, subtitle 45.4% |
| `contribution[role=cre].agent.preferred_name` | author label (fallback) | "Last, First" → natural order; falls back to `role=edt` when no creator | 99.5% |
| `provisionActivity[0].startDate` | date label (fallback) | first 4 digits = year | 99.6% |
| `provisionActivity[0].statement[bf:Agent / bf:Place]` | publisher, place | `label[0].value` | publisher 25.9%, place 28.2% |
| `series[].name` + `number` | series, series number | first series with a name; number kept as printed (e.g. `n° 30`). Not a periodical issue: those live in `partOf[].numbering*` | series 4.4% (635), number 3.6% (530) |
| `language[].value` | language | ISO 639-2; first one in `language`, all in `languages` | 99.6% |
| `extent` | page count | regex `(\d+)` followed by `pages`, `p.`, `S.`, `Seiten`, `pagine`, `f.`, `Bl.`; largest match. MARC 300 $a fills gaps, then the PDF page count | extent 60.5%, pages 47.3% |
| `_files[type=file]` | PDF | keep only `.pdf`, non-restricted, non-external; `links.download`, `thumbnail` (relative to https://sonar.ch) | 100% of kept |
| `identifiedBy[source=swisscovery].value` | MARC join | MMS id | 2.2% (324) |
| `organisation[].code` | contributing institution | as is | 100% |
| `usageAndAccessPolicy.license` | licence | as is | 16.7% (other than "License undefined") |

## MARC fields used

Coverage over the 323 harvested MARC records.

| Field | Meaning | Coverage | Use | Rule |
| --- | --- | --- | --- | --- |
| 245 $a $b | title, subtitle | $b 72.1% | title label | $a + " : " + $b, strip ISBD punctuation and `<<…>>` sorting marks |
| 245 $c | author as printed | (sample 7/7) | author label | strip "edited by", "sous la direction de", religious-order suffixes (O.P.…) |
| 100 $a | main author, inverted | 94.1% | author fallback | invert to natural order |
| 700 $a | co-authors, editors | 8.7% | author fallback for edited works | same |
| 264 ind2=1 $c | publication date (RDA) | 264 98.1% | date label | strip `[]`; ignore ind2=4 (©) |
| 264 ind2=1 $a $b | place, publisher | (sample 6/7, $b 3/7) | extra | `[éditeur non identifié]` → empty |
| 260 $c | publication date (pre-RDA) | 0.0% | date fallback | kept for older records |
| 008 pos 7-10 | date 1 | (sample 7/7) | date fallback, cross-check | 4 digits |
| 008 pos 35-37 | language | (sample 7/7) | language | preferred over 041 (4.3%) |
| 300 $a | extent | 97.5% | page count | same regex as `extent` |
| 502 | dissertation note | (sample 4/7) | kind check | — |
| 490 $a $v / 830 $a $v | series, series number | not measured | not parsed yet | candidate source for BCUL series |
| 773 | host item | book part only | date/publisher for book parts | — |

Rows marked "sample" come from the 7-record sample of 2026-12-08; the others are measured on `sonar.db`.

### Dropped

9XX local fields (900, 903, 910, 949: cataloguer signatures and internal codes), 852 holdings, 856 $f.

## Label priority

title: MARC 245 → JSON title · author: 245 $c → 100 → 700 → JSON cre · date: 264 ind2=1 → 260 → 008 → JSON startDate.

Label columns from MARC come in a later step as separate `label_*` columns, so they never overwrite the parsed SONAR values.

## SQLite schema (`sonar.db`)

```sql
CREATE TABLE documents (
  pid            TEXT PRIMARY KEY,          -- SONAR pid, also the S3 id
  kind           TEXT NOT NULL,             -- COAR code, e.g. coar:c_db06
  kind_label     TEXT NOT NULL,             -- e.g. doctoral thesis
  is_article     INTEGER NOT NULL,          -- 1 for coar:c_6501 (sampled subset)
  title          TEXT,
  subtitle       TEXT,
  authors        TEXT,                      -- JSON list, natural order
  author_count   INTEGER,
  language       TEXT,                      -- first ISO 639-2 code
  languages      TEXT,                      -- JSON list
  year           INTEGER,
  date_raw       TEXT,
  publisher      TEXT,
  place          TEXT,
  series         TEXT,                      -- first series name
  series_number  TEXT,                      -- as printed, e.g. n° 30
  extent         TEXT,
  pages          INTEGER,                   -- parsed from extent / MARC 300, else PDF page count
  organisations  TEXT,                      -- JSON list of codes
  license        TEXT,
  pdf_key        TEXT NOT NULL,             -- file name in SONAR
  pdf_url        TEXT NOT NULL,             -- https://sonar.ch/documents/<pid>/files/<key>
  thumbnail_url  TEXT,
  swisscovery_id TEXT,                      -- MMS id from SONAR, NULL when none; MARC presence = raw_records row
  harvested_at   TEXT NOT NULL
);
CREATE TABLE pdf_files (                    -- filled by `just sonar download`
  pid           TEXT PRIMARY KEY REFERENCES documents(pid),
  size          INTEGER,                    -- bytes
  sha256        TEXT,
  pages         INTEGER,                    -- PyMuPDF page count of the PDF itself
  error         TEXT,                       -- e.g. HTTP 404, not a PDF; retried on the next run
  downloaded_at TEXT NOT NULL
);
CREATE TABLE raw_records (
  pid        TEXT NOT NULL REFERENCES documents(pid),
  source     TEXT NOT NULL CHECK (source IN ('sonar_json', 'swisscovery_marcxml')),
  payload    TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  PRIMARY KEY (pid, source)
);
CREATE TABLE harvest_log (
  slice       TEXT PRIMARY KEY,             -- e.g. kind=coar:c_db06 or article lang=fre
  query       TEXT NOT NULL,
  total       INTEGER NOT NULL,             -- hits reported by the API
  kept        INTEGER NOT NULL,
  skipped     TEXT NOT NULL,                -- JSON {reason: count}: no_file, restricted, external, not_pdf
  finished_at TEXT
);
CREATE INDEX documents_kind ON documents(kind);
CREATE INDEX documents_language ON documents(language);
CREATE INDEX documents_year ON documents(year);
```

- `documents` is the parsed, queryable view. `raw_records` is the source of truth: `just sonar reparse` rebuilds `documents` from it.
- `harvest_log` also has a `swisscovery` row: `total` = MMS ids looked up, `kept` = MARC records stored, `skipped` = `not_found` / `error`.
- `pdf_url` and `thumbnail_url` are percent-encoded. PDFs are not harvested: the dashboard fetches one on demand into `pdfs/<pid>.pdf`.
- The later S3 step adds an `objects` table (`source, id, layer, kind, key, sha256, size, generator, uploaded_at`). Then this DB is the local manifest.
