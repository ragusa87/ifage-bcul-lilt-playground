from pathlib import Path

import rclone
from config import run_dir
from privacy import read_private, require_swiss, weights_remote


def push(run: str, root: Path, runner: rclone.Runner = rclone.run) -> str:
    local = run_dir(root, run)
    if not (local / "run.json").exists():
        raise FileNotFoundError(f"{local}/run.json missing; train the run first")
    private = read_private(local)
    require_swiss(private, f"pushing private weights {run}")
    target = weights_remote(run, private)
    runner(["copy", str(local), target, "--exclude", "checkpoints/**", "--progress"])
    return target


def pull(run: str, root: Path, private: bool, runner: rclone.Runner = rclone.run) -> Path:
    require_swiss(private, f"pulling private weights {run}")
    local = run_dir(root, run)
    runner(["copy", weights_remote(run, private), str(local), "--progress"])
    if not (local / "run.json").exists():
        raise FileNotFoundError(f"no weights found for {run} on {weights_remote(run, private)}")
    if read_private(local) and not private:
        raise RuntimeError(f"{run} is private but was found on the public remote; remove it there")
    return local
