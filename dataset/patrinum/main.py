import argparse
import json
import os
from pathlib import Path

import harvest
import store
from http_client import Fetcher

DEFAULT_DB = str(Path(__file__).parent / "patrinum.db")


def print_page(pages: int, total_records: int | None, total) -> None:
    print(f"page {pages} (collection size {total_records}): {dict(total)}", flush=True)


def cmd_harvest(args) -> None:
    config = harvest.HarvestConfig(collection=args.collection, max_pages=args.max_pages)
    fetcher = Fetcher(delay=args.delay, headers={"Authorization": f"Token {os.environ['PATRINUM_TOKEN']}"})
    conn = store.connect(args.db)
    outcome = harvest.run(conn, fetcher.get_bytes, config, print_page)
    print(f"done: {dict(outcome)}")


def cmd_reparse(args) -> None:
    print(dict(harvest.reparse(store.connect(args.db))))


def cmd_stats(args) -> None:
    print(json.dumps(store.summary(store.connect(args.db)), indent=2))


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Patrinum (TIND) DLN monograph harvester")
    sub = root.add_subparsers(dest="command", required=True)

    h = sub.add_parser("harvest", help="harvest the MARCXML of a TIND collection through the API")
    h.add_argument("--db", default=DEFAULT_DB)
    h.add_argument("--collection", default=harvest.DEFAULT_COLLECTION)
    h.add_argument("--delay", type=float, default=5.0, help="seconds before each request (robots.txt Crawl-Delay)")
    h.add_argument("--max-pages", type=int, help="stop after this many pages (100 records each), without pruning")
    h.set_defaults(func=cmd_harvest)

    r = sub.add_parser("reparse", help="re-apply the filter and parser to stored raw records")
    r.add_argument("--db", default=DEFAULT_DB)
    r.set_defaults(func=cmd_reparse)

    s = sub.add_parser("stats", help="print counts and field coverage (no record content)")
    s.add_argument("--db", default=DEFAULT_DB)
    s.set_defaults(func=cmd_stats)
    return root


if __name__ == "__main__":
    arguments = parser().parse_args()
    arguments.func(arguments)
