"""Shared pieces of training, evaluation and inference: config, data, model, prediction, scoring."""
import csv
import json
import os
import random
import re
import sqlite3
import tomllib
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from dataclasses import fields as dataclass_fields
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import torch
from rapidfuzz import fuzz
from torch import nn
from transformers import LiltConfig, LiltForTokenClassification
from transformers.modeling_outputs import TokenClassifierOutput
from transformers.models.lilt.modeling_lilt import LiltModel, LiltPreTrainedModel

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(__file__).resolve().parent / "configs"
SOURCES_TOML = ROOT / "dataset" / "sources.toml"
DATA_DIR_VAR = "IFAGE_DATA_DIR"
BASE_MODEL = "nielsr/lilt-xlm-roberta-base"
LABELS = ("O", "B-TITLE", "I-TITLE", "B-AUTHOR", "I-AUTHOR", "B-DATE", "I-DATE")
IGNORE = -100


class ConfigError(RuntimeError):
    pass


# Config

def knob(default, help: str):
    return field(default=default, metadata={"help": help})


@dataclass(frozen=True)
class Config:
    run: str = knob("", "run name, its folder under $IFAGE_DATA_DIR/weights (default: the config name)")
    config: str = knob("", "config file the values came from")
    source: str = knob("sonar", "source DB holding the export (dataset/sources.toml)")
    export: str = knob("s2", "export (split) to train on")
    init: str = knob(BASE_MODEL, "starting weights: Hugging Face id, local path or an earlier run name")
    epochs: float = knob(5.0, "passes over the train windows")
    max_steps: int = knob(-1, "stop after this many optimizer steps (-1: use epochs)")
    batch_size: int = knob(8, "windows per step and device")
    grad_accum: int = knob(1, "steps whose gradients are summed before one update")
    learning_rate: float = knob(5e-5, "peak learning rate of the full fine-tuning")
    lr_scheduler: str = knob("linear", "learning-rate decay after warm-up: linear, cosine or constant")
    warmup_ratio: float = knob(0.1, "share of steps spent raising the learning rate from 0")
    weight_decay: float = knob(0.01, "AdamW weight decay")
    seed: int = knob(42, "seed of weights init, shuffling and sampling")
    workers: int = knob(2, "data loader processes")
    freeze_epochs: float = knob(0.0, "epochs training the head alone (LiLT frozen) before the full fine-tuning")
    head_lr: float = knob(1e-3, "learning rate of the head-only phase")
    early_stopping_patience: int = knob(0, "stop after this many evaluations without a better span F1 (0: off)")
    hidden_dropout: float = knob(0.1, "dropout inside LiLT")
    head: str = knob("linear", "classifier on each token: linear, or mlp (Linear, activation, dropout, Linear)")
    head_hidden: int = knob(256, "width of the mlp head's hidden layer")
    head_activation: str = knob("gelu", "activation of the mlp head: gelu, relu or tanh")
    head_init: str = knob("normal", "init of new head weights: normal (std 0.02), xavier or zeros (last layer)")
    head_dropout: float = knob(0.1, "dropout before each head layer")
    max_docs: int = knob(0, "seeded subset of train documents (0: all)")
    max_eval_docs: int = knob(0, "first documents of val (during training) and of each scored split (0: all)")
    empty_window_ratio: float = knob(1.0, "share of all-O train windows kept; every tagged window is kept")
    outside: tuple[str, ...] = knob((), "other sources scored after training, as source:export (e.g. doab:d2)")

    def __post_init__(self):
        object.__setattr__(self, "outside", tuple(self.outside))
        choices = {"lr_scheduler": ("linear", "cosine", "constant"), "head": ("linear", "mlp"),
                   "head_activation": ("gelu", "relu", "tanh"), "head_init": ("normal", "xavier", "zeros")}
        for name, allowed in choices.items():
            if getattr(self, name) not in allowed:
                raise ConfigError(f"{name} must be one of {', '.join(allowed)}, not {getattr(self, name)!r}")
        if not 0 <= self.empty_window_ratio <= 1:
            raise ConfigError("empty_window_ratio must be between 0 and 1")
        if any(":" not in o for o in self.outside):
            raise ConfigError("outside entries are source:export, e.g. doab:d2")

    def head_config(self) -> dict:
        return {"kind": self.head, "hidden": self.head_hidden, "activation": self.head_activation,
                "dropout": self.head_dropout, "init": self.head_init}

    def outside_exports(self) -> list[tuple[str, str]]:
        return [tuple(o.split(":", 1)) for o in self.outside]


