# export

Finds where each label (title, author, year) is printed in a source's PDFs, measures it, and will export words,
boxes (0-1000) and BIO tags for LiLT once the page window is chosen.

## Sources

Sources come from `dataset/sources.toml`, the same file as OCR (`dataset/ocr/sources.toml` is a copy kept until the
running OCR finishes). Locate uses every entry with a `labels_table`: a table or view in the source DB with `id`,
`kind`, `language`, `title`, `subtitle`, `authors` (JSON array) and `year`, keyed like the OCR ids. SONAR and Patrinum
both expose it as the `label_documents` view (Patrinum by PDF sha256). Results land in the source's own DB, so
Patrinum labels and locations never leave the private DB.

## locate

`just export locate sonar [--limit N --jobs 8 --force]` searches the whole PDF of every document whose text layer is
ready: the enriched PDF when OCR ran (`ocr_runs.status = 'done'`), the raw PDF when it was skipped as born-digital.
Documents with OCR pending or failed are recorded as `skipped` and retried on the next run. Located documents are
not redone unless `--force`. One spawned process per worker; a PDF that crashes MuPDF fails alone.

Targets per document:

| Field | Targets | Rule |
| --- | --- | --- |
| title | `title+subtitle`, `title`, `subtitle` | fuzzy, `fuzz.ratio` ≥ 90 on normalised text snapped to word boundaries |
| author | `author:<i>` and `author:<i>:inverted` ("Last First") | same, threshold 90, names under 4 normalised chars skipped |
| date | `year` | exact year in a word (`2019`, `©2019`, `2018-2019`), extended back over a month name and a day |

Normalisation (`ifage_common.normalize`): NFKD, accents dropped, casefold, only `[a-z0-9]` kept, so case,
punctuation, ligatures and hyphenated line breaks do not matter. Every match is stored, not only the best one.

## Tables and views (source DB)

- `label_docs`: one row per document (`located` / `skipped` / `failed`, reason, page count, PDF layer, params).
- `label_locations`: one row per match: field, target, page, `page_from_end` (1 = last page), box `x0..y1` in
  0-1000, score, word span. No text is stored.
- Views, refreshed by `just export stats sonar`: `label_first` (first match per document and field),
  `label_found` (found rate by field, layer, kind, language), `label_first_page`, `label_last_page`,
  `label_window` (share of found labels inside "first N + last M pages"; `all` = every found field covered),
  `label_first_position` (top / middle / bottom third), `label_match_counts`.

A label that is not found stays in the data: its words will be tagged `O`, so the model learns not to output a
field that is not printed.
