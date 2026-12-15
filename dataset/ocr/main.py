import argparse
import json
import os
import re
import signal
import sqlite3
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rich.console import Console
from rich.live import Live
from rich.progress import track
from rich.table import Table

import datadir
import state
from analysis import MODES, analyse_isolated
from fetch import obtain_raw
from ocr import ALL_LANGS, Outcome, ocr_file, Settings, backfill_rotations, process, threads_per_job, tool_versions
from progress import Monitor, Stats, render, summary
from scheduler import Scheduler
from selection import Document, Filters, Source, load_source, read_ids_file, select

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
UNITS = {"": 1, "K": 2**10, "M": 2**20, "G": 2**30, "T": 2**40}


def parse_size(value: str) -> int:
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([KMGT]?)B?\s*", value.upper())
    if not match:
        raise argparse.ArgumentTypeError(f"invalid size {value!r}")
    return int(float(match[1]) * UNITS[match[2]])


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ocr")
    sub = p.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="OCR documents selected from a source DB")
    run.add_argument("--source", required=True)
    run.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    run.add_argument("--id", action="append", default=[], dest="ids")
    run.add_argument("--ids-file", type=Path)
    run.add_argument("--language")
    run.add_argument("--kind")
    run.add_argument("--limit", type=int)
    run.add_argument("--only", choices=("needs-ocr", "all"), default="needs-ocr")
    run.add_argument("--mode", choices=MODES, default="skip")
    run.add_argument("--lang", dest="langs")
    run.add_argument("--jobs", type=int, default=1)
    run.add_argument("--min-free-mem", type=parse_size, default=parse_size("2G"))
    run.add_argument("--force", action="store_true")
    run.add_argument("--optimize", type=int, choices=(0, 1, 2, 3),
                     help="ocrmypdf --optimize level; 0 skips image optimisation (jbig2, broken image streams)")
    run.add_argument("--retry-failed", action="store_true", help="also redo documents whose last run failed")
    run.add_argument("--dry-run", action="store_true")
    rotations = sub.add_parser("rotations", help="Record rotated pages for done runs that lack them")
    rotations.add_argument("--source", required=True)
    rotations.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    rotations.add_argument("--force", action="store_true", help="recompute every done run")
    black = sub.add_parser("blacklist", help="Exclude documents from every later step, with a reason")
    black.add_argument("--source", required=True)
    black.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    black.add_argument("--failed", action="store_true", help="every document whose OCR failed")
    black.add_argument("--id", action="append", default=[], dest="ids")
    black.add_argument("--reason", help="reason code; default derived from the OCR error")
    black.add_argument("--remove", action="store_true", help="take the --id documents off the blacklist")
    black.add_argument("--dry-run", action="store_true")
    one = sub.add_parser("file", help="OCR one PDF when it has pages without text, else copy it as is")
    one.add_argument("src", type=Path)
    one.add_argument("dst", type=Path)
    one.add_argument("--lang", dest="langs", default=ALL_LANGS)
    one.add_argument("--threads", type=int, default=os.cpu_count() or 1)
    return p


def cmd_file(args) -> int:
    classification, measure = ocr_file(args.src, args.dst, langs=args.langs, threads=args.threads)
    print(json.dumps({"classification": classification, "ocr": measure is not None,
                      "ocr_seconds": round(measure.duration_s, 2) if measure else 0}))
    return 0


def filters_from(args: argparse.Namespace) -> Filters:
    ids = list(args.ids) + (read_ids_file(args.ids_file) if args.ids_file else [])
    return Filters(ids=tuple(ids), language=args.language, kind=args.kind, limit=args.limit)


def pending(docs: list[Document], finished: set[str]) -> list[Document]:
    return [d for d in docs if d.id not in finished]


def outcome_of(doc: Document, result, source: str) -> Outcome:
    if isinstance(result, Outcome):
        return result
    return Outcome(state.Run(source=source, id=doc.id, status="failed", error=f"{type(result).__name__}: {result}"))


