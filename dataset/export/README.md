# export

Finds where each label (title, author, year) is printed in a source's PDFs, measures it, and will export words,
boxes (0-1000) and BIO tags for LiLT once the page window is chosen.

## Sources

Sources come from `dataset/sources.toml`, the same file as OCR. Locate uses every entry with a `labels_table`: a table or view in the source DB with `id`,
`kind`, `language`, `title`, `subtitle`, `authors` (JSON array) and `year`, keyed like the OCR ids. SONAR and Patrinum
both expose it as the `label_documents` view (Patrinum by PDF sha256). Results land in the source's own DB, so
Patrinum labels and locations never leave the private DB.

## locate

`just export locate sonar [--limit N --jobs 8 --force]` searches the whole PDF of every document on each layer:
`raw` (the original PDF) always, and `enriched` (the OCR output) when OCR ran (`ocr_runs.status = 'done'`), so the
two can be compared on the same documents. Born-digital documents skipped by OCR only have `raw`. A layer whose PDF is
missing, or whose OCR is pending or failed, is recorded as `skipped` and retried on the next run; blacklisted
documents are skipped on `raw` with reason `blacklisted:<reason>`. Located layers are not redone unless `--force`. One spawned process per worker; a PDF that crashes MuPDF fails alone.

Targets per document:

| Field | Targets | Rule |
| --- | --- | --- |
| title | `title+subtitle`, `title`, `subtitle` | fuzzy, `fuzz.ratio` ≥ 90 on normalised text snapped to word boundaries |
| author | `author:<i>` and `author:<i>:inverted` ("Last First") | same, threshold 90, names under 4 normalised chars skipped |
| date | `year` | exact year in a word (`2019`, `©2019`, `2018-2019`), extended back over a month name and a day; or a numeric date with the two-digit year (`22/9/95`, `22.09.95`) whose day and month are valid |

Normalisation (`ifage_common.normalize`): NFKD, accents dropped, casefold, only `[a-z0-9]` kept, so case,
punctuation, ligatures and hyphenated line breaks do not matter. Every match is stored, not only the best one.

## Tables and views (source DB)

- `label_docs`: one row per document and layer (`raw` / `enriched`), keyed by (source, id, layer): `located` /
  `skipped` / `failed`, reason, page count, params. Older single-layer tables are migrated on connect.
- `label_locations`: one row per match: layer, field, target, page, `page_from_end` (1 = last page), box `x0..y1` in
  0-1000, score, word span. No text is stored.
- Views, refreshed by `just export stats sonar`, keep `layer` plus `has_ocr` (the document also has a located OCR
  layer) and `best` (the layer the model would read: OCR when present, else raw). `just export stats` reports on
  `best` except for its per-layer table. `label_first` (first match per document, layer and field),
  `label_found` (found rate by field, layer, kind, language), `label_first_page`, `label_last_page`,
  `label_window` (share of found labels inside "first N + last M pages"; `all` = every found field covered),
  `label_first_position` (top / middle / bottom third), `label_match_counts`.

A label that is not found stays in the data: its words will be tagged `O`, so the model learns not to output a
field that is not printed.
