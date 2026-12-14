# DOAB

Open-access books from [biglam/doab-metadata-extraction](https://huggingface.co/datasets/biglam/doab-metadata-extraction)
(8,086 records, MARC21-derived labels). Public stand-in for the Patrinum e-books.

## What is harvested

- `harvest` reads only the metadata columns of the 20 parquet shards over HTTP, about 35 MB in total. The page
  images and page texts (~9 GB) are never downloaded. The full MARC record (JSON) goes to `raw_records`.
- `download` fetches the original PDFs from `url_pdf` (mostly OAPEN) into `$IFAGE_DATA_DIR/doab/pdf/<sha256>.pdf`.
  PDFs average ~9 MB, so take a sample: `just doab download --per-language 300 --limit 1500` is about 13 GB.
  `--per-language` counts PDFs already downloaded, so reruns top up the sample instead of growing it.

## Licences

Every record has its own licence. `download` keeps only `commercial = 1` (CC BY, CC BY-SA, CC BY-ND, about 70%)
unless `--any-license` is passed. On one shard: 249 CC BY, 7 CC BY-SA, 149 NC variants.

## Labels

| Field  | Column                                                         |
| ------ | -------------------------------------------------------------- |
| Title  | `title` + `subtitle` (245 $a $b)                               |
| Author | `authors`, else `editors`, turned into natural order; raw 245 $c in `author_statement` |
| Date   | first 4-digit year of `publication_year`                       |

`label_documents`, `ocr_documents` and `split_metadata` are keyed by PDF sha256, like Patrinum. Two records that
point to the same PDF collapse to one document.

## Limits

- About 2% French; the language mix is mostly English, then German, Spanish and Italian.
- Only books: no brochures or theses.
