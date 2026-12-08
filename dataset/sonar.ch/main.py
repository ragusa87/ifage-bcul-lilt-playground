import argparse
import json
from pathlib import Path

from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn
from rich.table import Table

import harvest
import store
from dashboard import create_app
from http_client import Fetcher

HERE = Path(__file__).parent
DEFAULT_DB = str(HERE / "sonar.db")


def cmd_harvest(args) -> None:
    config = harvest.HarvestConfig(
        workers=args.workers,
        article_quotas={"fre": args.articles_fr, "ger": args.articles_de, "ita": args.articles_it},
        seed=args.seed,
        limit=args.limit,
        refresh=args.refresh,
    )
    fetcher = Fetcher(delay=args.delay)
    conn = store.connect(args.db)
    columns = (TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), TimeElapsedColumn())
    with Progress(*columns) as progress:
        summary = harvest.run(conn, fetcher.get_json, fetcher.get_bytes, config, progress)
    table = Table("slice", "API total", "kept", "skipped")
    for name, row in summary.items():
        if name != "swisscovery":
            table.add_row(name, str(row["total"]), str(row["kept"]), json.dumps(row["skipped"]))
    console = Console()
    console.print(table)
    console.print(f"swisscovery: {summary['swisscovery']}")
    console.print(f"documents in DB: {store.count(conn, store.Filters())}")


def cmd_serve(args) -> None:
    create_app(args.db, args.pdf_dir).run(host=args.host, port=args.port, debug=args.debug)


def cmd_reparse(args) -> None:
    print(f"reparsed {harvest.reparse(store.connect(args.db))} documents")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="SONAR harvester and dashboard")
    sub = root.add_subparsers(dest="command", required=True)

    h = sub.add_parser("harvest", help="harvest SONAR metadata and swisscovery MARCXML")
    h.add_argument("--db", default=DEFAULT_DB)
    h.add_argument("--workers", type=int, default=4)
    h.add_argument("--delay", type=float, default=0.1, help="seconds before each request, per worker")
    h.add_argument("--articles-fr", type=int, default=1000)
    h.add_argument("--articles-de", type=int, default=300)
    h.add_argument("--articles-it", type=int, default=200)
    h.add_argument("--seed", type=int, default=42)
    h.add_argument("--limit", type=int, help="smoke run: keep about this many documents, spread over all slices")
    h.add_argument("--refresh", action="store_true", help="re-harvest slices already finished")
    h.set_defaults(func=cmd_harvest)

    s = sub.add_parser("serve", help="run the dashboard")
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--pdf-dir", default=str(HERE / "pdfs"))
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=5000)
    s.add_argument("--debug", action="store_true")
    s.set_defaults(func=cmd_serve)

    r = sub.add_parser("reparse", help="rebuild documents from raw_records")
    r.add_argument("--db", default=DEFAULT_DB)
    r.set_defaults(func=cmd_reparse)
    return root


if __name__ == "__main__":
    arguments = parser().parse_args()
    arguments.func(arguments)