KNOBS = {f.name: f for f in dataclass_fields(Config)}


def config_path(name: str, folder: Path = CONFIG_DIR) -> Path:
    path = Path(name) if name.endswith(".toml") else folder / f"{name}.toml"
    if not path.exists():
        known = ", ".join(sorted(p.stem for p in folder.glob("*.toml")))
        raise ConfigError(f"no config {path}; known: {known}")
    return path


def load_config(name: str, overrides: Mapping[str, object] | None = None, folder: Path = CONFIG_DIR) -> Config:
    path = config_path(name, folder)
    values = {**tomllib.loads(path.read_text()), **{k: v for k, v in (overrides or {}).items() if v is not None}}
    unknown = set(values) - set(KNOBS)
    if unknown:
        raise ConfigError(f"unknown settings {sorted(unknown)} in {path.name}")
    values.setdefault("run", path.stem)
    return Config(**{**values, "config": path.stem})


# Paths and sources

@dataclass(frozen=True)
class SourceConfig:
    name: str
    data_root: str
    remote: str | None
    db_remote: str | None
    labels_table: str
    db: str | None = None

    def input_dir(self, version: str) -> str:
        return f"{self.data_root}/model-input/{version}"

    def remote_input_dir(self, version: str) -> str:
        remote = self.remote or ""
        joiner = "" if remote.endswith((":", "/")) else "/"
        return f"{remote}{joiner}{self.input_dir(version)}"


def load_sources(path: Path = SOURCES_TOML) -> dict[str, SourceConfig]:
    sources = {}
    for name, entry in tomllib.loads(path.read_text()).items():
        if "labels_table" in entry:
            sources[name] = SourceConfig(name, Path(entry["raw_dir"]).parent.as_posix(), entry.get("remote"),
                                         entry.get("db_remote"), entry["labels_table"], entry.get("db"))
    return sources


def data_dir(environ: Mapping[str, str] = os.environ) -> Path:
    value = environ.get(DATA_DIR_VAR)
    if not value or not Path(value).expanduser().is_dir():
        raise ConfigError(f"{DATA_DIR_VAR} must point to an existing directory (see .env.example)")
    return Path(value).expanduser()


def db_path(root: Path, source: SourceConfig) -> Path:
    return root / "training" / f"{source.name}.db"


def run_dir(root: Path, run: str) -> Path:
    if not run or "/" in run or run.startswith("."):
        raise ConfigError(f"invalid run name {run!r}")
    return root / "weights" / run


def read_run(path: Path) -> dict:
    meta = path / "run.json"
    return json.loads(meta.read_text()) if meta.exists() else {}


# Data

GOLD_COLUMNS = frozenset({"title", "subtitle", "authors", "year"})


class LeakError(RuntimeError):
    pass


@dataclass(frozen=True)
class DocFile:
    id: str
    split: str
    path: Path
    pinned: bool


def export_files(conn: sqlite3.Connection, source: SourceConfig, export: str, root: Path,
                 splits: Sequence[str]) -> list[DocFile]:
    marks = ", ".join("?" * len(splits))
    rows = conn.execute(f"SELECT id, split, file, pinned FROM export_documents WHERE source = ? AND export = ? "
                        f"AND status = 'built' AND split IN ({marks}) ORDER BY length(id), id",
                        (source.name, export, *splits)).fetchall()
    return [DocFile(str(i), s, root / f, bool(p)) for i, s, f, p in rows]


