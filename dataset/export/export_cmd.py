import os
import random
import subprocess
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from ifage_common import datadir, window
from ifage_common.pool import run_tolerant
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn, TimeRemainingColumn

import build
import store
from bio import LABELS
from parquet_out import PageWriter, sha256_of
from sources import Source, best_layers, doc_meta, source_docs
from windows import load_tokenizer

TOKENIZER = "nielsr/lilt-xlm-roberta-base"
FILE_NAME = "pages.parquet"


def add_parsers(sub, sources: list[str]) -> None:
    b = sub.add_parser("build", help="export words, boxes, BIO tags and token windows of the page window to Parquet")
    b.add_argument("--source", choices=sources, required=True)
    b.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    b.add_argument("--name", help="export name, default <date>-p<first>-<last>")
    b.add_argument("--tokenizer", default=TOKENIZER)
    b.add_argument("--max-length", type=int, default=512)
    b.add_argument("--stride", type=int, default=128)
    b.add_argument("--jobs", type=int, default=4)
    b.add_argument("--limit", type=int, help="seeded random sample of this many documents (smoke test)")
    b.add_argument("--seed", type=int, default=42)
    b.add_argument("--force", action="store_true", help="overwrite an existing export with the same name")
    p = sub.add_parser("push", help="upload an export to the source's remote")
    p.add_argument("--source", choices=sources, required=True)
    p.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    p.add_argument("--name", required=True)


def export_dir(data_dir: Path, source: Source, name: str) -> Path:
    return data_dir / source.data_root / "export" / name


def remote_dir(source: Source, name: str) -> str:
    remote = source.remote or ""
    joiner = "" if remote.endswith((":", "/")) else "/"
    return f"{remote}{joiner}{source.data_root}/export/{name}"


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


class InOrder:
    def __init__(self, order: list[str], emit):
        self.order, self.emit, self.ready, self.next = order, emit, {}, 0

    def put(self, key: str, value) -> None:
        self.ready[key] = value
        while self.next < len(self.order) and self.order[self.next] in self.ready:
            self.emit(self.ready.pop(self.order[self.next]))
            self.next += 1


def cmd_build(args, sources: dict[str, Source], console: Console) -> int:
    try:
        data_dir = datadir.resolve(args.data_dir)
        page_window = window.from_env()
    except (datadir.DataDirError, ValueError) as error:
        console.print(f"[red]{error}")
        return 2
    source = sources[args.source]
    name = args.name or f"{datetime.now(UTC):%Y%m%d}-p{page_window.first}-{page_window.last}"
    out_dir = export_dir(data_dir, source, name)
    path = out_dir / FILE_NAME
    if path.exists() and not args.force:
        console.print(f"[red]{path} exists; pick another --name or pass --force")
        return 2
    conn = store.connect(str(source.db))
    chosen, skipped = best_layers(source_docs(conn, source, data_dir))
    if args.limit:
        chosen = random.Random(args.seed).sample(chosen, min(args.limit, len(chosen)))
    chosen.sort(key=lambda d: (len(d.id), d.id))
    meta = doc_meta(conn, source)
    settings = build.Settings(page_window, args.tokenizer, args.max_length, args.stride)
    load_tokenizer(args.tokenizer)
    params = {"window": asdict(page_window), "tokenizer": args.tokenizer, "max_length": args.max_length,
              "stride": args.stride, "thresholds": asdict(settings.thresholds), "labels": list(LABELS),
              "layers": "enriched if OCR done, else raw", "limit": args.limit, "seed": args.seed,
              "git_commit": git_commit()}
    console.print(f"{len(chosen)} documents, {len(skipped)} skipped, pages {page_window.first} first + "
                  f"{page_window.last} last -> {path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".parquet.part")
    writer = PageWriter(part, {"source": source.name, "name": name, **params})
    failed: dict[str, str] = {}
    tasks = [build.BuildTask(source.name, d.id, d.layer, d.pdf, d.labels, *meta.get(d.id, (None, None)), settings)
             for d in chosen]
    started = time.monotonic()
    columns = (TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), TimeElapsedColumn(),
               TimeRemainingColumn())
    with Progress(*columns, console=console) as progress:
        bar = progress.add_task("build", total=len(tasks))
        ordered = InOrder([t.id for t in tasks], writer.write)

        def done(task: build.BuildTask, result: build.BuildResult) -> None:
            if result.error:
                failed[task.id] = result.error
            ordered.put(task.id, result.rows)
            progress.advance(bar)

        run_tolerant(build.run, tasks, key=lambda t: t.id, workers=args.jobs, on_result=done,
                     on_crash=lambda t, e: done(t, build.BuildResult([], str(e))))
    writer.close()
    part.replace(path)
    documents = len(tasks) - len(failed)
    store.record_export(conn, source.name, name, path=str(path.relative_to(data_dir)), params=params,
                        documents=documents, pages=writer.rows, windows=writer.windows, failed=len(failed),
                        skipped=len(skipped), size=path.stat().st_size, sha256=sha256_of(path))
    conn.commit()
    console.print(f"{documents} documents, {writer.rows} pages, {writer.windows} windows, {len(failed)} failed, "
                  f"{path.stat().st_size / 1e6:.1f} MB in {time.monotonic() - started:.0f} s")
    return 0


def cmd_push(args, sources: dict[str, Source], console: Console) -> int:
    try:
        data_dir = datadir.resolve(args.data_dir)
    except datadir.DataDirError as error:
        console.print(f"[red]{error}")
        return 2
    source = sources[args.source]
    local = export_dir(data_dir, source, args.name)
    if not (local / FILE_NAME).exists() or not source.remote:
        console.print(f"[red]nothing to push: {local / FILE_NAME} missing or no remote for {source.name}")
        return 2
    target = remote_dir(source, args.name)
    subprocess.run(["rclone", "copy", str(local), target, "--include", FILE_NAME, "--s3-no-check-bucket",
                    "--progress"], check=True)
    conn = store.connect(str(source.db))
    store.mark_export_uploaded(conn, source.name, args.name)
    conn.commit()
    console.print(f"pushed {local} to {target}")
    return 0
