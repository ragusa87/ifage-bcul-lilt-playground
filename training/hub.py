"""Stage a run as a standard Hugging Face token-classification repo, with its document list, and upload it."""
import csv
import json
import shutil
import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path

from core import LABELS, read_run

HEAD_PREFIX, HF_PREFIX = "head.layers.1.", "classifier."
CSV_NAME = "documents.csv"
CSV_COLUMNS = ("id", "url", "model", "split")
SPLIT_ORDER = {"train": 0, "val": 1, "test": 2}
REPO_URL = "https://github.com/ragusa87/ifage-bcul-lilt-playground"
LICENSE_HOLDER = "Laurent Constantin"
MIT_TERMS = """Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
UPSTREAM = (("LiLT (https://github.com/jpWang/LiLT)", "Copyright (c) 2022 Jiapeng Wang"),
            ("XLM-RoBERTa (https://github.com/facebookresearch/fairseq)",
             "Copyright (c) Facebook, Inc. and its affiliates."))


def document_rows(conn: sqlite3.Connection, source: str, export: str, model: str) -> list[dict]:
    twin_url = ("(SELECT t.pdf_url FROM pdf_files p JOIN pdf_files q ON q.sha256 = p.sha256 "
                "JOIN ocr_documents t ON t.id = q.id WHERE p.id = e.id LIMIT 1)")
    rows = conn.execute(f"SELECT e.id, COALESCE(o.pdf_url, {twin_url}), e.split FROM export_documents e "
                        "LEFT JOIN ocr_documents o ON o.id = e.id "
                        "WHERE e.source = ? AND e.export = ? AND e.status = 'built'", (source, export)).fetchall()
    if not rows:
        raise ValueError(f"no built documents for {source}/{export}")
    ordered = sorted(rows, key=lambda r: (SPLIT_ORDER.get(r[2], 9), len(str(r[0])), str(r[0])))
    return [{"id": i, "url": url or "", "model": model, "split": split} for i, url, split in ordered]


def write_documents(rows: Sequence[Mapping], path: Path) -> Path:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def hf_config(config: dict) -> dict:
    head = config.get("tagger_head")
    if head and head.get("kind") != "linear":
        raise ValueError(f"head {head.get('kind')!r} has no standard Hugging Face class; only 'linear' can be exported")
    out = {k: v for k, v in config.items() if k != "tagger_head"}
    out["architectures"] = ["LiltForTokenClassification"]
    return out


def hf_state(state: Mapping) -> dict:
    return {HF_PREFIX + k[len(HEAD_PREFIX):] if k.startswith(HEAD_PREFIX) else k: v for k, v in state.items()}


def split_counts(rows: Sequence[Mapping]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["split"]] = counts.get(row["split"], 0) + 1
    return counts


def eval_files(run_folder: Path) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(run_folder.glob("eval-*.json"))]


def score_table(evals: Sequence[dict]) -> str:
    lines = ["| Data | Split | Documents | Title | Author | Year |", "|---|---|---|---|---|---|"]
    for e in evals:
        fields = e.get("all") or {}
        cells = [f"{fields[f]['accuracy']:.3f} ({fields[f]['precision']:.3f})" if f in fields else "-"
                 for f in ("title", "author", "year")]
        docs = (fields.get("title") or {}).get("documents", "-")
        lines.append(f"| {e['source']} `{e['export']}` | {e['split']} | {docs} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def license_text(year: int, holder: str = LICENSE_HOLDER) -> str:
    upstream = "\n".join(f"- {name}: MIT License, {notice}" for name, notice in UPSTREAM)
    return (f"MIT License\n\nCopyright (c) {year} {holder}\n\n{MIT_TERMS}\n"
            f"The weights are fine-tuned from nielsr/lilt-xlm-roberta-base (MIT), which combines:\n{upstream}\n"
            "Both are released under the MIT License above.\n")


def model_card(meta: dict, rows: Sequence[Mapping], evals: Sequence[dict], repo: str) -> str:
    cfg, counts = meta.get("config", {}), split_counts(rows)
    split_text = ", ".join(f"{s} {counts[s]:,}" for s in sorted(counts, key=lambda s: SPLIT_ORDER.get(s, 9)))
    return f"""---
license: mit
language: [fr, de, it, en]
library_name: transformers
pipeline_tag: token-classification
base_model: {meta.get('init')}
tags: [lilt, layout, token-classification, document-metadata]
---

# {meta['run']}: title, author and date tagger for book-like PDFs