def input_version(conn: sqlite3.Connection, source: SourceConfig, export: str) -> str:
    row = conn.execute("SELECT input_version FROM exports WHERE source = ? AND name = ?",
                       (source.name, export)).fetchone()
    if not row:
        raise ValueError(f"export {export} not found for {source.name}")
    return row[0]


def sample_documents(files: Sequence[DocFile], max_docs: int, seed: int) -> list[DocFile]:
    if not max_docs or max_docs >= len(files):
        return list(files)
    keep = set(random.Random(seed).sample(range(len(files)), max_docs))
    return [f for i, f in enumerate(files) if i in keep]


def check_no_labels(path: Path) -> None:
    leaked = GOLD_COLUMNS & set(pq.read_schema(path).names)
    if leaked:
        raise LeakError(f"{path.name} carries document labels {sorted(leaked)}; rebuild the export")


def read_windows(path: Path) -> list[dict]:
    check_no_labels(path)
    table = pq.read_table(path, columns=["id", "page", "windows"]).to_pylist()
    return [{"id": row["id"], "page": row["page"], "window": index, **window}
            for row in table for index, window in enumerate(row["windows"])]


def read_words(path: Path) -> dict[int, list[str]]:
    check_no_labels(path)
    return {r["page"]: r["words"] for r in pq.read_table(path, columns=["page", "words"]).to_pylist()}


def compact(window: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return (np.asarray(window["input_ids"], dtype=np.int32), np.asarray(window["bbox"], dtype=np.int16),
            np.asarray(window["labels"], dtype=np.int16))


def is_tagged(labels: np.ndarray) -> bool:
    return bool(np.any(np.asarray(labels) > 0))


def keep_windows(items: Sequence[tuple], ratio: float, seed: int) -> list[tuple]:
    if ratio >= 1:
        return list(items)
    empty = [i for i, item in enumerate(items) if not is_tagged(item[2])]
    dropped = set(empty) - set(random.Random(seed).sample(empty, round(ratio * len(empty))))
    return [item for i, item in enumerate(items) if i not in dropped]


class WindowDataset(torch.utils.data.Dataset):
    def __init__(self, files: Sequence[DocFile], empty_window_ratio: float = 1.0, seed: int = 42):
        every = [compact(w) for f in files for w in read_windows(f.path)]
        self.total = len(every)
        self.items = keep_windows(every, empty_window_ratio, seed)

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, index: int) -> dict:
        input_ids, bbox, labels = self.items[index]
        return {"input_ids": input_ids, "bbox": bbox, "labels": labels}


def collate(batch: list[dict], pad_id: int) -> dict[str, torch.Tensor]:
    width = max(len(b["input_ids"]) for b in batch)
    input_ids = np.full((len(batch), width), pad_id, dtype=np.int64)
    bbox = np.zeros((len(batch), width, 4), dtype=np.int64)
    mask = np.zeros((len(batch), width), dtype=np.int64)
    labels = np.full((len(batch), width), IGNORE, dtype=np.int64)
    for row, b in enumerate(batch):
        n = len(b["input_ids"])
        input_ids[row, :n], bbox[row, :n], mask[row, :n], labels[row, :n] = b["input_ids"], b["bbox"], 1, b["labels"]
    return {"input_ids": torch.from_numpy(input_ids), "bbox": torch.from_numpy(bbox),
            "attention_mask": torch.from_numpy(mask), "labels": torch.from_numpy(labels)}


# Model

ACTIVATIONS = {"gelu": nn.GELU, "relu": nn.ReLU, "tanh": nn.Tanh}