def dry_run(console: Console, docs: list[Document], source: Source, mode: str, only: str, jobs: int) -> None:
    def inspect(doc: Document):
        try:
            downloaded = obtain_raw(source.raw_dir / f"{doc.id}.pdf", doc.url, source.fetch)
            return doc, downloaded, analyse_isolated(source.raw_dir / f"{doc.id}.pdf"), None
        except Exception as exc:
            return doc, False, None, f"{type(exc).__name__}: {exc}"[:80]

    table = Table("id", "lang", "raw", "pages", "chars", "class", f"pages to OCR ({mode})", "action")
    classes, pages, to_ocr = Counter(), 0, 0
    with ThreadPoolExecutor(max(4, jobs)) as pool:
        for doc, downloaded, analysis, error in pool.map(inspect, docs):
            if analysis is None:
                table.add_row(doc.id, doc.language or "-", "error", "-", "-", "-", "-", error)
                classes["error"] += 1
                continue
            skip = only == "needs-ocr" and analysis.classification == "born_digital"
            n = 0 if skip else analysis.pages_to_ocr(mode)
            classes[analysis.classification] += 1
            pages += analysis.pages
            to_ocr += n
            table.add_row(
                doc.id, doc.language or "-", "downloaded" if downloaded else "cached", str(analysis.pages),
                str(analysis.chars), analysis.classification, str(n), "skip" if skip else "ocr",
            )
    console.print(table)
    split = ", ".join(f"{k} {v}" for k, v in sorted(classes.items()))
    console.print(f"{len(docs)} documents, {pages} pages, {to_ocr} pages to OCR; {split}")


def mupdf_summary(messages: list[str], limit: int = 300) -> str:
    return "; ".join(messages)[:limit]


def run_ocr(console: Console, conn: sqlite3.Connection, docs: list[Document], settings: Settings, jobs: int, min_free: int) -> Stats:
    stats = Stats(total=len(docs))
    monitor = Monitor()
    started = time.monotonic()

    def runner(job):
        return process(
            job.item, settings,
            on_pages=lambda pages: setattr(job, "pages", pages),
            on_start=lambda pid: setattr(job, "pid", pid),
            on_warning=lambda messages: live.console.print(f"[yellow]MuPDF[/yellow] {job.item.id}: {mupdf_summary(messages)}"),
        )

    def on_result(doc, result):
        outcome = outcome_of(doc, result, settings.source.name)
        state.record_run(conn, outcome.run)
        if outcome.obj:
            state.record_object(conn, outcome.obj)
        stats.add(outcome.run)
        if outcome.run.status == "failed":
            live.console.print(f"[red]failed[/red] {doc.id}: {(outcome.run.error or '')[:300]}")

    def on_tick(scheduler):
        now = time.monotonic()
        live.update(render(stats, now - started, monitor.workers(scheduler.active, now), monitor.system(scheduler.held)))

    with Live(console=console, refresh_per_second=2, transient=False) as live:
        Scheduler(runner, jobs=jobs, min_free=min_free).run(docs, on_result, on_tick)
    console.print(summary(stats, time.monotonic() - started))
    return stats


def exit_on_sigterm() -> None:
    signal.signal(signal.SIGTERM, signal.default_int_handler)


def without_blacklisted(docs: list[Document], excluded: set[str]) -> list[Document]:
    return [d for d in docs if d.id not in excluded]


def blacklist_entries(failed: list[tuple[str, str | None]], ids: list[str], reason: str | None) -> list[tuple]:
    errors = dict(failed)
    chosen = list(dict.fromkeys([*errors, *ids]))
    return [(id, reason or state.failure_reason(errors.get(id)), (errors.get(id) or "")[:300] or None) for id in chosen]


