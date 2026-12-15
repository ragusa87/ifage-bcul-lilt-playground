set dotenv-load

mod sonar 'dataset/sonar.ch/justfile'
mod ocr 'dataset/ocr/justfile'
mod patrinum 'dataset/patrinum/justfile'
mod doab 'dataset/doab/justfile'
mod export 'dataset/export/justfile'
mod common 'dataset/common/justfile'
mod dashboard 'dataset/dashboard/justfile'
mod training 'training/justfile'
mod inference 'inference/justfile'

default:
    @just --list

# Run a command inside a subproject, e.g. `just in dataset ls`
in project +cmd:
    cd {{project}} && {{cmd}}

mount_flags := "--read-only --vfs-cache-mode full --vfs-cache-max-size 1G --dir-cache-time 1m"

# Mount the public bucket read-only on mnt/public until Ctrl+C
mount-public *args:
    mkdir -p mnt/public
    rclone mount "ifage_public:$IFAGE_PUBLIC_BUCKET" mnt/public {{mount_flags}} {{args}}

# Mount the decrypted private bucket read-only on mnt/private until Ctrl+C
mount-private *args:
    mkdir -p mnt/private
    rclone mount ifage_private: mnt/private {{mount_flags}} {{args}}

source_config := "python3 -I dataset/ocr/source_config.py"

# Upload a consistent snapshot of a source DB to its db_remote, e.g. `just db-push sonar`
db-push source:
    #!/usr/bin/env bash
    set -euo pipefail
    db="$({{source_config}} db dataset/sources.toml {{quote(source)}})"
    remote="$({{source_config}} db-remote dataset/sources.toml {{quote(source)}})"
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    sqlite3 "$db" "VACUUM INTO '$tmp/snapshot.db'"
    rclone copyto "$tmp/snapshot.db" "$remote" --s3-no-check-bucket --progress

# Download a source DB from its db_remote, replacing the local copy, e.g. `just db-pull doab`
db-pull source:
    #!/usr/bin/env bash
    set -euo pipefail
    db="$({{source_config}} db dataset/sources.toml {{quote(source)}})"
    rclone copyto "$({{source_config}} db-remote dataset/sources.toml {{quote(source)}})" "$db.part" --progress
    rm -f "$db-wal" "$db-shm"
    mv "$db.part" "$db"

# Upload a source's downloaded PDFs to <remote>/<raw_dir>, e.g. `just pdfs-push doab`
pdfs-push source *args:
    #!/usr/bin/env bash
    set -euo pipefail
    data="${IFAGE_DATA_DIR:?IFAGE_DATA_DIR is not set; see .env.example}"
    raw="$({{source_config}} raw-dir dataset/sources.toml {{quote(source)}})"
    rclone copy "$data/$raw" "$({{source_config}} pdfs-target dataset/sources.toml {{quote(source)}})" --include "*.pdf" --s3-no-check-bucket --progress {{args}}

# Download what is missing, OCR, then locate the labels, resumable; args go to download, OCR_ARGS / LOCATE_ARGS to the other steps, e.g. `OCR_ARGS="--jobs 4" just fetch doab`
fetch source *args:
    {{just_executable()}} {{source}} download {{args}}
    -{{just_executable()}} ocr run {{quote(source)}} ${OCR_ARGS:-}
    {{just_executable()}} export locate {{quote(source)}} ${LOCATE_ARGS:-}

# Counts per source (documents, rejects, harvest batches, PDFs), e.g. `just stats doab`
stats source *args:
    just {{source}} stats {{args}}

# Title, authors and date of one PDF as JSON on stdout, OCR first when pages lack text, e.g. `just predict doc.pdf [--run stage1-e1 --threads 8]`
predict pdf *args:
    #!/usr/bin/env bash
    set -euo pipefail
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    pdf=$(cd {{quote(invocation_directory())}} && realpath {{quote(pdf)}})
    {{just_executable()}} ocr file "$pdf" "$tmp/input.pdf" >&2
    cd inference && uv run --quiet python main.py "$tmp/input.pdf" {{args}}

# HTTP service on 127.0.0.1:8000: POST a PDF to /predict (multipart field `file`), Swagger UI at /docs, e.g. `just serve [--port 8000 --host 0.0.0.0 --run stage1-e1]`
serve *args:
    cd inference && uv run --quiet python service.py {{args}}
