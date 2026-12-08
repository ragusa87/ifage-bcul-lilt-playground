import argparse
import json
from pathlib import Path

import harvest
import store
from http_client import Fetcher

DEFAULT_DB = str(Path(__file__).parent / "patrinum.db")


def print_page(pages: int, complete_size: int | None, total) -> None:
    print(f"page {pages} (set size {complete_size}): {dict(total)}", flush=True)


def cmd_harvest(args) -> None:
    config = harvest.HarvestConfig(set_spec=args.set, max_pages=args.max_pages, restart=args.restart)
    conn = store.connect(args.db)
    outcome = harvest.run(conn, Fetcher(delay=args.delay).get_bytes, config, print_page)
    print(f"done: {dict(outcome)}")


def cmd_reparse(args) -> None:
    print(dict(harvest.reparse(store.connect(args.db))))


def cmd_stats(args) -> None:
    print(json.dumps(store.summary(store.connect(args.db)), indent=2))


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Patrinum (TIND) DLN monograph harvester")
    sub = root.add_subparsers(dest="command", required=True)

    h = sub.add_parser("harvest", help="harvest MARCXML over OAI-PMH and keep BCUL DLN books")
    h.add_argument("--db", default=DEFAULT_DB)
    h.add_argument("--set", default=harvest.DEFAULT_SET)
    h.add_argument("--delay", type=float, default=5.0, help="seconds before each request (robots.txt Crawl-Delay)")
    h.add_argument("--max-pages", type=int, help="stop after this many OAI pages (100 records each)")
    h.add_argument("--restart", action="store_true", help="ignore a saved resumption token")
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
