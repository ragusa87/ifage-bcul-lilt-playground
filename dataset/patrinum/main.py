import argparse
import json
import os
from pathlib import Path

from rich.console import Console

from ifage_common import cli
from ifage_common.http import Fetcher
from ifage_common.progress import make_progress
import download
import harvest
import store

DEFAULT_DB = str(Path(__file__).parent / "patrinum.db")
USER_AGENT = "bcul-ifage-harvester/0.1 (research dataset)"
CRAWL_DELAY = 5.0
console = Console()


def token_header() -> dict[str, str]:
    return {"Authorization": f"Token {os.environ['PATRINUM_TOKEN']}"}


def cmd_harvest(args) -> None:
    config = harvest.HarvestConfig(collection=args.collection, max_pages=args.max_pages)
    fetcher = Fetcher(USER_AGENT, token_header(), delay=args.delay, backoff=5.0, timeout=120.0)
    conn = store.connect(args.db)
    with make_progress(console) as progress:
        task = progress.add_task("records", total=None)

        def on_page(pages, total_records, outcome):
            progress.update(task, total=total_records, completed=sum(outcome.values()), description=f"page {pages}")

        outcome = harvest.run(conn, fetcher.get_bytes, config, on_page)
    console.print(f"done: {dict(outcome)}")


def cmd_download(args) -> None:
    if args.workers != 1:
        console.print("[yellow]Patrinum asks for one request every 5 s: using --workers 1")
        args.workers = 1
    conn = store.connect(args.db)
    born_digital = {"yes": True, "no": False}.get(args.born_digital)
    config = cli.download_config(args, filters=download.filters(born_digital))
    fetcher = cli.fetcher(args, USER_AGENT, token_header())
    cli.run_download(conn, "patrinum", args, download.fetch(fetcher.get_bytes), config, console=console)


def cmd_reparse(args) -> None:
    console.print(dict(harvest.reparse(store.connect(args.db))))


def cmd_stats(args) -> None:
    console.print(json.dumps(store.summary(store.connect(args.db)), indent=2))


def cmd_migrate(args) -> None:
    cli.run_migrate(args.db, "patrinum", store.migrate, console)
    console.print(f"pdf links rebuilt from raw MARC: {dict(harvest.reparse(store.connect(args.db)))}")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Patrinum (TIND) DLN monograph harvester and PDF downloader")
    sub = root.add_subparsers(dest="command", required=True)

    h = sub.add_parser("harvest", help="harvest the MARCXML of a TIND collection through the API")
    h.add_argument("--db", default=DEFAULT_DB)
    h.add_argument("--collection", default=harvest.DEFAULT_COLLECTION)
    h.add_argument("--delay", type=float, default=CRAWL_DELAY, help="seconds before each request (robots.txt Crawl-Delay)")
    h.add_argument("--max-pages", type=int, help="stop after this many pages (100 records each), without pruning")
    h.set_defaults(func=cmd_harvest)

    d = sub.add_parser("download", help="download PDFs into $IFAGE_DATA_DIR/patrinum/pdf as <recid>-<n>.pdf (local only)")
    d.add_argument("--db", default=DEFAULT_DB)
    cli.add_download_args(d, delay=CRAWL_DELAY, workers=1)
    d.add_argument("--born-digital", choices=("yes", "no"), help="only born-digital PDFs, or only scans")
    d.set_defaults(func=cmd_download)

    r = sub.add_parser("reparse", help="re-apply the filter and parser to stored raw records")
    r.add_argument("--db", default=DEFAULT_DB)
    r.set_defaults(func=cmd_reparse)

    s = sub.add_parser("stats", help="print counts and field coverage (no record content)")
    s.add_argument("--db", default=DEFAULT_DB)
    s.set_defaults(func=cmd_stats)

    m = sub.add_parser("migrate", help="port patrinum.db to the shared schema (writes patrinum-pre-migrate.db first)")
    m.add_argument("--db", default=DEFAULT_DB)
    m.set_defaults(func=cmd_migrate)
    return root


if __name__ == "__main__":
    arguments = parser().parse_args()
    arguments.func(arguments)