class Head(nn.Module):
    def __init__(self, width: int, num_labels: int, kind: str = "linear", hidden: int = 256,
                 activation: str = "gelu", dropout: float = 0.1, **_):
        super().__init__()
        if kind == "linear":
            self.layers = nn.Sequential(nn.Dropout(dropout), nn.Linear(width, num_labels))
        else:
            self.layers = nn.Sequential(nn.Dropout(dropout), nn.Linear(width, hidden), ACTIVATIONS[activation](),
                                        nn.Dropout(dropout), nn.Linear(hidden, num_labels))

    def forward(self, hidden: torch.Tensor) -> torch.Tensor:
        return self.layers(hidden)


def init_head(head: Head, how: str, std: float = 0.02) -> None:
    """Starting weights of a new head; biases always start at zero.

    - normal: each weight drawn from N(0, std), std 0.02 as in the LiLT checkpoint; Hugging Face default.
    - xavier: uniform in ±sqrt(6 / (fan_in + fan_out)), so the output variance matches the input's whatever the layer size.
    - zeros: normal for the hidden layer of an MLP head, but the last layer at zero, so every tag gets the same logit and
      the model starts from a uniform guess; gradients still flow because the encoder output is not zero.
    """
    linears = [m for m in head.modules() if isinstance(m, nn.Linear)]
    for layer in linears:
        if how == "xavier":
            nn.init.xavier_uniform_(layer.weight)
        else:
            nn.init.normal_(layer.weight, std=std)
        nn.init.zeros_(layer.bias)
    if how == "zeros":
        nn.init.zeros_(linears[-1].weight)


class LiltTagger(LiltPreTrainedModel):
    """LiLT encoder plus a configurable token head (config.tagger_head), a drop-in for LiltForTokenClassification."""

    def __init__(self, config: LiltConfig):
        super().__init__(config)
        self.num_labels = config.num_labels
        self.lilt = LiltModel(config, add_pooling_layer=False)
        self.head = Head(config.hidden_size, config.num_labels, **config.tagger_head)
        self.post_init()

    def forward(self, input_ids=None, bbox=None, attention_mask=None, labels=None) -> TokenClassifierOutput:
        logits = self.head(self.lilt(input_ids=input_ids, bbox=bbox, attention_mask=attention_mask)[0])
        loss = None
        if labels is not None:
            loss = nn.functional.cross_entropy(logits.view(-1, self.num_labels), labels.view(-1), ignore_index=IGNORE)
        return TokenClassifierOutput(loss=loss, logits=logits)


def resolve_init(init: str, root: Path) -> tuple[str, dict | None]:
    local = root / "weights" / init
    if (local / "run.json").exists():
        return str(local / "model"), read_run(local)
    return init, None


def build_tagger(init_path: str, cfg: Config) -> LiltTagger:
    config = LiltConfig.from_pretrained(init_path, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)),
                                        label2id={label: i for i, label in enumerate(LABELS)},
                                        hidden_dropout_prob=cfg.hidden_dropout)
    config.tagger_head = cfg.head_config()
    model, info = LiltTagger.from_pretrained(init_path, config=config, ignore_mismatched_sizes=True,
                                             output_loading_info=True)
    fresh = [k for k in info["missing_keys"] + [m[0] for m in info["mismatched_keys"]] if k.startswith("head.")]
    if fresh:
        init_head(model.head, cfg.head_init, config.initializer_range)
    return model


def load_model(path: Path):
    """Model of a saved run or checkpoint copy: LiltTagger when its config names a head, else LiltForTokenClassification."""
    config = LiltConfig.from_pretrained(path / "model")
    cls = LiltTagger if getattr(config, "tagger_head", None) else LiltForTokenClassification
    return cls.from_pretrained(path / "model")


def set_backbone_trainable(model, trainable: bool) -> None:
    for param in model.lilt.parameters():
        param.requires_grad = trainable


# Prediction

FIELDS = ("title", "author", "date")
AUTHOR_MIN_CONFIDENCE = 0.5
YEAR = re.compile(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)")
SHORT_DATE = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{2})(?!\d)")