def cmd_blacklist(console: Console, conn: sqlite3.Connection, source: str, args) -> int:
    if args.remove:
        if not args.ids or args.failed:
            console.print("[red]error:[/red] --remove takes --id only")
            return 2
        if not args.dry_run:
            console.print(f"removed {state.unblacklist(conn, source, args.ids)} of {len(args.ids)} from the blacklist")
        return 0
    if not args.failed and not args.ids:
        console.print("[red]error:[/red] pass --failed and/or --id")
        return 2
    if args.ids and not args.failed and not args.reason:
        console.print("[red]error:[/red] --reason is required with --id")
        return 2
    failed = state.failed_runs(conn, source) if args.failed else []
    entries = blacklist_entries(failed, args.ids, args.reason)
    reasons = Counter(reason for _, reason, _ in entries)
    console.print(f"{'would blacklist' if args.dry_run else 'blacklisted'} {len(entries)}: "
                  + ", ".join(f"{r} {n}" for r, n in reasons.most_common()))
    if not args.dry_run:
        state.blacklist(conn, source, entries)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "file":
        return cmd_file(args)
    console = Console()
    try:
        data_root = datadir.resolve(args.data_dir)
    except datadir.DataDirError as error:
        console.print(f"[red]error:[/red] {error}")
        return 2
    source = load_source(HERE.parent / "sources.toml", args.source, ROOT, data_root)
    if not source.db.exists():
        console.print(f"[red]error:[/red] {source.db.relative_to(ROOT)} does not exist; harvest the source first")
        return 2
    conn = sqlite3.connect(source.db, timeout=30)
    state.init(conn)
    if args.command == "blacklist":
        return cmd_blacklist(console, conn, source.name, args)
    if args.command == "rotations":
        missing = []
        counts = backfill_rotations(
            conn, source, on_error=lambda id, exc: console.print(f"[red]failed[/red] {id}: {exc}"), on_missing=missing.append,
            on_warning=lambda id, messages: console.print(f"[yellow]MuPDF[/yellow] {id}: {mupdf_summary(messages)}"),
            progress=lambda rows: track(rows, description="rotations", console=console), force=args.force,
        )
        console.print(
            f"{counts['documents']} documents checked, {counts['rotated_documents']} with rotated pages, "
            f"{counts['rotated_pages']} pages rotated, {counts['failed']} failed, {counts['warned']} with MuPDF messages"
        )
        if missing:
            console.print(f"[yellow]skipped {len(missing)}[/yellow], raw or OCR file not found: {', '.join(missing)}")
        return 1 if counts["failed"] else 0
    docs = select(conn, source, filters_from(args))
    excluded = state.blacklisted_ids(conn, source.name)
    allowed = without_blacklisted(docs, excluded)
    todo = allowed if args.force else pending(
        allowed, state.finished_ids(conn, source.name, args.only == "needs-ocr", include_failed=not args.retry_failed))
    console.print(
        f"selected {len(docs)} documents, {len(docs) - len(allowed)} blacklisted, "
        f"{len(allowed) - len(todo)} already done, {len(todo)} to process"
    )
    if args.dry_run:
        dry_run(console, todo, source, args.mode, args.only, args.jobs)
        return 0
    if not todo:
        return 0
    ocrmypdf_version, tesseract_version = tool_versions()
    settings = Settings(
        source=source, mode=args.mode, only=args.only, langs=args.langs,
        threads=threads_per_job(os.cpu_count() or 1, args.jobs), optimize=args.optimize,
        ocrmypdf_version=ocrmypdf_version, tesseract_version=tesseract_version,
    )
    console.print(f"ocrmypdf {ocrmypdf_version}, tesseract {tesseract_version}, {args.jobs} jobs x {settings.threads} threads")
    stats = run_ocr(console, conn, todo, settings, args.jobs, args.min_free_mem)
    return 1 if stats.statuses["failed"] else 0


if __name__ == "__main__":
    exit_on_sigterm()
    raise SystemExit(main())
