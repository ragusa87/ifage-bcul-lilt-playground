set dotenv-load

mod sonar 'dataset/sonar.ch/justfile'
mod ocr 'dataset/ocr/justfile'
mod doab 'dataset/doab/justfile'
mod export 'dataset/export/justfile'
mod common 'dataset/common/justfile'
mod dashboard 'dataset/dashboard/justfile'
mod training 'training/justfile'
mod inference 'inference/justfile'
mod portal 'portal/justfile'

default:
    @just --list

# Install every workspace member into the shared root .venv (OCR keeps its own env and image)
sync *args:
    uv sync --all-packages {{args}}

# Run a command inside a subproject, e.g. `just in dataset ls`
in project +cmd:
    cd {{project}} && {{cmd}}

mount_flags := "--read-only --vfs-cache-mode full --vfs-cache-max-size 1G --dir-cache-time 1m"

# Mount the public bucket read-only on mnt/public until Ctrl+C
mount-public *args:
    mkdir -p mnt/public
    rclone mount "ifage_public:$IFAGE_PUBLIC_BUCKET" mnt/public {{mount_flags}} {{args}}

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
    if [ -f "$db" ] && [ -n "$(sqlite3 "$db" "SELECT 1 FROM sqlite_master WHERE name = 'review_labels'")" ]; then
        if [ -n "$(sqlite3 "$db.part" "SELECT 1 FROM sqlite_master WHERE name = 'review_labels'")" ]; then
            lost=$(sqlite3 "$db" "ATTACH '$db.part' AS pulled; SELECT count(*) FROM review_labels l WHERE NOT EXISTS (SELECT 1 FROM pulled.review_labels p WHERE p.source = l.source AND p.id = l.id AND p.reviewed_at = l.reviewed_at)")
        else
            lost=$(sqlite3 "$db" "SELECT count(*) FROM review_labels")
        fi
        if [ "$lost" != 0 ]; then
            rm -f "$db.part"
            echo "refused: $lost hand-checked labels in $db are not in the remote copy; run \`just db-push {{source}}\` first" >&2
            exit 1
        fi
    fi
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

# Download the published baseline from Hugging Face into inference/weights/baseline (no data drive or key needed)
model-pull:
    cd inference && uv run --quiet hf download ragusa87/ifage-classify-documents --local-dir weights/baseline/model
    cp inference/weights/baseline/model/run.json inference/weights/baseline/run.json

# Title, authors and date of one PDF as JSON on stdout, OCR first when pages lack text, e.g. `just predict doc.pdf [--run stage1-e1 --threads 4]`
predict pdf *args:
    #!/usr/bin/env bash
    set -euo pipefail
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    pdf=$(cd {{quote(invocation_directory())}} && realpath {{quote(pdf)}})
    {{just_executable()}} ocr file "$pdf" "$tmp/input.pdf" >&2
    cd inference && uv run --quiet python predict.py "$tmp/input.pdf" {{args}}

# One site on http://127.0.0.1:8000: dataset (/data), slides, results, model test page and API (/model), e.g. `just serve [--port 8000 --host 0.0.0.0 --run stage1-e1 --threads 4]`
serve *args:
    cd portal && uv run --quiet python server.py {{args}}

os_cloud := env("OS_CLOUD", "PCP-RCSFMPD-dc3-a")
gpu_flavor := "nvl4-a8-ram16-disk80-perf1"
gpu_image := "Ubuntu 24.04 LTS Noble Numbat"

# Create the GPU VM with the ifage-data volume, wait for the driver, copy .env and bootstrap it, e.g. `just gpu-up`
gpu-up name="ifage-gpu":
    #!/usr/bin/env bash
    set -euo pipefail
    export OS_CLOUD={{quote(os_cloud)}}
    [ "$(openstack volume show ifage-data -f value -c status)" = available ] || { echo "volume ifage-data is not available" >&2; exit 1; }
    openstack server create --flavor {{quote(gpu_flavor)}} --image {{quote(gpu_image)}} --network ext-net1 \
        --key-name laurent --security-group default --security-group ssh --user-data infra/gpu-init.yaml \
        --wait {{quote(name)}} -f value -c addresses
    openstack server add volume {{quote(name)}} ifage-data
    ip=$(openstack server show {{quote(name)}} -f json -c addresses | python3 -c 'import json,sys; print(next(a for v in json.load(sys.stdin)["addresses"].values() for a in v if "." in a))')
    ssh-keygen -R "$ip" >/dev/null 2>&1 || true
    echo "waiting for the NVIDIA driver and the reboot on $ip"
    for i in $(seq 1 90); do
        ssh -o StrictHostKeyChecking=accept-new -o ConnectTimeout=5 -o BatchMode=yes "ubuntu@$ip" nvidia-smi -L 2>/dev/null && break
        sleep 10
    done
    scp -q infra/gpu-setup.sh .env "ubuntu@$ip:"
    ssh -A "ubuntu@$ip" bash gpu-setup.sh
    echo "ready: ssh -A -L 6006:localhost:6006 ubuntu@$ip"

# Unmount the data volume and delete the GPU VM; the ifage-data volume is kept, e.g. `just gpu-down ubuntu@<ip>`
gpu-down host name="ifage-gpu":
    #!/usr/bin/env bash
    set -euo pipefail
    export OS_CLOUD={{quote(os_cloud)}}
    ssh {{quote(host)}} 'tmux kill-server 2>/dev/null; pkill -f "[t]ensorboard"; [ -f ~/bcul-ifage/.env ] && shred -u ~/bcul-ifage/.env; cd /; sync
        for i in 1 2 3 4 5 6; do mountpoint -q /mnt/data && ! sudo umount /mnt/data && sleep 5; done
        if mountpoint -q /mnt/data; then echo "/mnt/data is busy:" >&2; sudo fuser -vm /mnt/data; exit 1; fi
        echo "/mnt/data unmounted"'
    openstack server remove volume {{quote(name)}} ifage-data
    until [ "$(openstack volume show ifage-data -f value -c status)" = available ]; do sleep 5; done
    echo "ifage-data detached"
    openstack server delete --wait {{quote(name)}}
    openstack volume list -f value -c Name -c Size -c Status
