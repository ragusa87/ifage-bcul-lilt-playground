#!/usr/bin/env bash
# Bootstrap a GPU VM (Ubuntu) for training. From the laptop:
#   scp infra/gpu-setup.sh .env user@vm:
#   ssh -A user@vm bash gpu-setup.sh
# Abroad (Google, ...): the .env must not hold private keys. Swiss host (Infomaniak): set IFAGE_SWISS_HOST=1.
set -euo pipefail

REPO_URL="git@gitlab.liip.ch:swing/bcul/bcul-ifage-project.git"
REPO_DIR="$HOME/bcul-ifage"
DATA_DIR="$HOME/ifage-data"
ENV_FILE="$HOME/.env"

env_value() {
    sed -n "s/^[[:space:]]*\(export[[:space:]]\+\)\?$2=//p" "$1" | tail -n 1 | tr -d "\"' \r"
}

check_env() {
    local file="$1" key private=()
    [[ -f "$file" ]] || { echo "missing $file: scp your .env to the VM first" >&2; return 1; }
    while read -r key; do
        if [[ -n "$(env_value "$file" "$key")" ]]; then private+=("$key"); fi
    done < <(grep -oE '^[[:space:]]*(export[[:space:]]+)?RCLONE_CONFIG_IFAGE_PRIVATE[A-Z0-9_]*=' "$file" | grep -oE 'RCLONE[A-Z0-9_]*')
    if [[ ${#private[@]} -gt 0 && "$(env_value "$file" IFAGE_SWISS_HOST)" != "1" ]]; then
        echo "$file holds private bucket keys but IFAGE_SWISS_HOST is not 1." >&2
        echo "On a non-Swiss host remove them; on a Swiss host set IFAGE_SWISS_HOST=1: ${private[*]}" >&2
        return 1
    fi
}

check_prerequisites() {
    [[ -n "${SSH_AUTH_SOCK:-}" ]] || { echo "no SSH agent: reconnect with ssh -A" >&2; exit 1; }
    if ! nvidia-smi >/dev/null 2>&1; then
        echo "nvidia-smi failed: use a GPU image with drivers (GCP Deep Learning VM) or run 'sudo ubuntu-drivers install' and reboot" >&2
        exit 1
    fi
}

install_tools() {
    sudo apt-get update -q
    sudo apt-get install -y -q git sqlite3 curl unzip tmux
    command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
    command -v just >/dev/null || uv tool install rust-just
    command -v rclone >/dev/null || curl -fsSL https://rclone.org/install.sh | sudo bash
}

clone_repo() {
    mkdir -p "$HOME/.ssh"
    grep -q gitlab.liip.ch "$HOME/.ssh/known_hosts" 2>/dev/null || ssh-keyscan gitlab.liip.ch >> "$HOME/.ssh/known_hosts"
    if [[ -d "$REPO_DIR/.git" ]]; then
        git -C "$REPO_DIR" pull --ff-only
    else
        git clone "$REPO_URL" "$REPO_DIR"
    fi
}

install_env() {
    mkdir -p "$DATA_DIR"
    mv "$ENV_FILE" "$REPO_DIR/.env"
    chmod 600 "$REPO_DIR/.env"
    if grep -q '^IFAGE_DATA_DIR=' "$REPO_DIR/.env"; then
        sed -i "s|^IFAGE_DATA_DIR=.*|IFAGE_DATA_DIR=$DATA_DIR|" "$REPO_DIR/.env"
    else
        echo "IFAGE_DATA_DIR=$DATA_DIR" >> "$REPO_DIR/.env"
    fi
}

install_python() {
    cd "$REPO_DIR/training"
    uv sync
    uv run python -c "import torch; assert torch.cuda.is_available(), 'CUDA not available to torch'; print('GPU:', torch.cuda.get_device_name())"
}

main() {
    local env="$ENV_FILE"
    [[ -f "$env" || ! -f "$REPO_DIR/.env" ]] || env="$REPO_DIR/.env"
    check_env "$env"
    check_prerequisites
    install_tools
    clone_repo
    if [[ -f "$ENV_FILE" ]]; then install_env; fi
    install_python
    cat <<EOF

Ready. Next:
  cd $REPO_DIR
  just training data-pull <source> <export>
  just training run <run> --source <source> --export <export> [--freeze-epochs 1]
  just training tensorboard   # laptop: ssh -L 6006:localhost:6006 <vm>
EOF
}

if [[ "${1:-}" == "check-env" ]]; then
    check_env "${2:?usage: gpu-setup.sh check-env <file>}"
else
    main
fi
