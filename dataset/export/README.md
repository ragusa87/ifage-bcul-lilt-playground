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

## build and push (training export)

`just export build sonar [--jobs 8 --name N --limit 50]` writes one Parquet file,
`$IFAGE_DATA_DIR/<source dir>/export/<name>/pages.parquet` (default name `<date>-p<first>-<last>`):

- Pages: `ifage_common.window` (`IFAGE_FIRST_PAGES` first + `IFAGE_LAST_PAGES` last) of the best PDF: the OCR PDF
  when OCR is done, else the original. Blacklisted documents and documents without a PDF are skipped.
- One row per page, in document id order: `source, id, layer, kind, language, title, subtitle, authors, year,
  page, page_count, width, height`, word level `words`, `bboxes` (0-1000), `tags` (BIO), and `windows`, the page
  tokenized with the LiLT tokenizer (`nielsr/lilt-xlm-roberta-base`, 512 tokens, stride 128):
  `input_ids`, `bbox` per token (sub-tokens inherit the word box, special tokens `[0,0,0,0]`), `labels`
  (tag id on a word's first sub-token, `-100` elsewhere) and `word_ids` (`-1` for special tokens).
- Tags `O, B-/I-TITLE, B-/I-AUTHOR, B-/I-DATE`: every match of `locate`'s rules on the exported pages, title over
  author over date on overlaps. A label that is not printed leaves its words `O`. No train/val split yet.
- The Parquet schema metadata (`ifage` key) and the `exports` table in the source DB keep the parameters (window,
  tokenizer, thresholds, label list, git commit), counts, size and sha256.

`just export push sonar <name>` copies the file to the source's `remote` from `dataset/sources.toml`
(`<remote>/<source dir>/export/<name>/`) and sets `exports.uploaded_at`.
