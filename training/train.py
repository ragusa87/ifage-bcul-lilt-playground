import json
import sqlite3
import subprocess
import time
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path

import numpy as np

import data
from config import BASE_MODEL, LABELS, SourceConfig, db_path, run_dir
from privacy import read_private, require_swiss, run_private


@dataclass(frozen=True)
class TrainConfig:
    run: str
    source: str
    export: str
    init: str = BASE_MODEL
    epochs: float = 5
    learning_rate: float = 5e-5
    batch_size: int = 8
    grad_accum: int = 1
    max_steps: int = -1
    warmup_ratio: float = 0.1
    weight_decay: float = 0.01
    seed: int = 42
    workers: int = 2
    freeze_epochs: float = 0
    head_lr: float = 1e-3


def resolve_init(init: str, root: Path) -> tuple[str, bool, dict | None]:
    local = root / "weights" / init
    if (local / "run.json").exists():
        return str(local / "model"), read_private(local), json.loads((local / "run.json").read_text())
    return init, False, None


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def token_metrics(eval_pred) -> dict:
    from seqeval.metrics import classification_report, f1_score

    logits, labels = eval_pred
    predicted = np.argmax(logits, axis=-1)
    true, pred = [], []
    for p_row, l_row in zip(predicted, labels, strict=True):
        keep = l_row != data.IGNORE
        true.append([LABELS[i] for i in l_row[keep]])
        pred.append([LABELS[i] for i in p_row[keep]])
    report = classification_report(true, pred, output_dict=True, zero_division=0)
    fields = {f"f1_{k.lower()}": v["f1-score"] for k, v in report.items() if k in ("TITLE", "AUTHOR", "DATE")}
    return {"f1": f1_score(true, pred, zero_division=0), **fields}


def set_backbone_trainable(model, trainable: bool) -> None:
    for param in model.lilt.parameters():
        param.requires_grad = trainable


def train(cfg: TrainConfig, source: SourceConfig, root: Path) -> Path:
    import torch
    from transformers import LiltForTokenClassification, Trainer, TrainingArguments, set_seed

    init_path, init_private, init_run = resolve_init(cfg.init, root)
    private = run_private([source], init_private)
    require_swiss(private, f"training {cfg.run}")
    out = run_dir(root, cfg.run)
    if (out / "run.json").exists():
        raise FileExistsError(f"{out} already holds a trained run; pick another name")
    set_seed(cfg.seed)
    with sqlite3.connect(db_path(root, source)) as conn:
        train_files = data.export_files(conn, source, cfg.export, root, ("train",))
        val_files = data.export_files(conn, source, cfg.export, root, ("val",))
        version = conn.execute("SELECT input_version FROM exports WHERE source = ? AND name = ?",
                               (source.name, cfg.export)).fetchone()[0]
    if not train_files or not val_files:
        raise ValueError(f"export {cfg.export} has {len(train_files)} train and {len(val_files)} val files built")
    train_set, val_set = data.WindowDataset(train_files), data.WindowDataset(val_files)
    model = LiltForTokenClassification.from_pretrained(
        init_path, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)),
        label2id={label: i for i, label in enumerate(LABELS)})
    steps = cfg.max_steps > 0
    bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    common = dict(
        max_steps=cfg.max_steps, per_device_train_batch_size=cfg.batch_size,
        per_device_eval_batch_size=cfg.batch_size * 2, gradient_accumulation_steps=cfg.grad_accum,
        warmup_ratio=cfg.warmup_ratio, weight_decay=cfg.weight_decay, seed=cfg.seed, data_seed=cfg.seed, bf16=bf16,
        logging_steps=50, report_to=["tensorboard"], logging_dir=str(out / "logs"),
        dataloader_num_workers=cfg.workers, remove_unused_columns=False,
    )
    collator = partial(data.collate, pad_id=model.config.pad_token_id)
    started = time.monotonic()
    if cfg.freeze_epochs > 0:
        set_backbone_trainable(model, False)
        head_args = TrainingArguments(output_dir=str(out / "checkpoints" / "head"), num_train_epochs=cfg.freeze_epochs,
                                      learning_rate=cfg.head_lr, eval_strategy="no", save_strategy="no", **common)
        Trainer(model=model, args=head_args, train_dataset=train_set, data_collator=collator).train()
        set_backbone_trainable(model, True)
    args = TrainingArguments(
        output_dir=str(out / "checkpoints"), num_train_epochs=cfg.epochs, learning_rate=cfg.learning_rate,
        eval_strategy="steps" if steps else "epoch", save_strategy="steps" if steps else "epoch",
        eval_steps=cfg.max_steps if steps else None, save_steps=cfg.max_steps if steps else None,
        load_best_model_at_end=True, metric_for_best_model="f1", save_total_limit=2, **common,
    )
    trainer = Trainer(model=model, args=args, train_dataset=train_set, eval_dataset=val_set,
                      data_collator=collator, compute_metrics=token_metrics)
    trainer.train()
    metrics = trainer.evaluate()
    trainer.save_model(str(out / "model"))
    meta = {
        "run": cfg.run, "private": private, "source": source.name, "export": cfg.export, "input_version": version,
        "init": cfg.init, "init_run": init_run and {k: init_run.get(k) for k in ("run", "source", "export", "private")},
        "config": asdict(cfg), "labels": list(LABELS), "git_commit": git_commit(),
        "train": {"documents": len(train_files), "windows": len(train_set)},
        "val": {"documents": len(val_files), "windows": len(val_set), **metrics},
        "seconds": round(time.monotonic() - started), "device": torch.cuda.get_device_name() if torch.cuda.is_available() else "cpu",
    }
    (out / "run.json").write_text(json.dumps(meta, indent=2, sort_keys=True))
    return out
