import os
from collections.abc import Mapping
from pathlib import Path

import rclone
from config import run_dir

PUBLIC_BUCKET_VAR = "IFAGE_PUBLIC_BUCKET"


def weights_remote(run: str, environ: Mapping[str, str] = os.environ) -> str:
    return f"ifage_public:{environ.get(PUBLIC_BUCKET_VAR, 'ifage-public')}/weights/{run}"


def push(run: str, root: Path, runner: rclone.Runner = rclone.run) -> str:
    local = run_dir(root, run)
    if not (local / "run.json").exists():
        raise FileNotFoundError(f"{local}/run.json missing; train the run first")
    target = weights_remote(run)
    runner(["copy", str(local), target, "--exclude", "checkpoints/**", "--progress"])
    return target


def pull(run: str, root: Path, runner: rclone.Runner = rclone.run) -> Path:
    local = run_dir(root, run)
    runner(["copy", weights_remote(run), str(local), "--progress"])
    if not (local / "run.json").exists():
        raise FileNotFoundError(f"no weights found for {run} on {weights_remote(run)}")
    return local
