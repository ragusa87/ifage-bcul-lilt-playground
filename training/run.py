"""Full training run in five steps: check, download, train, evaluate, save + upload.

just training run stage1 --source sonar --export s1
just training run stage2 --source patrinum --export p1 --init stage1 --freeze-epochs 1
"""
import argparse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console

import config
import evaluate
import fetch
import train
import weights
from config import SourceConfig
from privacy import PrivacyError, require_swiss, run_private
from report import print_metrics

STEPS = 5


@dataclass(frozen=True)
class Steps:
    pull: Callable = fetch.pull_export
    fit: Callable = train.train
    score: Callable = evaluate.evaluate
    upload: Callable = weights.push


def add_train_options(p: argparse.ArgumentParser, sources: list[str]) -> None:
    p.add_argument("run", help="name of the run, also its folder under $IFAGE_DATA_DIR/weights")
    p.add_argument("--source", choices=sources, required=True)
    p.add_argument("--export", required=True)
    p.add_argument("--init", default=config.BASE_MODEL, help="HF model id, local path, or an earlier run name")
    p.add_argument("--epochs", type=float, default=5)
    p.add_argument("--lr", type=float, default=5e-5)
    p.add_argument("--batch-size", type=int, default=8)
    p.add_argument("--grad-accum", type=int, default=1)
    p.add_argument("--max-steps", type=int, default=-1)
    p.add_argument("--freeze-epochs", type=float, default=0, help="train only the head first, LiLT frozen")
    p.add_argument("--head-lr", type=float, default=1e-3)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--workers", type=int, default=2)


def train_config(args: argparse.Namespace) -> train.TrainConfig:
    return train.TrainConfig(args.run, args.source, args.export, args.init, args.epochs, args.lr, args.batch_size,
                             args.grad_accum, args.max_steps, seed=args.seed, workers=args.workers,
                             freeze_epochs=args.freeze_epochs, head_lr=args.head_lr)


def parse_args(argv: list[str] | None, sources: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_train_options(p, sources)
    p.add_argument("--skip-pull", action="store_true", help="reuse the DB and files already downloaded")
    p.add_argument("--no-push", action="store_true", help="keep the weights local only")
    return p.parse_args(argv)


def device_name() -> str:
    import torch

    return torch.cuda.get_device_name() if torch.cuda.is_available() else "cpu (no GPU found)"


def check(args, source: SourceConfig, root: Path, console: Console) -> None:
    _, init_private, _ = train.resolve_init(args.init, root)
    private = run_private([source], init_private)
    require_swiss(private, f"run {args.run}")
    console.print(f"source  {source.name} / export {args.export} ({'private' if private else 'public'})")
    console.print(f"model   {args.init}, {args.epochs:g} epochs at lr {args.lr:g}"
                  + (f", head alone for {args.freeze_epochs:g} epochs first" if args.freeze_epochs else ""))
    console.print(f"device  {device_name()}")
    console.print(f"output  {config.run_dir(root, args.run)}")


def download(args, source: SourceConfig, root: Path, console: Console, steps: Steps) -> None:
    if args.skip_pull:
        console.print("skipped (--skip-pull)")
        return
    result = steps.pull(source, args.export, root)
    if result.mismatched:
        raise ValueError(f"{len(result.mismatched)} of {result.files} files missing or with a wrong sha256")
    console.print(f"{result.files} files verified")


def fit(args, source: SourceConfig, root: Path, console: Console, steps: Steps) -> Path:
    out = steps.fit(train_config(args), source, root)
    console.print(f"best checkpoint saved to {out / 'model'}")
    return out


def score(args, source: SourceConfig, root: Path, console: Console, steps: Steps) -> None:
    for split in ("val", "test"):
        print_metrics(console, steps.score(args.run, source, args.export, split, root))


def save_and_upload(args, out: Path, root: Path, console: Console, steps: Steps) -> None:
    console.print(f"local   {out}")
    if args.no_push:
        console.print("upload skipped (--no-push)")
        return
    console.print(f"remote  {steps.upload(args.run, root)}")


def run(args, source: SourceConfig, root: Path, console: Console, steps: Steps = Steps()) -> Path:
    console.rule(f"Step 1/{STEPS} · Check privacy and settings")
    check(args, source, root, console)

    console.rule(f"Step 2/{STEPS} · Download the DB and the model-input files")
    download(args, source, root, console, steps)

    console.rule(f"Step 3/{STEPS} · Fine-tune LiLT")
    out = fit(args, source, root, console, steps)

    console.rule(f"Step 4/{STEPS} · Evaluate on val and test")
    score(args, source, root, console, steps)

    console.rule(f"Step 5/{STEPS} · Save and upload")
    save_and_upload(args, out, root, console, steps)
    return out


def main(argv: list[str] | None = None) -> int:
    sources = config.load_sources()
    args = parse_args(argv, sorted(sources))
    console = Console()
    try:
        run(args, sources[args.source], config.data_dir(), console)
    except (PrivacyError, config.ConfigError, FileNotFoundError, FileExistsError, ValueError) as error:
        console.print(f"[red]{error}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
