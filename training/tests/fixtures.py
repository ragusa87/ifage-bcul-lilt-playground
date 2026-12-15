import json
import sqlite3
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from transformers import LiltConfig, LiltForTokenClassification

from core import LABELS, Config, SourceConfig

SOURCE = SourceConfig("sonar", "sonar.ch", "ifage_public:ifage-public", "remote:sonar.db", "label_documents")
DOAB = SourceConfig("doab", "doab", "ifage_public:ifage-public", "remote:doab.db", "label_documents")
SOURCES = {"sonar": SOURCE, "doab": DOAB}
LABEL_IDS = {label: i for i, label in enumerate(LABELS)}
VOCAB = 60


def window_for(words: list[str], tags: list[str]) -> dict:
    ids = [0] + [3 + (sum(map(ord, w)) % (VOCAB - 3)) for w in words] + [2]
    bbox = [[0, 0, 0, 0]] + [[10 * i, 10, 10 * i + 8, 20] for i in range(len(words))] + [[0, 0, 0, 0]]
    labels = [-100] + [LABEL_IDS[t] for t in tags] + [-100]
    return {"input_ids": ids, "bbox": bbox, "labels": labels, "word_ids": [-1, *range(len(words)), -1]}


def write_doc(path: Path, doc_id: str, pages: list[tuple[list[str], list[str]]], extra: dict | None = None) -> None:
    rows = [{"id": doc_id, "layer": "raw", "page": n, "page_count": len(pages), "width": 600.0, "height": 800.0,
             "words": words, "bboxes": [[10 * i, 10, 10 * i + 8, 20] for i in range(len(words))], "tags": tags,
             "windows": [window_for(words, tags)], **(extra or {})} for n, (words, tags) in enumerate(pages, 1)]
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), path)


def make_export(root: Path, docs: list[dict], source: SourceConfig = SOURCE) -> Path:
    db = root / "training" / f"{source.name}.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.executescript("""
    CREATE TABLE exports (source TEXT, name TEXT, input_version TEXT);
    CREATE TABLE export_documents (source TEXT, export TEXT, id TEXT, split TEXT, pinned INTEGER, status TEXT,
                                   file TEXT, sha256 TEXT);
    CREATE TABLE label_documents (id TEXT, kind TEXT, language TEXT, title TEXT, subtitle TEXT, authors TEXT,
                                  year INTEGER);
    """)
    conn.execute("INSERT INTO exports VALUES (?, 's1', 'v1')", (source.name,))
    for doc in docs:
        rel = f"{source.input_dir('v1')}/{doc['id']}.parquet"
        title, author, year = doc["title"], doc["author"], doc["year"]
        words = [*title.split(), *author.split(), str(year), "texte", "courant"]
        tags = (["B-TITLE"] + ["I-TITLE"] * (len(title.split()) - 1) + ["B-AUTHOR"]
                + ["I-AUTHOR"] * (len(author.split()) - 1) + ["B-DATE", "O", "O"])
        write_doc(root / rel, doc["id"], [(words, tags), (["fin", "du", "livre"], ["O", "O", "O"])])
        conn.execute("INSERT INTO export_documents VALUES (?, 's1', ?, ?, ?, 'built', ?, 'x')",
                     (source.name, doc["id"], doc["split"], int(doc.get("pinned", False)), rel))
        conn.execute("INSERT INTO label_documents VALUES (?, 'book', 'fre', ?, NULL, ?, ?)",
                     (doc["id"], title, json.dumps([author]), year))
    conn.commit()
    conn.close()
    return db


def corpus() -> list[dict]:
    titles = ["Les oiseaux du lac", "Histoire de Lausanne", "Le vin vaudois", "La gare de Renens"]
    authors = ["Marie Curie", "Jean Dupont", "Anne Muller", "Paul Favre"]
    splits = ["train", "train", "val", "test"]
    return [{"id": str(i + 1), "title": t, "author": a, "year": 2000 + i, "split": s, "pinned": i == 3}
            for i, (t, a, s) in enumerate(zip(titles, authors, splits, strict=True))]


def tiny_model(path: Path) -> Path:
    cfg = LiltConfig(vocab_size=VOCAB, hidden_size=48, num_hidden_layers=1, num_attention_heads=2,
                     intermediate_size=96, max_position_embeddings=64, pad_token_id=1, num_labels=len(LABELS))
    LiltForTokenClassification(cfg).save_pretrained(path)
    return path


def tiny_config(init: Path, **settings) -> Config:
    return Config(**{"run": "r", "source": "sonar", "export": "s1", "init": str(init), "max_steps": 1,
                     "batch_size": 2, "workers": 0, **settings})
