import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pyarrow.parquet as pq
import torch

from config import SourceConfig

GOLD_COLUMNS = frozenset({"title", "subtitle", "authors", "year"})
IGNORE = -100


class LeakError(RuntimeError):
    pass


@dataclass(frozen=True)
class DocFile:
    id: str
    split: str
    path: Path
    pinned: bool


def export_files(conn: sqlite3.Connection, source: SourceConfig, export: str, root: Path,
                 splits: tuple[str, ...]) -> list[DocFile]:
    marks = ", ".join("?" * len(splits))
    rows = conn.execute(f"SELECT id, split, file, pinned FROM export_documents WHERE source = ? AND export = ? "
                        f"AND status = 'built' AND split IN ({marks}) ORDER BY length(id), id",
                        (source.name, export, *splits)).fetchall()
    return [DocFile(str(i), s, root / f, bool(p)) for i, s, f, p in rows]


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


class WindowDataset(torch.utils.data.Dataset):
    def __init__(self, files: list[DocFile]):
        self.items = [w for f in files for w in read_windows(f.path)]

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, index: int) -> dict:
        item = self.items[index]
        return {"input_ids": item["input_ids"], "bbox": item["bbox"], "labels": item["labels"]}


def collate(batch: list[dict], pad_id: int) -> dict[str, torch.Tensor]:
    width = max(len(b["input_ids"]) for b in batch)

    def pad(values: list, fill) -> list:
        return values + [fill] * (width - len(values))

    return {
        "input_ids": torch.tensor([pad(b["input_ids"], pad_id) for b in batch]),
        "bbox": torch.tensor([pad(b["bbox"], [0, 0, 0, 0]) for b in batch]),
        "attention_mask": torch.tensor([pad([1] * len(b["input_ids"]), 0) for b in batch]),
        "labels": torch.tensor([pad(b["labels"], IGNORE) for b in batch]),
    }