@dataclass(frozen=True)
class Span:
    field: str
    page: int
    start: int
    end: int
    text: str
    confidence: float


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = np.exp(logits - logits.max(axis=-1, keepdims=True))
    return shifted / shifted.sum(axis=-1, keepdims=True)


def word_probs(word_ids: Sequence[Sequence[int]], logits: Sequence[np.ndarray], n_words: int) -> np.ndarray:
    total, seen = np.zeros((n_words, len(LABELS))), np.zeros(n_words)
    for ids, window_logits in zip(word_ids, logits, strict=True):
        probs, previous = softmax(np.asarray(window_logits)), None
        for position, word in enumerate(ids):
            if word >= 0 and word != previous:
                total[word] += probs[position]
                seen[word] += 1
            previous = word
    total[seen == 0, 0] = 1
    return total / np.maximum(seen, 1)[:, None]


def field_of(label: int) -> str | None:
    name = LABELS[label]
    return None if name == "O" else name[2:].lower()


def spans(words: Sequence[str], probs: np.ndarray, page: int) -> list[Span]:
    found, start, current = [], None, None
    tags = probs.argmax(axis=1)

    def close(end: int) -> None:
        if current is not None:
            b, i = LABELS.index(f"B-{current.upper()}"), LABELS.index(f"I-{current.upper()}")
            conf = float((probs[start:end, b] + probs[start:end, i]).mean())
            found.append(Span(current, page, start, end, " ".join(words[start:end]), conf))

    for index, tag in enumerate(tags):
        field_name = field_of(int(tag))
        if field_name is None or field_name != current or LABELS[tag].startswith("B-"):
            close(index)
            start, current = (index, field_name) if field_name else (None, None)
    close(len(tags))
    return found


def year_from(text: str, current_year: int = 2026) -> int | None:
    match = YEAR.search(text)
    if match:
        return int(match.group(1))
    short = SHORT_DATE.search(text)
    if short and 1 <= int(short.group(1)) <= 31 and 1 <= int(short.group(2)) <= 12:
        two = int(short.group(3))
        return 2000 + two if two <= current_year % 100 else 1900 + two
    return None


def pick(candidates: Sequence[Span]) -> dict:
    best = {f: max((s for s in candidates if s.field == f), key=lambda s: s.confidence, default=None) for f in FIELDS}
    authors, names = [], set()
    for span in sorted((s for s in candidates if s.field == "author"), key=lambda s: -s.confidence):
        if span.text.casefold() not in names and (span.confidence >= AUTHOR_MIN_CONFIDENCE or not authors):
            authors.append(span)
            names.add(span.text.casefold())
    dated = sorted((s for s in candidates if s.field == "date"), key=lambda s: -s.confidence)
    date = next((s for s in dated if year_from(s.text)), best["date"])
    return {"title": best["title"], "authors": authors, "date": date,
            "year": year_from(date.text) if date else None}


def model_device(model) -> torch.device:
    return next(model.parameters()).device


def predict_pages(model, windows: list[dict], words_by_page: dict[int, list[str]], batch_size: int = 16) -> dict:
    device, logits = model_device(model), []
    with torch.no_grad():
        for start in range(0, len(windows), batch_size):
            chunk = windows[start:start + batch_size]
            batch = collate(chunk, model.config.pad_token_id)
            batch.pop("labels")
            out = model(**{k: v.to(device) for k, v in batch.items()}).logits.float().cpu().numpy()
            logits += [out[i, :len(w["input_ids"])] for i, w in enumerate(chunk)]
    candidates = []
    for page, words in words_by_page.items():
        on_page = [i for i, w in enumerate(windows) if w["page"] == page]
        probs = word_probs([windows[i]["word_ids"] for i in on_page], [logits[i] for i in on_page], len(words))
        candidates += spans(words, probs, page)
    return pick(candidates)


