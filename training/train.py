"""Fine-tune LiLT on one export, read top to bottom like a notebook (`run` at the end calls each step in order).

1. config     configs/<name>.toml plus command-line overrides (core.Config documents every knob)
2. data       pull the DB and files, then load the train and val windows of the export
3. model      LiLT encoder plus a token head (core.LiltTagger)
4. trainer    Hugging Face Trainer, keeps the best val span F1 checkpoint
5. train      optional head-only phase, then the full fine-tuning
6. evaluate   document-level scores on val, test and each outside export, never pooled
7. save       run.json (full config, git commit, durations, scores), then upload
"""
import sqlite3
import subprocess
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path

import torch
from rich.console import Console
from rich.progress import track
from transformers import EarlyStoppingCallback, Trainer, TrainingArguments, set_seed

import core
import storage
from core import Config, SourceConfig

SPLITS = ("train", "val", "test")


def show_config(cfg: Config, out: Path, console: Console) -> None:
    defaults = Config()
    changed = {k: v for k, v in asdict(cfg).items() if v != getattr(defaults, k) and k not in ("run", "config")}
    console.print(f"run     {cfg.run} (configs/{cfg.config}.toml) -> {out}")
    console.print(f"data    {cfg.source}/{cfg.export}" + (f", outside {', '.join(cfg.outside)}" if cfg.outside else ""))
    console.print(f"changed {changed or 'nothing, all defaults'}")
    console.print(f"device  {device_name()}")


def download(cfg: Config, sources: dict[str, SourceConfig], root: Path, console: Console, pull: Callable) -> None:
    for source, export in [(cfg.source, cfg.export), *cfg.outside_exports()]:
        result = pull(sources[source], export, root)
        if result.mismatched:
            raise ValueError(f"{len(result.mismatched)} of {result.files} {source}/{export} files missing or wrong")
        console.print(f"{source}/{export}: {result.files} files verified")


@dataclass(frozen=True)
class Split:
    train: core.WindowDataset
    val: core.WindowDataset
    train_docs: int
    val_docs: int
    input_version: str


def load_split(cfg: Config, source: SourceConfig, root: Path) -> Split:
    with sqlite3.connect(core.db_path(root, source)) as conn:
        train_files = core.export_files(conn, source, cfg.export, root, ("train",))
        val_files = core.export_files(conn, source, cfg.export, root, ("val",))
        version = core.input_version(conn, source, cfg.export)
    if not train_files or not val_files:
        raise ValueError(f"export {cfg.export} has {len(train_files)} train and {len(val_files)} val files built")
    train_files = core.sample_documents(train_files, cfg.max_docs, cfg.seed)
    val_files = val_files[:cfg.max_eval_docs or None]
    return Split(core.WindowDataset(train_files, cfg.empty_window_ratio, cfg.seed), core.WindowDataset(val_files),
                 len(train_files), len(val_files), version)


def build_model(cfg: Config, root: Path) -> tuple[core.LiltTagger, dict | None]:
    init_path, init_run = core.resolve_init(cfg.init, root)
    return core.build_tagger(init_path, cfg), init_run


def training_args(cfg: Config, out: Path, checkpoints: str, **settings) -> TrainingArguments:
    bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    return TrainingArguments(
        output_dir=str(out / checkpoints), max_steps=cfg.max_steps, per_device_train_batch_size=cfg.batch_size,
        per_device_eval_batch_size=cfg.batch_size * 2, gradient_accumulation_steps=cfg.grad_accum,
        lr_scheduler_type=cfg.lr_scheduler, warmup_ratio=cfg.warmup_ratio, weight_decay=cfg.weight_decay,
        seed=cfg.seed, data_seed=cfg.seed, bf16=bf16, logging_steps=50, report_to=["tensorboard"],
        logging_dir=str(out / "logs"), dataloader_num_workers=cfg.workers, remove_unused_columns=False,
        **settings)


def make_trainer(cfg: Config, model, split: Split, out: Path) -> Trainer:
    by_steps = cfg.max_steps > 0
    args = training_args(
        cfg, out, "checkpoints", num_train_epochs=cfg.epochs, learning_rate=cfg.learning_rate,
        eval_strategy="steps" if by_steps else "epoch", save_strategy="steps" if by_steps else "epoch",
        eval_steps=cfg.max_steps if by_steps else None, save_steps=cfg.max_steps if by_steps else None,
        load_best_model_at_end=True, metric_for_best_model="f1", save_total_limit=2)
    callbacks = [EarlyStoppingCallback(cfg.early_stopping_patience)] if cfg.early_stopping_patience else []
    return Trainer(model=model, args=args, train_dataset=split.train, eval_dataset=split.val,
                   data_collator=partial(core.collate, pad_id=model.config.pad_token_id),
                   compute_metrics=core.token_metrics, callbacks=callbacks)


