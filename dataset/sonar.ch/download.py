import hashlib
import random
import urllib.error
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pymupdf

import store

SOURCE_DIR = "sonar.ch"


@dataclass
class DownloadConfig:
    workers: int = 4
    limit: int | None = None
    per_kind: int | None = None
    seed: int = 42


def pdf_path(root: Path, pid: str) -> Path:
    return root / SOURCE_DIR / "pdf" / f"{pid}.pdf"


def pdf_info(data: bytes) -> dict:
    if b"%PDF-" not in data[:1024]:
        raise ValueError("not a PDF")
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages = doc.page_count
    if not pages:
        raise ValueError("PDF has no pages")
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "pages": pages}


def select(candidates: list[dict], limit: int | None, per_kind: int | None, seed: int) -> list[dict]:
    rows = list(candidates)
    random.Random(seed).shuffle(rows)
    if per_kind:
        by_kind = defaultdict(list)
        for row in rows:
            if len(by_kind[row["kind"]]) < per_kind:
                by_kind[row["kind"]].append(row)
        kept = {id(r) for group in by_kind.values() for r in group}
        rows = [r for r in rows if id(r) in kept]
    return rows[:limit] if limit else rows


def describe_error(error: Exception) -> str:
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    return f"{type(error).__name__}: {error}"[:200]


def fetch_one(row: dict, root: Path, get_bytes: Callable[[str], bytes]) -> dict:
    path = pdf_path(root, row["pid"])
    try:
        data = path.read_bytes() if path.exists() else get_bytes(row["pdf_url"])
        info = pdf_info(data)
    except Exception as error:
        return {"pid": row["pid"], "size": None, "sha256": None, "pages": None, "error": describe_error(error)}
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_bytes(data)
        part.replace(path)
    return {"pid": row["pid"], **info, "error": None}


def run(conn, root: Path, get_bytes: Callable[[str], bytes], config: DownloadConfig, progress) -> Counter:
    rows = select(store.pdf_candidates(conn), config.limit, config.per_kind, config.seed)
    task = progress.add_task("PDFs", total=len(rows))
    outcome = Counter()
    with ThreadPoolExecutor(config.workers) as pool:
        for n, result in enumerate(pool.map(lambda r: fetch_one(r, root, get_bytes), rows), 1):
            store.upsert_pdf_file(conn, downloaded_at=store.now(), **result)
            outcome["error" if result["error"] else "ok"] += 1
            if n % 20 == 0:
                conn.commit()
            progress.advance(task)
    store.fill_pages_from_pdfs(conn)
    conn.commit()
    return outcome
