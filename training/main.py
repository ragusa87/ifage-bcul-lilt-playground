import argparse
import json

from rich.console import Console

import bench
import config
import evaluate
import fetch
import run
import train
import weights
from privacy import PrivacyError
from report import print_metrics


def parser(sources: list[str]) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="LiLT training on per-document model-input files")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("data-pull", help="download a source DB and the model-input files of one export")
    d.add_argument("source", choices=sources)
    d.add_argument("export")
    c = sub.add_parser("db-local", help="snapshot the repo's source DB instead of pulling it (machine that built it)")
    c.add_argument("source", choices=sources)
    t = sub.add_parser("train", help="fine-tune LiLT on an export's train split, keep the best checkpoint on val")
    run.add_train_options(t, sources)
    e = sub.add_parser("eval", help="extract fields on a split and score them against the DB labels")
    e.add_argument("run")
    e.add_argument("--source", choices=sources, required=True)
    e.add_argument("--export", required=True)
    e.add_argument("--split", choices=("val", "test"), default="test")
    b = sub.add_parser("bench", help="time inference per document on a split (model-input files to fields)")
    b.add_argument("run")
    b.add_argument("--source", choices=sources, required=True)
    b.add_argument("--export", required=True)
    b.add_argument("--split", choices=("train", "val", "test"), default="test")
    b.add_argument("--limit", type=int, default=100)
    b.add_argument("--batch-size", type=int, default=16)
    b.add_argument("--device", choices=("cpu", "cuda"))
    b.add_argument("--threads", type=int)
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


def cmd_db_local(args, sources, root, console: Console) -> int:
    console.print(f"copied to {fetch.copy_local_db(sources[args.source], root)}")
    return 0


def cmd_train(args, sources, root, console: Console) -> int:
    out = train.train(run.train_config(args), sources[args.source], root)
    console.print(f"run {args.run} saved to {out}")
    return 0


def cmd_eval(args, sources, root, console: Console) -> int:
    print_metrics(console, evaluate.evaluate(args.run, sources[args.source], args.export, args.split, root))
    return 0


def cmd_bench(args, sources, root, console: Console) -> int:
    console.print_json(json.dumps(bench.bench(args.run, sources[args.source], args.export, args.split, root,
                                              args.limit, args.batch_size, args.device, args.threads)))
    return 0


def cmd_weights_push(args, sources, root, console: Console) -> int:
    console.print(f"pushed {args.run} to {weights.push(args.run, root)}")
    return 0


def cmd_weights_pull(args, sources, root, console: Console) -> int:
    console.print(f"pulled {args.run} to {weights.pull(args.run, root, args.private)}")
    return 0


COMMANDS = {"data-pull": cmd_data_pull, "db-local": cmd_db_local, "train": cmd_train, "eval": cmd_eval, "bench": cmd_bench, "weights-push": cmd_weights_push, "weights-pull": cmd_weights_pull}


def main(argv: list[str] | None = None) -> int:
    sources = config.load_sources()
    args = parser(sorted(sources)).parse_args(argv)
    console = Console()
    try:
        return COMMANDS[args.command](args, sources, config.data_dir(), console)
    except (PrivacyError, config.ConfigError, FileNotFoundError, FileExistsError, ValueError) as error:
        console.print(f"[red]{error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
