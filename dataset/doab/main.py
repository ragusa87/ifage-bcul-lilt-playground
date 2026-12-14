import argparse
from pathlib import Path

from rich.console import Console

from ifage_common import cli
from ifage_common.progress import make_progress
import download
import harvest
import store
from hf_source import HfShards

HERE = Path(__file__).parent
DEFAULT_DB = str(HERE / "doab.db")
USER_AGENT = "doab-harvester/0.1 (research dataset)"
console = Console()


def cmd_harvest(args) -> None:
    conn = store.connect(args.db)
    shards = HfShards()
    with make_progress(console) as progress:
        summary = harvest.run(conn, shards.paths(), shards.read, refresh=args.refresh, limit=args.limit, progress=progress)
    console.print(f"shards harvested: {len(summary)}, documents in DB: {store.stats(conn)['documents']}")


def cmd_download(args) -> None:
    languages = [] if args.languages == "all" else args.languages.split(",")
    config = cli.download_config(args, download.caps(args.per_language, args.per_publisher),
                                 download.filters(languages, not args.any_license))
    fetcher = cli.fetcher(args, USER_AGENT)
    cli.run_download(store.connect(args.db), "doab", args, download.fetch(fetcher.get_bytes), config, console=console)


def cmd_reparse(args) -> None:
    console.print(f"language changed on {harvest.reparse(store.connect(args.db))} documents")


def cmd_stats(args) -> None:
    cli.print_summary(store.stats(store.connect(args.db)), console)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="DOAB metadata harvester and PDF downloader")
    sub = root.add_subparsers(dest="command", required=True)

    h = sub.add_parser("harvest", help="read DOAB metadata columns from Hugging Face (no page images)")
    h.add_argument("--db", default=DEFAULT_DB)
    h.add_argument("--limit", type=int, help="harvest at most this many new shards")
    h.add_argument("--refresh", action="store_true", help="re-read shards already harvested")
    h.set_defaults(func=cmd_harvest)

    d = sub.add_parser("download", help="download a sample of PDFs into $IFAGE_DATA_DIR/doab/pdf, named by record id")
    d.add_argument("--db", default=DEFAULT_DB)
    cli.add_download_args(d, delay=0.5)
    d.add_argument("--per-language", type=int, default=600,
                   help="at most this many PDFs per language, counting earlier runs; 0 for no cap (default: %(default)s)")
    d.add_argument("--per-publisher", type=int, default=250,
                   help="at most this many PDFs per publisher, counting earlier runs; 0 for no cap (default: %(default)s)")
    d.add_argument("--languages", default=",".join(download.DEFAULT_LANGUAGES),
                   help="comma-separated MARC codes, or all (default: %(default)s)")
    d.add_argument("--any-license", action="store_true", help="include NC and ND licences")
    d.set_defaults(func=cmd_download)

    r = sub.add_parser("reparse", help="re-derive the MARC-based columns (language) from raw_records")
    r.add_argument("--db", default=DEFAULT_DB)
    r.set_defaults(func=cmd_reparse)

    s = sub.add_parser("stats", help="counts by licence and language, download totals")
    s.add_argument("--db", default=DEFAULT_DB)
    s.set_defaults(func=cmd_stats)

    return root


if __name__ == "__main__":
    arguments = parser().parse_args()
    arguments.func(arguments)
