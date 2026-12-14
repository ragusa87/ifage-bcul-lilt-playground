import argparse
import os
from pathlib import Path

from rich.console import Console

from ifage_common import datadir, download, sourcedb, sources
from ifage_common.http import Fetcher
from ifage_common.progress import make_progress


def add_download_args(parser: argparse.ArgumentParser, delay: float, workers: int = 4) -> None:
    parser.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    parser.add_argument("--workers", type=int, default=workers)
    parser.add_argument("--delay", type=float, default=delay, help="seconds before each request, per worker (default: %(default)s)")
    parser.add_argument("--timeout", type=float, default=60.0, help="seconds per request (default: %(default)s)")
    parser.add_argument("--retries", type=int, default=4, help="retries on 429/5xx and timeouts (default: %(default)s)")
    parser.add_argument("--limit", type=int, help="download at most this many PDFs")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--retry", action="store_true", help="only retry earlier failed downloads; ignores the caps")


def download_config(args, caps: dict | None = None, filters: dict | None = None) -> download.DownloadConfig:
    return download.DownloadConfig(workers=args.workers, limit=args.limit, seed=args.seed, retry=args.retry,
                                   caps=caps or {}, filters=filters or {})


def fetcher(args, user_agent: str, headers: dict | None = None) -> Fetcher:
    return Fetcher(user_agent, headers, delay=args.delay, timeout=args.timeout, retries=args.retries)


def run_download(conn, source: str, args, fetch, config: download.DownloadConfig, on_extra=None,
                 console: Console | None = None):
    console = console or Console()
    try:
        raw_dir = sources.raw_dir(datadir.resolve(args.data_dir), source)
    except datadir.DataDirError as error:
        raise SystemExit(f"error: {error}") from None
    with make_progress(console, errors=True) as progress:
        outcome = download.run(conn, raw_dir, fetch, config, progress, on_extra)
    console.print(f"PDFs in {raw_dir}: ok {outcome['ok']}, errors {outcome['error']}")
    for error, n in sourcedb.top_errors(conn):
        console.print(f"  {n} × {error}")
    return outcome


def print_summary(summary: dict, console: Console | None = None) -> None:
    console = console or Console()
    for key, value in summary.items():
        console.print(f"{key}: {value}")


def run_migrate(path: str | Path, source: str, migrate, console: Console | None = None) -> None:
    console = console or Console()
    report = migrate(path)
    if not report:
        console.print(f"{path}: already up to date")
    for table, (before, after) in report.items():
        console.print(f"{table}: {before} rows ported, {after} after")