def predict_document(model, path: Path, batch_size: int = 16) -> dict:
    return predict_pages(model, read_windows(path), read_words(path), batch_size)


# Scoring

FUZZY = 90
NON_ALNUM = re.compile(r"[^a-z0-9]")
CSV_COLUMNS = ("id", "pinned", "field", "labelled", "text", "confidence", "correct", "exact")
NAME_SEPARATOR = " ; "


def token_metrics(eval_pred) -> dict:
    from seqeval.metrics import classification_report, f1_score

    logits, labels = eval_pred
    predicted = np.argmax(logits, axis=-1)
    true, pred = [], []
    for p_row, l_row in zip(predicted, labels, strict=True):
        keep = l_row != IGNORE
        true.append([LABELS[i] for i in l_row[keep]])
        pred.append([LABELS[i] for i in p_row[keep]])
    report = classification_report(true, pred, output_dict=True, zero_division=0)
    per_field = {f"f1_{k.lower()}": v["f1-score"] for k, v in report.items() if k in ("TITLE", "AUTHOR", "DATE")}
    return {"f1": f1_score(true, pred, zero_division=0), **per_field}


def norm(text: str | None) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return NON_ALNUM.sub("", stripped.casefold().replace("ß", "ss"))


def name_variants(name: str) -> set[str]:
    parts = name.split()
    return {norm(name), norm(" ".join([parts[-1], *parts[:-1]]))} if len(parts) > 1 else {norm(name)}


def title_score(predicted: str | None, title: str | None, subtitle: str | None) -> tuple[bool, bool]:
    if not predicted:
        return False, False
    golds = [g for g in (norm(f"{title or ''} {subtitle or ''}"), norm(title)) if g]
    p = norm(predicted)
    return p in golds, any(fuzz.ratio(p, g) >= FUZZY for g in golds)


def author_score(predicted: Sequence[str], gold: Sequence[str]) -> bool:
    variants = set().union(*(name_variants(g) for g in gold)) if gold else set()
    return any(fuzz.ratio(norm(p), v) >= FUZZY for p in predicted for v in variants)


def matched_names(predicted: Sequence[str], gold: Sequence[str]) -> int:
    left = [name_variants(g) for g in gold]
    matched = 0
    for name in predicted:
        hit = next((i for i, variants in enumerate(left) if any(fuzz.ratio(norm(name), v) >= FUZZY for v in variants)),
                   None)
        if hit is not None:
            left.pop(hit)
            matched += 1
    return matched


def author_names(predicted: Sequence[str], gold: Sequence[str]) -> dict:
    matched = matched_names(predicted, gold)
    return {"names_predicted": len(predicted), "names_gold": len(gold), "names_matched": matched,
            "exact": bool(gold) and matched == len(gold) == len(predicted)}


def score_texts(doc_id: str, pinned: bool, title: str | None, authors: Sequence[str], year: int | None,
                confidences: Mapping[str, float | None], gold: dict) -> list[dict]:
    exact, fuzzy = title_score(title, gold["title"], gold["subtitle"])
    return [
        {"id": doc_id, "pinned": pinned, "field": "title", "labelled": bool(gold["title"]), "predicted": bool(title),
         "text": title or "", "correct": fuzzy, "exact": exact, "confidence": confidences.get("title")},
        {"id": doc_id, "pinned": pinned, "field": "author", "labelled": bool(gold["authors"]),
         "predicted": bool(authors), "text": NAME_SEPARATOR.join(authors),
         "correct": author_score(authors, gold["authors"]), **author_names(authors, gold["authors"]),
         "confidence": confidences.get("author")},
        {"id": doc_id, "pinned": pinned, "field": "year", "labelled": gold["year"] is not None,
         "predicted": year is not None, "text": "" if year is None else str(year),
         "correct": year is not None and year == gold["year"], "exact": None, "confidence": confidences.get("year")},
    ]


