# DOAB

Open-access books from [biglam/doab-metadata-extraction](https://huggingface.co/datasets/biglam/doab-metadata-extraction)
(8,086 records, MARC21-derived labels). Open e-books, a second public source next to SONAR.

## What is harvested

- `harvest` reads only the metadata columns of the 20 parquet shards over HTTP, about 35 MB in total. The page
  images and page texts (~9 GB) are never downloaded. The full MARC record (JSON) goes to `raw_records`.
- `download` fetches the original PDFs from `url_pdf` (mostly OAPEN) into `$IFAGE_DATA_DIR/doab/pdf/<record_id>.pdf`.
  PDFs average ~9 MB, so `just doab download` takes a sample: at most 600 PDFs per language and 250 per publisher by
  default (`--per-language`, `--per-publisher`, 0 for no cap). French, German and Italian have fewer than the cap.
  By default only French, English, German and Italian are downloaded; `--languages all` lifts that.
  The publisher cap stops IntechOpen (~95% of the English CC BY titles, all one edited-volume template) from
  filling the sample. Both caps apply together and count PDFs already downloaded, so reruns top up the sample
  instead of growing it. Earlier failures are skipped; `--retry` only refetches them (HTTP 429, timeouts), ignoring the caps; add
  `--delay 2 --workers 2` when the server rate-limits, and `--timeout 20 --retries 1` to give up faster on a host
  that does not answer.

## Licences

Every record has its own licence. `download` keeps only `commercial = 1` (CC BY and CC BY-SA, about 73%)
unless `--any-license` is passed. NC licences forbid commercial use, and ND is left out because a model trained on
the text may count as a derivative. On one shard: 249 CC BY, 7 CC BY-SA, 149 NC variants.

## Labels

| Field  | Column                                                         |
| ------ | -------------------------------------------------------------- |
| Title  | `title` + `subtitle` (245 $a $b)                               |
| Author | `authors`, else `editors`, turned into natural order; raw 245 $c in `author_statement` |
| Date   | first 4-digit year of `publication_year`                       |

Language comes from MARC 008/35-37, else the dataset's `language` column. That column is the first 041, which is wrong
for multilingual books (61 of 8,086 records, 50 of them among the downloaded PDFs on 2026-12-14). `just doab reparse`
re-derives it from the stored MARC without re-harvesting.

Every view is keyed by `record_id`, and `pdf_files` keeps each PDF's sha256. `ocr_documents` goes through the shared
`pdf_documents` view, so two records pointing to the same PDF are OCRed once. `label_documents` lists every downloaded
record, and `split_metadata` exposes the sha256 so a new split keeps identical PDFs in the same group.

## Limits

- About 2% French; the language mix is mostly English, then German, Spanish and Italian.
- Only books: no brochures or theses.
