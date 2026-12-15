import json
import os
import subprocess
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from ifage_common import datadir
from ifage_common.pool import run_tolerant
from ifage_common.window import PageWindow
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn, TimeRemainingColumn

import build
import store
from bio import LABELS, TAG_ALL
from parquet_out import count_windows, sha256_of
from sources import Source, source_docs
from windows import load_tokenizer

INPUT_DIR = "model-input"


def add_parsers(sub, sources: list[str]) -> None:
    b = sub.add_parser("build", help="write one model-input Parquet file per document of an export")
    b.add_argument("--source", choices=sources, required=True)
    b.add_argument("--name", required=True)
    b.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    b.add_argument("--jobs", type=int, default=4)
    b.add_argument("--retry-failed", action="store_true")
    p = sub.add_parser("push", help="upload the built files of an export to the source's remote")
    p.add_argument("--source", choices=sources, required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    p.add_argument("--dry-run", action="store_true")


def input_dir(source: Source, version: str) -> str:
    return f"{source.data_root}/{INPUT_DIR}/{version}"


def remote_dir(source: Source, version: str) -> str:
    remote = source.remote or ""
    joiner = "" if remote.endswith((":", "/")) else "/"
    return f"{remote}{joiner}{input_dir(source, version)}"


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def settings_of(params: dict) -> build.Settings:
    return build.Settings(PageWindow(**params["window"]), params["tokenizer"], params["max_length"], params["stride"],
                          tagging=params.get("tagging", TAG_ALL))


def cmd_build(args, sources: dict[str, Source], console: Console) -> int:
    try:
        data_dir = datadir.resolve(args.data_dir)
    except datadir.DataDirError as error:
        console.print(f"[red]{error}")
        return 2
    source = sources[args.source]
    conn = store.connect(str(source.db))
    export = store.get_export(conn, source.name, args.name)
    if not export:
        console.print(f"[red]no export {args.name} for {source.name}; run `just export split` first")
        return 2
    params = json.loads(export["params"])
    settings = settings_of(params)
    version = export["input_version"]
    todo = store.export_documents(conn, source.name, args.name, "pending")
    if args.retry_failed:
        todo += store.export_documents(conn, source.name, args.name, "failed")
    docs = {d.key: d for d in source_docs(conn, source, data_dir)}
    metadata = {"source": source.name, "input_version": version, "window": params["window"],
                "tokenizer": params["tokenizer"], "max_length": params["max_length"], "stride": params["stride"],
                "thresholds": asdict(settings.thresholds), "labels": list(LABELS), "tagging": settings.tagging,
                "git_commit": git_commit()}
    tasks, counts = [], {"built": 0, "reused": 0, "failed": 0}
    for row in todo:
        rel = f"{input_dir(source, version)}/{row['id']}.parquet"
        out = data_dir / rel
        doc = docs.get((row["id"], row["layer"]))
        if out.exists():
            pages, windows = count_windows(out)
            store.mark_built(conn, source.name, args.name, row["id"], file=rel, sha256=sha256_of(out), pages=pages,
                             windows=windows)
            counts["reused"] += 1
        elif doc is None or doc.pdf is None:
            store.mark_failed(conn, source.name, args.name, row["id"], "missing_pdf")
            counts["failed"] += 1
        else:
            tasks.append((rel, build.BuildTask(row["id"], row["layer"], doc.pdf, doc.labels, settings, out, metadata)))
    conn.commit()
    if tasks:
        load_tokenizer(settings.tokenizer)
    console.print(f"{len(todo)} documents to build: {counts['reused']} reused, {len(tasks)} to write -> "
                  f"{data_dir / input_dir(source, version)}")
    rel_of = {t.id: rel for rel, t in tasks}
    started = time.monotonic()
    columns = (TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), TimeElapsedColumn(),
               TimeRemainingColumn())
    with Progress(*columns, console=console) as progress:
        bar = progress.add_task("build", total=len(tasks))

        def done(task: build.BuildTask, result: build.BuildResult) -> None:
            if result.error:
                store.mark_failed(conn, source.name, args.name, task.id, result.error)
                counts["failed"] += 1
            else:
                store.mark_built(conn, source.name, args.name, task.id, file=rel_of[task.id], sha256=result.sha256,
                                 pages=result.pages, windows=result.windows)
                counts["built"] += 1
            conn.commit()
            progress.advance(bar)

        run_tolerant(build.run, [t for _, t in tasks], key=lambda t: t.id, workers=args.jobs, on_result=done,
                     on_crash=lambda t, e: done(t, build.BuildResult(error=str(e))))
    if not store.export_documents(conn, source.name, args.name, "pending"):
        store.mark_export_built(conn, source.name, args.name)
    conn.commit()
    console.print(f"built {counts['built']}, reused {counts['reused']}, failed {counts['failed']} "
                  f"in {time.monotonic() - started:.0f} s")
    return 0


def cmd_push(args, sources: dict[str, Source], console: Console) -> int:
    try:
        data_dir = datadir.resolve(args.data_dir)
    except datadir.DataDirError as error:
        console.print(f"[red]{error}")
        return 2
    source = sources[args.source]
    conn = store.connect(str(source.db))
    export = store.get_export(conn, source.name, args.name)
    built = store.export_documents(conn, source.name, args.name, "built")
    if not export or not built or not source.remote:
        console.print(f"[red]nothing to push: export {args.name} missing, not built, or no remote for {source.name}")
        return 2
    version = export["input_version"]
    local, target = data_dir / input_dir(source, version), remote_dir(source, version)
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as listing:
        listing.write("".join(f"{Path(r['file']).name}\n" for r in built))
        listing.flush()
        command = ["rclone", "copy", str(local), target, "--files-from", listing.name, "--s3-no-check-bucket",
                   "--transfers", "16", "--progress"]
        subprocess.run(command + (["--dry-run"] if args.dry_run else []), check=True)
    if args.dry_run:
        return 0
    store.mark_export_uploaded(conn, source.name, args.name)
    conn.commit()
    console.print(f"pushed {len(built)} files to {target}; now push the DB (`just db-push {source.name}`) so "
                  "training sees the split")
    return 0
