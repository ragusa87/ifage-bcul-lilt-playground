import argparse

from rich.console import Console

import config
import fetch
import weights
from privacy import PrivacyError


def parser(sources: list[str]) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="LiLT training on per-document model-input files")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("data-pull", help="download a source DB and the model-input files of one export")
    d.add_argument("source", choices=sources)
    d.add_argument("export")
    w = sub.add_parser("weights-push", help="upload a run (public or private remote from its run.json)")
    w.add_argument("run")
    w = sub.add_parser("weights-pull", help="download a run")
    w.add_argument("run")
    w.add_argument("--private", action="store_true", help="from the encrypted private remote (Swiss host only)")
    return p


def cmd_data_pull(args, sources, root, console: Console) -> int:
    result = fetch.pull_export(sources[args.source], args.export, root)
    if result.mismatched:
        console.print(f"[red]{len(result.mismatched)} of {result.files} files missing or with a wrong sha256")
        return 1
    console.print(f"{result.files} files of {args.source}/{args.export} verified under {root}")
    return 0


def cmd_weights_push(args, sources, root, console: Console) -> int:
    console.print(f"pushed {args.run} to {weights.push(args.run, root)}")
    return 0


def cmd_weights_pull(args, sources, root, console: Console) -> int:
    console.print(f"pulled {args.run} to {weights.pull(args.run, root, args.private)}")
    return 0


COMMANDS = {"data-pull": cmd_data_pull, "weights-push": cmd_weights_push, "weights-pull": cmd_weights_pull}


def main(argv: list[str] | None = None) -> int:
    sources = config.load_sources()
    args = parser(sorted(sources)).parse_args(argv)
    console = Console()
    try:
        return COMMANDS[args.command](args, sources, config.data_dir(), console)
    except (PrivacyError, config.ConfigError, FileNotFoundError, ValueError) as error:
        console.print(f"[red]{error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
