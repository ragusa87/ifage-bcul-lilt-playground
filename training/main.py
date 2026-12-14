import argparse

from rich.console import Console

import config
import evaluate
import fetch
import train
import weights
from privacy import PrivacyError


def parser(sources: list[str]) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="LiLT training on per-document model-input files")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("data-pull", help="download a source DB and the model-input files of one export")
    d.add_argument("source", choices=sources)
    d.add_argument("export")
    c = sub.add_parser("db-local", help="snapshot the repo's source DB instead of pulling it (machine that built it)")
    c.add_argument("source", choices=sources)
    t = sub.add_parser("train", help="fine-tune LiLT on an export's train split, keep the best checkpoint on val")
    t.add_argument("run")
    t.add_argument("--source", choices=sources, required=True)
    t.add_argument("--export", required=True)
    t.add_argument("--init", default=config.BASE_MODEL, help="HF model id, local path, or an earlier run name")
    t.add_argument("--epochs", type=float, default=5)
    t.add_argument("--lr", type=float, default=5e-5)
    t.add_argument("--batch-size", type=int, default=8)
    t.add_argument("--grad-accum", type=int, default=1)
    t.add_argument("--max-steps", type=int, default=-1)
    t.add_argument("--seed", type=int, default=42)
    t.add_argument("--workers", type=int, default=2)
    t.add_argument("--freeze-epochs", type=float, default=0, help="train only the head first, LiLT frozen")
    t.add_argument("--head-lr", type=float, default=1e-3)
    e = sub.add_parser("eval", help="extract fields on a split and score them against the DB labels")
    e.add_argument("run")
    e.add_argument("--source", choices=sources, required=True)
    e.add_argument("--export", required=True)
    e.add_argument("--split", choices=("val", "test"), default="test")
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
    cfg = train.TrainConfig(args.run, args.source, args.export, args.init, args.epochs, args.lr, args.batch_size,
                            args.grad_accum, args.max_steps, seed=args.seed, workers=args.workers,
                            freeze_epochs=args.freeze_epochs, head_lr=args.head_lr)
    out = train.train(cfg, sources[args.source], root)
    console.print(f"run {args.run} saved to {out}")
    return 0


def cmd_eval(args, sources, root, console: Console) -> int:
    metrics = evaluate.evaluate(args.run, sources[args.source], args.export, args.split, root)
    for subset in ("all", "pinned"):
        for field, values in metrics[subset].items():
            if values["labelled"]:
                console.print(f"{subset:6} {field:6} accuracy {values['accuracy']:.3f}  precision "
                              f"{values['precision'] or 0:.3f}  ({values['correct']}/{values['labelled']})")
    return 0


def cmd_weights_push(args, sources, root, console: Console) -> int:
    console.print(f"pushed {args.run} to {weights.push(args.run, root)}")
    return 0


def cmd_weights_pull(args, sources, root, console: Console) -> int:
    console.print(f"pulled {args.run} to {weights.pull(args.run, root, args.private)}")
    return 0


COMMANDS = {"data-pull": cmd_data_pull, "db-local": cmd_db_local, "train": cmd_train, "eval": cmd_eval, "weights-push": cmd_weights_push, "weights-pull": cmd_weights_pull}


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