def score_document(doc_id: str, pinned: bool, fields: dict, gold: dict) -> list[dict]:
    title, authors = fields["title"], fields["authors"]
    confidences = {"title": title.confidence if title else None,
                   "author": max((a.confidence for a in authors), default=None),
                   "year": fields["date"].confidence if fields["date"] else None}
    return score_texts(doc_id, pinned, title.text if title else None, [a.text for a in authors], fields["year"],
                       confidences, gold)


def rescore_rows(rows: Sequence[Mapping[str, str]], gold: dict[str, dict]) -> list[dict]:
    by_doc: dict[str, dict[str, Mapping[str, str]]] = {}
    for row in rows:
        by_doc.setdefault(row["id"], {})[row["field"]] = row
    records = []
    for doc_id, fields in by_doc.items():
        if doc_id not in gold:
            continue
        text = {f: (fields[f]["text"] if f in fields else "") for f in ("title", "author", "year")}
        conf = {f: float(fields[f]["confidence"]) if f in fields and fields[f]["confidence"] else None
                for f in ("title", "author", "year")}
        pinned = next(iter(fields.values()))["pinned"] == "True"
        authors = [a for a in text["author"].split(NAME_SEPARATOR) if a]
        year = int(text["year"]) if text["year"].isdigit() else None
        records += [r for r in score_texts(doc_id, pinned, text["title"] or None, authors, year, conf, gold[doc_id])
                    if r["field"] in fields]
    return records


def summarize(records: Sequence[dict]) -> dict:
    summary = {}
    for field_name in ("title", "author", "year"):
        rows = [r for r in records if r["field"] == field_name]
        if not rows:
            continue
        labelled = [r for r in rows if r["labelled"]]
        predicted = [r for r in rows if r["predicted"]]
        correct = sum(r["correct"] for r in labelled)
        summary[field_name] = {"documents": len(rows), "labelled": len(labelled), "predicted": len(predicted),
                               "correct": correct, "accuracy": correct / len(labelled) if labelled else None,
                               "precision": sum(r["correct"] for r in predicted) / len(predicted) if predicted else None}
        if field_name == "title":
            summary[field_name]["exact"] = sum(bool(r["exact"]) for r in labelled) / len(labelled) if labelled else None
        if field_name == "author" and labelled:
            named = sum(r["names_predicted"] for r in labelled)
            summary[field_name].update({
                "exact": sum(bool(r["exact"]) for r in labelled) / len(labelled),
                "name_precision": sum(r["names_matched"] for r in labelled) / named if named else None,
                "name_recall": sum(r["names_matched"] for r in labelled) / sum(r["names_gold"] for r in labelled)})
    return summary


REVIEW_TABLE = "review_labels"


def gold_labels(conn: sqlite3.Connection, table: str, ids: Sequence[str]) -> dict[str, dict]:
    rows = conn.execute(f"SELECT id, title, subtitle, authors, year FROM {table}").fetchall()
    wanted = set(ids)
    return {str(r[0]): {"title": r[1], "subtitle": r[2], "authors": json.loads(r[3] or "[]"), "year": r[4]}
            for r in rows if str(r[0]) in wanted}


def split_name(splits: Sequence[str]) -> str:
    return "all" if len(splits) > 1 else splits[0]


def reviewed_labels(conn: sqlite3.Connection, source: str, ids: Sequence[str]) -> dict[str, dict]:
    """Hand-checked labels from the review page; a field marked absent counts as unlabelled."""
    if not conn.execute(f"SELECT 1 FROM sqlite_master WHERE name = '{REVIEW_TABLE}'").fetchone():
        return {}
    rows = conn.execute(f"SELECT id, title, subtitle, authors, year, title_status, author_status, year_status "
                        f"FROM {REVIEW_TABLE} WHERE source = ?", (source,)).fetchall()
    wanted = set(ids)
    return {str(r[0]): {"title": None if r[5] == "absent" else r[1], "subtitle": None if r[5] == "absent" else r[2],
                        "authors": [] if r[6] == "absent" else json.loads(r[3] or "[]"),
                        "year": None if r[7] == "absent" else r[4]}
            for r in rows if str(r[0]) in wanted}


