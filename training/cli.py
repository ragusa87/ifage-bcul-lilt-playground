"""One sub-command per `just training` recipe."""
import argparse
import json
import sqlite3

from rich.console import Console
from rich.progress import track

import core
import hub
import storage
import tools
import train

SPLITS = {"train": ("train",), "val": ("val",), "test": ("test",), "all": train.SPLITS}


def add_config_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("config", help="name of a file in training/configs (or a path to a .toml)")
    for name, knob in core.KNOBS.items():
        if name == "config":
            continue
        flag = f"--{name.replace('_', '-')}"
        if isinstance(knob.default, tuple):
            p.add_argument(flag, dest=name, action="append", help=knob.metadata["help"])
        else:
            p.add_argument(flag, dest=name, type=type(knob.default), help=knob.metadata["help"])


def config_from(args: argparse.Namespace) -> core.Config:
    return core.load_config(args.config, {name: getattr(args, name) for name in core.KNOBS if name != "config"})


def parser(sources: list[str]) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="LiLT training on per-document model-input files")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("data-pull", help="download a source DB and the model-input files of one export")
    d.add_argument("source", choices=sources)
    d.add_argument("export")
    c = sub.add_parser("db-local", help="snapshot the repo's source DB instead of pulling it")
    c.add_argument("source", choices=sources)
    t = sub.add_parser("train", help="fine-tune with a config, no download, evaluation or upload")
    add_config_options(t)
    r = sub.add_parser("run", help="download, train, evaluate on val, test and outside exports, upload")
    add_config_options(r)
    r.add_argument("--skip-pull", action="store_true", help="reuse the DB and files already downloaded")
    r.add_argument("--no-push", action="store_true", help="keep the weights local only")
    e = sub.add_parser("eval", help="score a run's extracted fields against the DB labels")
    e.add_argument("run")
    e.add_argument("--source", choices=sources, help="default: the run's training source")
    e.add_argument("--export", help="default: the run's training export")
    e.add_argument("--split", choices=sorted(SPLITS), default="test")
    e.add_argument("--outside", action="append", default=[], help="also score source:export, all splits")
    e.add_argument("--limit", type=int)
    e.add_argument("--reviewed", action="store_true", help="score only hand-checked documents, against their labels")
    b = sub.add_parser("bench", help="time inference per document on a split (model-input files to fields)")
    b.add_argument("run")
    b.add_argument("--source", choices=sources, required=True)
    b.add_argument("--export", required=True)
    b.add_argument("--split", choices=("train", "val", "test"), default="test")
    b.add_argument("--limit", type=int, default=100)
    b.add_argument("--batch-size", type=int, default=16)
    b.add_argument("--device", choices=("cpu", "cuda"))
    b.add_argument("--threads", type=int, default=4)
    a = sub.add_parser("baseline", help="regex year baseline, scored like the model")
    a.add_argument("source", choices=sources)
    a.add_argument("export")
    a.add_argument("split", choices=sorted(SPLITS))
    a.add_argument("--limit", type=int)
    a.add_argument("--reviewed", action="store_true", help="score only hand-checked documents, against their labels")
    n = sub.add_parser("label-noise", help="score the catalogue labels against the hand-checked ones")
    n.add_argument("source", choices=sources)
    n.add_argument("export")
    n.add_argument("split", choices=sorted(SPLITS))
    s = sub.add_parser("snapshot", help="copy checkpoint-<step> of a run (even while it trains) into its own run")
    s.add_argument("run")
    s.add_argument("step", type=int)
    s.add_argument("--name", help="default: <run>-step<step>")
    s.add_argument("--wait", type=float, default=0, help="poll every N seconds until the checkpoint is complete")
    pl = sub.add_parser("plot", help="save train/val loss and span F1 curves of a run as curves.png")
    pl.add_argument("run")
    sub.add_parser("experiments", help="write training/EXPERIMENTS.md from every local run.json")
    sub.add_parser("results-snapshot", help="copy the score files of every non-smoke run to training/results")
    rs = sub.add_parser("rescore", help="recompute eval files from their per-document CSVs (adds the strict author score)")
    rs.add_argument("runs", nargs="*", help="default: every local run")
    w = sub.add_parser("weights-push", help="upload a run to the public remote")
    w.add_argument("run")
    w = sub.add_parser("weights-pull", help="download a run")
    w.add_argument("run")
    h = sub.add_parser("hub-export", help="stage a run as a Hugging Face repo with documents.csv, then upload it")
    h.add_argument("run")
    h.add_argument("repo", help="Hugging Face repo id, e.g. user/ifage-lilt-baseline")
    h.add_argument("--public", action="store_true", help="create the repo public (default private)")
    h.add_argument("--no-upload", action="store_true", help="stage and check only, under $IFAGE_DATA_DIR/hub/<run>")
    return p


def cmd_data_pull(args, sources, root, console):
    result = storage.pull_export(sources[args.source], args.export, root)
    if result.mismatched:
        console.print(f"[red]{len(result.mismatched)} of {result.files} files missing or with a wrong sha256")
        return 1
    console.print(f"{result.files} files of {args.source}/{args.export} verified under {root}")


def cmd_db_local(args, sources, root, console):
    console.print(f"copied to {storage.copy_local_db(sources[args.source], root)}")


