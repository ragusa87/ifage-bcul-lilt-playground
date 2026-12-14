import argparse
import os
from pathlib import Path

from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn

from ifage_common import datadir
import download
import harvest
import store
from hf_source import HfShards
from http_client import Fetcher

HERE = Path(__file__).parent
DEFAULT_DB = str(HERE / "doab.db")
console = Console()
COLUMNS = (TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), TimeElapsedColumn())
DOWNLOAD_COLUMNS = (*COLUMNS, TextColumn("[red]{task.fields[errors]} errors"))


def cmd_harvest(args) -> None:
    conn = store.connect(args.db)
    shards = HfShards()
    with Progress(*COLUMNS, console=console) as progress:
        summary = harvest.run(conn, shards.paths(), shards.read, refresh=args.refresh, limit=args.limit, progress=progress)
    console.print(f"shards harvested: {len(summary)}, documents in DB: {store.stats(conn)['documents']}")


def cmd_download(args) -> None:
    try:
        root = datadir.resolve(args.data_dir)
    except datadir.DataDirError as error:
        raise SystemExit(f"error: {error}") from None
    config = download.DownloadConfig(
        workers=args.workers,
        limit=args.limit,
        per_language=args.per_language,
        per_publisher=args.per_publisher,
        languages=[] if args.languages == "all" else args.languages.split(","),
        commercial_only=not args.any_license,
        seed=args.seed,
        retry=args.retry,
    )
    conn = store.connect(args.db)
    with Progress(*DOWNLOAD_COLUMNS, console=console) as progress:
        outcome = download.run(conn, root, Fetcher(delay=args.delay, timeout=args.timeout, retries=args.retries).get_bytes, config, progress)
    console.print(f"PDFs in {download.pdf_dir(root)}: ok {outcome['ok']}, errors {outcome['error']}")


def cmd_stats(args) -> None:
    summary = store.stats(store.connect(args.db))
    for key, value in summary.items():
        console.print(f"{key}: {value}")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="DOAB metadata harvester and PDF downloader")
    sub = root.add_subparsers(dest="command", required=True)

    h = sub.add_parser("harvest", help="read DOAB metadata columns from Hugging Face (no page images)")
    h.add_argument("--db", default=DEFAULT_DB)
    h.add_argument("--limit", type=int, help="harvest at most this many new shards")
    h.add_argument("--refresh", action="store_true", help="re-read shards already harvested")
    h.set_defaults(func=cmd_harvest)

    d = sub.add_parser("download", help="download a sample of PDFs into $IFAGE_DATA_DIR/doab/pdf, named by sha256")
    d.add_argument("--db", default=DEFAULT_DB)
    d.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    d.add_argument("--workers", type=int, default=4)
    d.add_argument("--delay", type=float, default=0.5, help="seconds before each request, per worker")
    d.add_argument("--timeout", type=float, default=60.0, help="seconds per request (default: %(default)s)")
    d.add_argument("--retries", type=int, default=4, help="retries on 429/5xx and timeouts (default: %(default)s)")
    d.add_argument("--limit", type=int, help="download at most this many PDFs")
    d.add_argument("--per-language", type=int, help="at most this many PDFs per language, counting earlier runs")
    d.add_argument("--per-publisher", type=int, help="at most this many PDFs per publisher, counting earlier runs")
    d.add_argument(
        "--languages",
        default=",".join(download.DEFAULT_LANGUAGES),
        help="comma-separated MARC codes, or all (default: %(default)s)",
    )
    d.add_argument("--any-license", action="store_true", help="include NC and ND licences")
    d.add_argument("--seed", type=int, default=42)
    d.add_argument("--retry", action="store_true", help="only retry earlier failed downloads; ignores the caps")
    d.set_defaults(func=cmd_download)

    s = sub.add_parser("stats", help="counts by licence and language, download totals")
    s.add_argument("--db", default=DEFAULT_DB)
    s.set_defaults(func=cmd_stats)
    return root


if __name__ == "__main__":
    arguments = parser().parse_args()
    arguments.func(arguments)
