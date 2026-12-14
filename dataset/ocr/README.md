# ocr

Gives every PDF of a source a text layer with OCRmyPDF (tesseract, `fra+deu+ita+eng`) inside the `bcul-ocr`
image. Results are recorded in the source DB (`ocr_runs`, `objects`).

## Storage

`just ocr run` mounts the repo `dataset/` on `/repo/dataset` (source DBs) and `$IFAGE_DATA_DIR` on `/data`
(PDFs). `dataset/sources.toml` paths (shared with `dataset/export` and `dataset/dashboard`):

| Key | Relative to | SONAR | Patrinum |
| --- | ----------- | ----- | -------- |
| `db` | repo root | `dataset/sonar.ch/sonar.db` | `dataset/patrinum/patrinum.db` |
| `raw_dir` | `$IFAGE_DATA_DIR` | `sonar.ch/pdf/<pid>.pdf` | `patrinum/pdf/<recid>-<n>.pdf` |
| `enriched_dir` | `$IFAGE_DATA_DIR` | `sonar.ch/enriched/pdf/` | `patrinum/enriched/pdf/` |
| `fetch` | | `true` | `false` |

`private = true` (the default when the key is missing) also forces `--network none`. `fetch = false` marks a source
whose PDFs are never downloaded: a missing raw PDF fails the document instead of being downloaded, and the
container runs with `--network none`. Every source reads its `ocr_documents` view: downloaded PDFs, one id per sha256,
joined to their record. A new document therefore needs `just <source> download` before OCR.

## Adding a source

Any source works without code changes: add a `[name]` entry to `dataset/sources.toml`. The source must provide a table or
view with the four configured columns (id, PDF URL, language, kind) and keep its PDFs at
`$IFAGE_DATA_DIR/<raw_dir>/<id>.pdf`, which the shared download engine does (see `dataset/README.md`). Set
`fetch = false` for private sources.

## Usage

```sh
just ocr build
just ocr run sonar --language fre --limit 20 --dry-run
just ocr run sonar --language fre --limit 20 --jobs 2
just ocr run patrinum --dry-run
just ocr rotations sonar
just ocr test        # host, no Docker
just ocr test-slow   # inside the image, offline
```

Options: `--id`/`--ids-file`, `--language`, `--kind`, `--limit`, `--only needs-ocr|all`, `--mode skip|redo|force`,
`--lang`, `--jobs`, `--min-free-mem`, `--optimize 0-3`, `--force`, `--retry-failed`, `--dry-run`. Done, skipped and failed documents
are not redone on later runs; `--retry-failed` redoes the failed ones, `--force` redoes everything selected.

`just ocr blacklist <source> --failed [--dry-run]` adds every failed document to the source's `blacklist` table
(`source`, `id`, `reason`, `detail`, `added_at`); `--id X --reason R` adds single documents and `--id X --remove` takes them off. The reason defaults to
the ocrmypdf exit code: 4 `ocr_output_invalid` (broken streams in the input PDF), 15 `ocr_worker_crashed`. Blacklisted
documents are never selected again, even with `--force` or `--retry-failed`, and locate records them as
`skipped` with reason `blacklisted:<reason>`.

Non-born-digital documents run with `--rotate-pages --deskew`. Each done run stores the pages OCRmyPDF turned, found
by comparing every page's `/Rotate` before and after: `pages_rotated` (count) and `rotated_pages` (JSON
`[[page, degrees], ...]`, clockwise). Deskew redraws the image without changing `/Rotate`, so it is not counted.
`just ocr rotations <source>` fills both columns for done runs that predate them; it is safe to run during an OCR run
and again afterwards.

Runs from before the move to `$IFAGE_DATA_DIR` wrote to `dataset/sonar.ch/pdfs` and `dataset/sonar.ch/enriched/pdf`,
and their `ocr_runs.output_path` is repo-relative. Move those files to `$IFAGE_DATA_DIR/sonar.ch/{pdf,enriched/pdf}`
or rerun them with `--force`.