def train_head(cfg: Config, model, split: Split, out: Path) -> None:
    """Head alone first; a second Trainer because HF builds its optimizer from the parameters requiring grad."""
    if cfg.freeze_epochs <= 0:
        return
    core.set_backbone_trainable(model, False)
    args = training_args(cfg, out, "checkpoints/head", num_train_epochs=cfg.freeze_epochs,
                         learning_rate=cfg.head_lr, eval_strategy="no", save_strategy="no")
    Trainer(model=model, args=args, train_dataset=split.train,
            data_collator=partial(core.collate, pad_id=model.config.pad_token_id)).train()
    core.set_backbone_trainable(model, True)


def train(cfg: Config, trainer: Trainer, split: Split, out: Path) -> dict:
    train_head(cfg, trainer.model, split, out)
    trainer.train()
    metrics = trainer.evaluate()
    trainer.save_model(str(out / "model"))
    trainer.state.save_to_json(str(out / "trainer_state.json"))
    return metrics


def evaluate(cfg: Config, model, sources: dict[str, SourceConfig], root: Path, out: Path,
             console: Console) -> dict:
    scores = {}
    targets = [(cfg.source, cfg.export, (s,)) for s in ("val", "test")]
    targets += [(source, export, SPLITS) for source, export in cfg.outside_exports()]
    for source, export, splits in targets:
        metrics = core.evaluate(model, cfg.run, sources[source], export, splits, root, out, cfg.max_eval_docs or None,
                                progress=lambda items, d: track(items, description=d, console=console))
        print_metrics(console, metrics)
        scores[f"{source}:{export}:{metrics['split']}"] = {f: v["accuracy"] for f, v in metrics["all"].items()}
    return scores


def save_run(cfg: Config, out: Path, split: Split, init_run: dict | None, val: dict, scores: dict,
             durations: dict) -> None:
    meta = {
        "run": cfg.run, "source": cfg.source, "export": cfg.export, "input_version": split.input_version,
        "init": cfg.init, "init_run": init_run and {k: init_run.get(k) for k in ("run", "source", "export")},
        "config": asdict(cfg), "head": cfg.head_config(), "labels": list(core.LABELS), "git_commit": git_commit(),
        "train": {"documents": split.train_docs, "windows": len(split.train), "windows_total": split.train.total},
        "val": {"documents": split.val_docs, "windows": len(split.val), **val}, "scores": scores,
        "seconds": durations.get("train"), "durations": durations, "device": device_name(),
    }
    core.dump(out / "run.json", meta)


def run(cfg: Config, root: Path, sources: dict[str, SourceConfig], console: Console,
        pull: Callable | None = storage.pull_export, push: Callable | None = storage.push_weights,
        score: bool = True) -> Path:
    out = new_run_dir(cfg, root)
    durations = {}

    console.rule("1/7 · Config")
    show_config(cfg, out, console)
    out.mkdir(parents=True, exist_ok=True)
    core.dump(out / STARTED, {"config": asdict(cfg), "git_commit": git_commit()})

    console.rule("2/7 · Data")
    started = time.monotonic()
    if pull:
        download(cfg, sources, root, console, pull)
    split = load_split(cfg, sources[cfg.source], root)
    durations["data"] = round(time.monotonic() - started)
    console.print(f"train {split.train_docs} documents, {len(split.train)} of {split.train.total} windows; "
                  f"val {split.val_docs} documents, {len(split.val)} windows")

    console.rule("3/7 · Model")
    set_seed(cfg.seed)
    model, init_run = build_model(cfg, root)
    console.print(f"{cfg.init} + {cfg.head} head, {sum(p.numel() for p in model.parameters()):,} parameters")

    console.rule("4/7 · Trainer")
    trainer = make_trainer(cfg, model, split, out)

    console.rule("5/7 · Train")
    started = time.monotonic()
    val = train(cfg, trainer, split, out)
    durations["train"] = round(time.monotonic() - started)
    console.print(f"best checkpoint saved to {out / 'model'}, val span F1 {val.get('eval_f1', 0):.3f}")

    console.rule("6/7 · Evaluate")
    started = time.monotonic()
    scores = evaluate(cfg, trainer.model, sources, root, out, console) if score else {}
    durations["evaluate"] = round(time.monotonic() - started)

    console.rule("7/7 · Save")
    save_run(cfg, out, split, init_run, val, scores, durations)
    console.print(f"local   {out}")
    if push:
        console.print(f"remote  {push(cfg.run, root)}")
    return out


STARTED = "run-started.json"


def new_run_dir(cfg: Config, root: Path) -> Path:
    out = core.run_dir(root, cfg.run)
    if (out / "run.json").exists():
        raise FileExistsError(f"{out} already holds a trained run; pick another name with --run")
    return out


def print_metrics(console: Console, metrics: dict) -> None:
    for subset in ("all", "pinned"):
        for field, values in metrics[subset].items():
            if values["labelled"]:
                console.print(f"{metrics['source']}/{metrics['export']} {metrics['split']:4} {subset:6} {field:6} "
                              f"accuracy {values['accuracy']:.3f}  precision {values['precision'] or 0:.3f}  "
                              f"({values['correct']}/{values['labelled']})")


def device_name() -> str:
    return torch.cuda.get_device_name() if torch.cuda.is_available() else "cpu"


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True,
                              cwd=core.ROOT).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
