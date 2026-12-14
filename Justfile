set dotenv-load

mod sonar 'dataset/sonar.ch/justfile'
mod ocr 'dataset/ocr/justfile'
mod patrinum 'dataset/patrinum/justfile'
mod doab 'dataset/doab/justfile'
mod export 'dataset/export/justfile'
mod common 'dataset/common/justfile'
mod dashboard 'dataset/dashboard/justfile'
mod training 'training/justfile'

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