LiLT + XLM-RoBERTa base fine-tuned to tag the **title**, **author** and **publication date** on the first 5 and
last 3 pages of a PDF, as BIO tags over words with their boxes (0-1000). Course project (IFAGE), code at
{REPO_URL}.

## Labels

{", ".join(f"`{label}`" for label in LABELS)}

## Training data

- Source: SONAR (sonar.ch), export `{meta.get('export')}`, input version `{meta.get('input_version')}`.
- Documents: {split_text}; split by group so near-identical documents never sit on both sides.
- `{CSV_NAME}` lists every document with its PDF URL and split (`id`, `url`, `model`, `split`).
- Labels come from the catalogue (MARC) and are located on the page automatically: only the first match outside the
  top and bottom 10% of the page is tagged.

## Training

Base `{meta.get('init')}`, {cfg.get('epochs')} epochs, learning rate {cfg.get('learning_rate')}, batch
{cfg.get('batch_size')}, warmup {cfg.get('warmup_ratio')}, weight decay {cfg.get('weight_decay')}, seed
{cfg.get('seed')}, {cfg.get('empty_window_ratio')} of the windows without any tag kept. Git commit
`{(meta.get('git_commit') or '')[:7]}`.

## Results

Document accuracy (precision in brackets) per field:

{score_table(evals)}

## Licence

MIT, see `LICENSE`, which also carries the notices of LiLT and XLM-RoBERTa (both MIT). The licence covers the weights,
not the training documents: the PDFs listed in `{CSV_NAME}` keep their own terms on SONAR.

## Use

Each 512-token window takes `input_ids`, `bbox` (each sub-token gets its word's box) and `attention_mask`. Only the
first sub-token of each word was trained, so read the prediction there. Dates are turned into years by rules, not by
the model; the confidence of a field is the mean softmax of its B and I tags, not calibrated.

```python
from transformers import AutoModelForTokenClassification, AutoTokenizer
model = AutoModelForTokenClassification.from_pretrained("{repo}")
tokenizer = AutoTokenizer.from_pretrained("{repo}")
```
"""


def stage(run_folder: Path, out: Path, rows: Sequence[Mapping], tokenizer_name: str | None, repo: str,
          year: int | None = None) -> Path:
    from datetime import date

    from safetensors.torch import load_file, save_file
    from transformers import AutoTokenizer

    meta = read_run(run_folder)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    config = json.loads((run_folder / "model" / "config.json").read_text())
    (out / "config.json").write_text(json.dumps(hf_config(config), indent=2) + "\n")
    save_file(hf_state(load_file(run_folder / "model" / "model.safetensors")), out / "model.safetensors",
              metadata={"format": "pt"})
    if tokenizer_name:
        AutoTokenizer.from_pretrained(tokenizer_name).save_pretrained(out)
    write_documents(rows, out / CSV_NAME)
    evals = eval_files(run_folder)
    shutil.copy(run_folder / "run.json", out / "run.json")
    for path in sorted(run_folder.glob("eval-*.json")):
        shutil.copy(path, out / path.name)
    (out / "README.md").write_text(model_card(meta, rows, evals, repo))
    (out / "LICENSE").write_text(license_text(year or date.today().year))
    return out


def check_same_logits(run_folder: Path, staged: Path, tolerance: float = 1e-4) -> float:
    import torch
    from transformers import LiltForTokenClassification

    from core import load_model

    ours, theirs = load_model(run_folder).eval(), LiltForTokenClassification.from_pretrained(staged).eval()
    generator = torch.Generator().manual_seed(0)
    length = min(32, ours.config.max_position_embeddings - 3)
    ids = torch.randint(3, ours.config.vocab_size, (1, length), generator=generator)
    corners = torch.randint(0, 500, (1, length, 2), generator=generator)
    bbox = torch.cat([corners, corners + 10], dim=-1)
    with torch.no_grad():
        gap = (ours(input_ids=ids, bbox=bbox).logits - theirs(input_ids=ids, bbox=bbox).logits).abs().max().item()
    if gap > tolerance:
        raise ValueError(f"staged model differs from the run (max logit gap {gap:.2e})")
    return gap


def hub_upload(folder: Path, repo: str, private: bool) -> str:
    from huggingface_hub import HfApi

    api = HfApi()
    api.create_repo(repo, private=private, exist_ok=True)
    api.upload_folder(folder_path=str(folder), repo_id=repo, commit_message=f"Upload {folder.name}")
    return f"https://huggingface.co/{repo}"
