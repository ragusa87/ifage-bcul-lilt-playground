import json
import re
import sqlite3
import unicodedata
from collections.abc import Sequence
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from rapidfuzz import fuzz

import assemble
import data
from config import SourceConfig, db_path, run_dir
from privacy import read_private, require_swiss

FUZZY = 90
NON_ALNUM = re.compile(r"[^a-z0-9]")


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


def score_document(doc_id: str, pinned: bool, fields: dict, gold: dict) -> list[dict]:
    title = fields["title"]
    exact, fuzzy = title_score(title.text if title else None, gold["title"], gold["subtitle"])
    authors = fields["authors"]
    return [
        {"id": doc_id, "pinned": pinned, "field": "title", "labelled": bool(gold["title"]), "predicted": bool(title),
         "correct": fuzzy, "exact": exact, "confidence": title.confidence if title else None},
        {"id": doc_id, "pinned": pinned, "field": "author", "labelled": bool(gold["authors"]),
         "predicted": bool(authors), "correct": author_score([a.text for a in authors], gold["authors"]),
         "exact": None, "confidence": max((a.confidence for a in authors), default=None)},
        {"id": doc_id, "pinned": pinned, "field": "year", "labelled": gold["year"] is not None,
         "predicted": fields["year"] is not None, "correct": fields["year"] is not None and fields["year"] == gold["year"],
         "exact": None, "confidence": fields["date"].confidence if fields["date"] else None},
    ]


def summarize(records: Sequence[dict]) -> dict:
    summary = {}
    for field in ("title", "author", "year"):
        rows = [r for r in records if r["field"] == field]
        labelled = [r for r in rows if r["labelled"]]
        predicted = [r for r in rows if r["predicted"]]
        correct = sum(r["correct"] for r in labelled)
        summary[field] = {"documents": len(rows), "labelled": len(labelled), "predicted": len(predicted),
                          "correct": correct, "accuracy": correct / len(labelled) if labelled else None,
                          "precision": sum(r["correct"] for r in predicted) / len(predicted) if predicted else None}
        if field == "title":
            summary[field]["exact"] = sum(bool(r["exact"]) for r in labelled) / len(labelled) if labelled else None
    return summary


def gold_labels(conn: sqlite3.Connection, table: str, ids: Sequence[str]) -> dict[str, dict]:
    rows = conn.execute(f"SELECT id, title, subtitle, authors, year FROM {table}").fetchall()
    wanted = set(ids)
    return {str(r[0]): {"title": r[1], "subtitle": r[2], "authors": json.loads(r[3] or "[]"), "year": r[4]}
            for r in rows if str(r[0]) in wanted}


def predict_document(model, path: Path, device, pad_id: int, batch_size: int = 16) -> dict:
    return predict_pages(model, data.read_windows(path), data.read_words(path), device, pad_id, batch_size)


def predict_pages(model, windows: list[dict], words_by_page: dict[int, list[str]], device, pad_id: int,
                  batch_size: int = 16) -> dict:
    import torch

    logits = []
    with torch.no_grad():
        for start in range(0, len(windows), batch_size):
            chunk = windows[start:start + batch_size]
            batch = data.collate(chunk, pad_id)
            batch.pop("labels")
            out = model(**{k: v.to(device) for k, v in batch.items()}).logits.float().cpu().numpy()
            logits += [out[i, :len(w["input_ids"])] for i, w in enumerate(chunk)]
    candidates = []
    for page, words in words_by_page.items():
        on_page = [i for i, w in enumerate(windows) if w["page"] == page]
        probs = assemble.word_probs([windows[i]["word_ids"] for i in on_page], [logits[i] for i in on_page], len(words))
        candidates += assemble.spans(words, probs, page)
    return assemble.pick(candidates)


def evaluate(run: str, source: SourceConfig, export: str, split: str, root: Path) -> dict:
    import torch
    from transformers import LiltForTokenClassification

    out = run_dir(root, run)
    require_swiss(source.private or read_private(out), f"evaluating {run} on {source.name}")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = LiltForTokenClassification.from_pretrained(out / "model").to(device).eval()
    with sqlite3.connect(db_path(root, source)) as conn:
        files = data.export_files(conn, source, export, root, (split,))
        gold = gold_labels(conn, source.labels_table, [f.id for f in files])
    records = []
    for doc in files:
        fields = predict_document(model, doc.path, device, model.config.pad_token_id)
        records += score_document(doc.id, doc.pinned, fields, gold[doc.id])
    metrics = {"run": run, "source": source.name, "export": export, "split": split,
               "all": summarize(records), "pinned": summarize([r for r in records if r["pinned"]])}
    stem = f"eval-{source.name}-{export}-{split}"
    (out / f"{stem}.json").write_text(json.dumps(metrics, indent=2, sort_keys=True))
    pq.write_table(pa.Table.from_pylist(records), out / f"{stem}-documents.parquet")
    return metrics