def load_scoring_set(source: SourceConfig, export: str, splits: Sequence[str], root: Path,
                     limit: int | None = None, reviewed: bool = False) -> tuple[list[DocFile], dict[str, dict]]:
    with sqlite3.connect(db_path(root, source)) as conn:
        files = export_files(conn, source, export, root, splits)
        if not reviewed:
            files = files[:limit]
            return files, gold_labels(conn, source.labels_table, [f.id for f in files])
        gold = reviewed_labels(conn, source.name, [f.id for f in files])
        files = [f for f in files if f.id in gold][:limit]
        return files, {f.id: gold[f.id] for f in files}


def write_scores(out: Path, stem: str, metrics: dict, records: Sequence[dict]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{stem}.json").write_text(json.dumps(metrics, indent=2, sort_keys=True))
    with (out / f"{stem}-documents.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)


def counts(summary: dict) -> dict:
    return {f: (v["labelled"], v["predicted"], v["correct"]) for f, v in summary.items()}


def rescore_file(path: Path, source: SourceConfig, root: Path) -> tuple[dict | None, str]:
    """Recompute an eval file's scores from its per-document CSV; keep it unless the lenient counts still match."""
    table = path.with_name(f"{path.stem}-documents.csv")
    if not table.exists():
        return None, "no per-document CSV"
    metrics = json.loads(path.read_text())
    with table.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    ids = sorted({r["id"] for r in rows})
    with sqlite3.connect(db_path(root, source)) as conn:
        gold = (reviewed_labels(conn, source.name, ids) if metrics.get("labels") == "reviewed"
                else gold_labels(conn, source.labels_table, ids))
    records = rescore_rows(rows, gold)
    summary = summarize(records)
    if counts(summary) != counts(metrics["all"]):
        return None, f"labels changed since the evaluation: {counts(metrics['all'])} -> {counts(summary)}"
    write_scores(path.parent, path.stem, {**metrics, "all": summary,
                                          "pinned": summarize([r for r in records if r["pinned"]])}, records)
    return summary, "rescored"


def unchanged(items: Sequence, description: str) -> Sequence:
    return items


def score_export(predict, name: str, source: SourceConfig, export: str, splits: Sequence[str], root: Path,
                 out: Path, limit: int | None = None, fields: Sequence[str] = ("title", "author", "year"),
                 progress=unchanged, reviewed: bool = False) -> dict:
    """Score `predict(path) -> fields` on an export's splits; write eval-<source>-<export>-<split>.json and .csv."""
    files, gold = load_scoring_set(source, export, splits, root, limit, reviewed)
    split = split_name(splits)
    records = [r for doc in progress(files, f"{source.name}/{export} {split}")
               for r in score_document(doc.id, doc.pinned, predict(doc.path), gold[doc.id]) if r["field"] in fields]
    metrics = {"run": name, "source": source.name, "export": export, "split": split, "limit": limit,
               "all": summarize(records), "pinned": summarize([r for r in records if r["pinned"]]),
               "labels": "reviewed" if reviewed else "catalogue"}
    stem = (f"eval-{source.name}-{export}-{split}" + ("-reviewed" if reviewed else "")
            + (f"-first{limit}" if limit else ""))
    write_scores(out, stem, metrics, records)
    return metrics


def evaluate(model, name: str, source: SourceConfig, export: str, splits: Sequence[str], root: Path, out: Path,
             limit: int | None = None, progress=unchanged, reviewed: bool = False) -> dict:
    model.eval()
    return score_export(lambda path: predict_document(model, path), name, source, export, splits, root, out, limit,
                        progress=progress, reviewed=reviewed)


def dump(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True, default=list))

