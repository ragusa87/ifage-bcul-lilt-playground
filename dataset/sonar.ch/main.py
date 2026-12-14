import argparse
import json
from pathlib import Path

from rich.console import Console
from rich.table import Table

from ifage_common import cli
from ifage_common.http import Fetcher
from ifage_common.progress import make_progress
import download
import harvest
import store

HERE = Path(__file__).parent
DEFAULT_DB = str(HERE / "sonar.db")
USER_AGENT = "sonar-harvester/0.1 (research dataset)"
console = Console()


def cmd_harvest(args) -> None:
    config = harvest.HarvestConfig(
        workers=args.workers,
        article_quotas={"fre": args.articles_fr, "ger": args.articles_de, "ita": args.articles_it},
        seed=args.seed,
        limit=args.limit,
        refresh=args.refresh,
    )
    fetcher = Fetcher(USER_AGENT, delay=args.delay)
    conn = store.connect(args.db)
    with make_progress(console, errors=True) as progress:
        summary = harvest.run(conn, fetcher.get_json, fetcher.get_bytes, config, progress)
    table = Table("slice", "API total", "kept", "skipped")
    for name, row in summary.items():
        if name != "swisscovery":
            table.add_row(name, str(row["total"]), str(row["kept"]), json.dumps(row["skipped"]))
    console.print(table)
    console.print(f"swisscovery: {summary['swisscovery']}")
    console.print(f"documents in DB: {store.stats(conn)['documents']}")


def cmd_download(args) -> None:
    conn = store.connect(args.db)
    config = cli.download_config(args, download.caps(args.per_kind))
    fetcher = cli.fetcher(args, USER_AGENT)
    cli.run_download(conn, "sonar", args, download.fetch(fetcher.get_bytes), config, console=console)
    download.after(conn)


def cmd_reparse(args) -> None:
    console.print(f"reparsed {harvest.reparse(store.connect(args.db))} documents")


def cmd_stats(args) -> None:
    cli.print_summary(store.stats(store.connect(args.db)), console)


def cmd_migrate(args) -> None:
    cli.run_migrate(args.db, "sonar", store.migrate, console)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="SONAR harvester and PDF downloader")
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

    d = sub.add_parser("download", help="download PDFs into $IFAGE_DATA_DIR/sonar.ch/pdf and record size, sha256 and page count")
    d.add_argument("--db", default=DEFAULT_DB)
    cli.add_download_args(d, delay=0.1)
    d.add_argument("--per-kind", type=int, help="at most this many PDFs per document kind, counting earlier runs")
    d.set_defaults(func=cmd_download)

    r = sub.add_parser("reparse", help="rebuild documents from raw_records")
    r.add_argument("--db", default=DEFAULT_DB)
    r.set_defaults(func=cmd_reparse)

    s = sub.add_parser("stats", help="counts by kind and language, download totals, swisscovery MARC coverage")
    s.add_argument("--db", default=DEFAULT_DB)
    s.set_defaults(func=cmd_stats)

    m = sub.add_parser("migrate", help="port sonar.db to the shared schema (writes sonar-pre-migrate.db first)")
    m.add_argument("--db", default=DEFAULT_DB)
    m.set_defaults(func=cmd_migrate)
    return root


if __name__ == "__main__":
    arguments = parser().parse_args()
    arguments.func(arguments)
