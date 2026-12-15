"""rclone transfers: source DBs and model-input files down, run weights up and down."""
import hashlib
import os
import sqlite3
import subprocess
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from core import ROOT, SourceConfig, db_path, run_dir

Runner = Callable[[Sequence[str]], None]
PUBLIC_BUCKET_VAR = "IFAGE_PUBLIC_BUCKET"


def rclone(args: Sequence[str]) -> None:
    subprocess.run(["rclone", *args, "--s3-no-check-bucket"], check=True)


@dataclass(frozen=True)
class PullResult:
    files: int
    mismatched: list[str]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pull_db(source: SourceConfig, root: Path, runner: Runner = rclone) -> Path:
    if not source.db_remote:
        raise ValueError(f"no db_remote for {source.name} in dataset/sources.toml")
    target = db_path(root, source)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    runner(["copyto", source.db_remote, str(part)])
    for suffix in ("-wal", "-shm"):
        target.with_name(target.name + suffix).unlink(missing_ok=True)
    part.replace(target)
    return target


def copy_local_db(source: SourceConfig, root: Path, repo: Path = ROOT) -> Path:
    if not source.db or not (repo / source.db).exists():
        raise FileNotFoundError(f"no local DB for {source.name}")
    target = db_path(root, source)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    part.unlink(missing_ok=True)
    with sqlite3.connect(repo / source.db) as conn:
        conn.execute("VACUUM INTO ?", (str(part),))
    part.replace(target)
    return target


def built_files(conn: sqlite3.Connection, source: str, export: str) -> tuple[str, list[tuple[str, str]]]:
    row = conn.execute("SELECT input_version FROM exports WHERE source = ? AND name = ?", (source, export)).fetchone()
    if not row:
        raise ValueError(f"export {export} not found for {source}; was the DB pushed after `just export split`?")
    files = conn.execute("SELECT file, sha256 FROM export_documents WHERE source = ? AND export = ? "
                         "AND status = 'built' ORDER BY file", (source, export)).fetchall()
    return row[0], [(f, s) for f, s in files]


def pull_export(source: SourceConfig, export: str, root: Path, runner: Runner = rclone) -> PullResult:
    db = pull_db(source, root, runner)
    with sqlite3.connect(db) as conn:
        version, files = built_files(conn, source.name, export)
    local = root / source.input_dir(version)
    local.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as listing:
        listing.write("".join(f"{Path(f).name}\n" for f, _ in files))
        listing.flush()
        runner(["copy", source.remote_input_dir(version), str(local), "--files-from", listing.name,
                "--transfers", "16", "--progress"])
    mismatched = [f for f, sha in files if not (root / f).exists() or sha256_of(root / f) != sha]
    return PullResult(len(files), mismatched)


def weights_remote(run: str, environ: Mapping[str, str] = os.environ) -> str:
    return f"ifage_public:{environ.get(PUBLIC_BUCKET_VAR, 'ifage-public')}/weights/{run}"


def push_weights(run: str, root: Path, runner: Runner = rclone) -> str:
    local = run_dir(root, run)
    if not (local / "run.json").exists():
        raise FileNotFoundError(f"{local}/run.json missing; train the run first")
    target = weights_remote(run)
    runner(["copy", str(local), target, "--exclude", "checkpoints/**", "--progress"])
    return target


def pull_weights(run: str, root: Path, runner: Runner = rclone) -> Path:
    local = run_dir(root, run)
    runner(["copy", weights_remote(run), str(local), "--progress"])
    if not (local / "run.json").exists():
        raise FileNotFoundError(f"no weights found for {run} on {weights_remote(run)}")
    return local
