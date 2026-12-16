# export

Finds where each label (title, author, year) is printed in a source's PDFs, measures it, and will export words,
boxes (0-1000) and BIO tags for LiLT once the page window is chosen.

## Sources

Sources come from `dataset/sources.toml`, the same file as OCR. Locate uses every entry with a `labels_table`: a table or view in the source DB with `id`,
`kind`, `language`, `title`, `subtitle`, `authors` (JSON array) and `year`, keyed like the OCR ids. SONAR and DOAB
both expose it as the `label_documents` view. Results land in the source's own DB.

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

## Training export: split, build, push

An export is a named list of documents in the source DB, each assigned to `train`, `val` or `test`. Its model input is
one Parquet file per document; the doc-level labels (title, subtitle, authors, year) are never written to those files
and stay in the DB, where training reads them only to score predictions.

1. `just export split sonar s1 [--strategy group|random --ratios 0.8,0.1,0.1 --test-cap 0.05 --seed 42 --jobs 8
   --limit 50]` picks the best layer of every usable document (OCR PDF when OCR is done, else the original;
   blacklisted and PDF-less documents left out), groups them and writes `exports` + `export_documents`.
2. `just export build sonar s1 [--jobs 8 --retry-failed]` writes the pending documents' files; resumable.
3. `just export push sonar s1 [--dry-run]` uploads the built files, then `just db-push sonar` publishes the split.

Grouping (`split.py`, `--strategy group`), so near-identical documents never sit on both sides of the split:

- Same work: normalised title + first author; editions and versions of one work share a group.
- Same layout: the first page's word boxes on a 16×16 occupancy grid plus the page aspect ratio, clustered with
  HDBSCAN (`--min-cluster-size 10`). Refined by the `split_metadata` view (`institution`, `series`) and the original
  PDF's creator/producer with versions stripped (`pdftex`, `microsoft word`). Documents in no cluster and without any
  of these stay alone.
- Groups are then assigned whole: pinned documents pull their group into `test`; groups larger than `--test-cap` of
  the test size go to `train`; the rest are split with `StratifiedGroupKFold` (20 folds) on the publication decade.
- `--strategy random` splits per document with the same ratios: training on both and comparing test scores measures
  how much the grouping removes leakage.

`just export pin sonar <id>... [--note hand-checked | --file ids.txt | --remove]` fills `test_pins`: those documents
and their groups always land in `test` of later exports (meant for the ~200 hand-checked documents).

Model-input files: `$IFAGE_DATA_DIR/<source dir>/model-input/<input_version>/<id>.parquet`, on the remote under the
same path. `input_version` (`p5-3-t512-s128-<hash>`) is derived from the page window, tokenizer, max length, stride and tagging rule,
so exports with the same parameters (a `group` and a `random` split) share files and `build` reuses them. One row per
page of the window: `id, layer, page, page_count, width, height`, word level `words`, `bboxes` (0-1000), `tags` (BIO),
and `windows`, the page tokenized with the LiLT tokenizer (`nielsr/lilt-xlm-roberta-base`, 512 tokens, stride 128):
`input_ids`, `bbox` per token (sub-tokens inherit the word box, special tokens `[0,0,0,0]`), `labels` (tag id on a
word's first sub-token, `-100` elsewhere) and `word_ids` (`-1` for special tokens). Tags `O, B-/I-TITLE, B-/I-AUTHOR,
B-/I-DATE` follow the export's tagging rule (`tagging` in `exports.params`, `bio.select`), title over author over date
on overlaps; a label that is not printed leaves its words `O`:

- `first-body` (default since `s3`): per field and target (`title`, `author:1:inverted`, `year`, ...) only the first
  match in page order whose box is outside the top and bottom 10% of the page (`y1 < 100` or `y0 > 900`) is tagged;
  running headers, footers, later copies and bibliography years stay `O`. A value printed only in a header stays
  untagged.
- `all` (exports without `tagging`, i.e. `s2` and `d1`): every match of `locate` is tagged.

The schema metadata (`ifage` key) keeps the window, tokenizer, thresholds, tagging rule, label list and git commit; new
exports also store the git commit in `exports.params`.

Tables: `exports` (name, input version, strategy, params, seed, built/uploaded time), `export_documents` (split,
group, layout cluster, pinned, layer, build status, file, sha256, pages, windows, uploaded time), `test_pins`.

Exports on the data drive (seed 42, group split, ratios 0.8/0.1/0.1, test cap 0.05, pages 5 + 3, 512 tokens, stride 128):

| Export | Source | Tagging | `input_version` | Use |
| --- | --- | --- | --- | --- |
| `s2` | SONAR | `all` | `p5-3-t512-s128-f3bf36` | stage 1 runs, kept for re-evaluation |
| `d1` | DOAB | `all` | `p5-3-t512-s128-f3bf36` | outside test set of stage 1 |
| `s3` | SONAR | `first-body` | `p5-3-t512-s128-96219f` | training from now on |
| `d2` | DOAB | `first-body` | `p5-3-t512-s128-96219f` | outside test set |
| `d3` | DOAB | `first-body` | `p5-3-t512-s128-96219f` | stage 2 fine-tuning: ratios 0.5/0.1/0.4, test cap 0.1 (train 435 / val 28 / test 118) |

`first-body` against `all` on the same SONAR documents: 1.33 tagged windows per document instead of 5.08, 88.8% all-`O`
windows instead of 57.3%. `s3` regrouped the documents (10,084 train groups instead of 10,113), so 4,242 of its 14,483
documents sit in another split than in `s2`; `d2` has exactly the split of `d1`.