def cmd_train(args, sources, root, console):
    train.run(config_from(args), root, sources, console, pull=None, push=None, score=False)


def cmd_run(args, sources, root, console):
    train.run(config_from(args), root, sources, console, pull=None if args.skip_pull else storage.pull_export,
              push=None if args.no_push else storage.push_weights)


def cmd_eval(args, sources, root, console):
    out = core.run_dir(root, args.run)
    meta = core.read_run(out)
    model = core.load_model(out).to("cuda" if core.torch.cuda.is_available() else "cpu")
    source, export = args.source or meta.get("source"), args.export or meta.get("export")
    if not source or not export:
        raise core.ConfigError(f"{args.run}/run.json names no source or export; pass --source and --export")
    targets = [(source, export, SPLITS[args.split])]
    targets += [(*o.split(":", 1), train.SPLITS) for o in args.outside]
    for source, export, splits in targets:
        train.print_metrics(console, core.evaluate(model, args.run, sources[source], export, splits, root, out,
                                                   args.limit, progress=tracker(console), reviewed=args.reviewed))


def cmd_bench(args, sources, root, console):
    console.print_json(json.dumps(tools.bench(args.run, sources[args.source], args.export, args.split, root,
                                              args.limit, args.batch_size, args.device, args.threads)))


def cmd_baseline(args, sources, root, console):
    train.print_metrics(console, tools.baseline(sources[args.source], args.export, SPLITS[args.split], root,
                                                args.limit, args.reviewed))


def cmd_label_noise(args, sources, root, console):
    train.print_metrics(console, tools.label_noise(sources[args.source], args.export, SPLITS[args.split], root))


def tracker(console):
    return lambda items, description: track(items, description=description, console=console)


def cmd_snapshot(args, sources, root, console):
    console.print(f"copied to {tools.snapshot(root, args.run, args.step, args.name, args.wait)}")


def cmd_plot(args, sources, root, console):
    console.print(f"saved {tools.plot(core.run_dir(root, args.run))}")


def cmd_experiments(args, sources, root, console):
    path = core.ROOT / "training" / "EXPERIMENTS.md"
    path.write_text(tools.experiments(root, core.load_config("baseline")))
    console.print(f"wrote {path}")


def cmd_results_snapshot(args, sources, root, console):
    copied = tools.results_snapshot(root, core.ROOT / "training" / "results")
    console.print(f"copied {len(copied)} files to {core.ROOT / 'training' / 'results'}")


def cmd_rescore(args, sources, root, console):
    folders = [core.run_dir(root, r) for r in args.runs] or tools.runs(root)
    for folder in folders:
        for path in sorted(folder.glob("eval-*.json")):
            source = sources.get(json.loads(path.read_text()).get("source"))
            summary, note = core.rescore_file(path, source, root) if source else (None, "unknown source")
            author = (summary or {}).get("author") or {}
            detail = (f"author {author['accuracy']:.3f}, exact {author['exact']:.3f}, name precision "
                      f"{author['name_precision'] or 0:.3f}, recall {author['name_recall']:.3f}") if "exact" in author else ""
            console.print(f"{folder.name}/{path.name}: {note} {detail}")


def cmd_weights_push(args, sources, root, console):
    console.print(f"pushed {args.run} to {storage.push_weights(args.run, root)}")


def cmd_weights_pull(args, sources, root, console):
    console.print(f"pulled {args.run} to {storage.pull_weights(args.run, root)}")


def cmd_hub_export(args, sources, root, console):
    folder = core.run_dir(root, args.run)
    meta = core.read_run(folder)
    source = sources[meta["source"]]
    with sqlite3.connect(f"file:{core.db_path(root, source)}?mode=ro", uri=True) as conn:
        rows = hub.document_rows(conn, source.name, meta["export"], args.run)
        tokenizer = json.loads(conn.execute("SELECT params FROM exports WHERE source = ? AND name = ?",
                                            (source.name, meta["export"])).fetchone()[0])["tokenizer"]
    staged = hub.stage(folder, root / "hub" / args.run, rows, tokenizer, args.repo)
    console.print(f"staged {staged}: {len(rows)} documents {hub.split_counts(rows)}, "
                  f"logit gap {hub.check_same_logits(folder, staged):.1e}")
    if not args.no_upload:
        console.print(f"uploaded to {hub.hub_upload(staged, args.repo, private=not args.public)}")


COMMANDS = {"data-pull": cmd_data_pull, "db-local": cmd_db_local, "train": cmd_train, "run": cmd_run,
            "eval": cmd_eval, "bench": cmd_bench, "baseline": cmd_baseline, "label-noise": cmd_label_noise, "snapshot": cmd_snapshot, "plot": cmd_plot,
            "experiments": cmd_experiments, "results-snapshot": cmd_results_snapshot, "rescore": cmd_rescore, "weights-push": cmd_weights_push,
            "weights-pull": cmd_weights_pull, "hub-export": cmd_hub_export}


def main(argv: list[str] | None = None) -> int:
    sources = core.load_sources()
    args = parser(sorted(sources)).parse_args(argv)
    console = Console()
    try:
        return COMMANDS[args.command](args, sources, core.data_dir(), console) or 0
    except (core.ConfigError, FileNotFoundError, FileExistsError, ValueError, KeyError) as error:
        console.print(f"[red]{error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
