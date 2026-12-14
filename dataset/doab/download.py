import hashlib
import random
import urllib.error
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

import store

SOURCE_DIR = "doab"
DEFAULT_LANGUAGES = ("fre", "eng", "ger", "ita")


@dataclass
class DownloadConfig:
    workers: int = 4
    limit: int | None = None
    per_language: int | None = None
    languages: list[str] = field(default_factory=lambda: list(DEFAULT_LANGUAGES))
    commercial_only: bool = True
    seed: int = 42


def pdf_dir(root: Path) -> Path:
    return root / SOURCE_DIR / "pdf"


def pdf_info(data: bytes) -> dict:
    if b"%PDF-" not in data[:1024]:
        raise ValueError("not a PDF")
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages = doc.page_count
    if not pages:
        raise ValueError("PDF has no pages")
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "pages": pages}


def select(
    candidates: list[dict], limit: int | None, per_language: int | None, seed: int, already: dict[str, int] | None = None
) -> list[dict]:
    rows = list(candidates)
    random.Random(seed).shuffle(rows)
    if per_language:
        counts = defaultdict(int, already or {})
        kept = []
        for row in rows:
            if counts[row["language"]] < per_language:
                counts[row["language"]] += 1
                kept.append(row)
        rows = kept
    return rows[:limit] if limit else rows


def describe_error(error: Exception) -> str:
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    return f"{type(error).__name__}: {error}"[:200]


def fetch_and_store(row: dict, root: Path, get_bytes: Callable[[str], bytes]) -> dict:
    empty = {"record_id": row["record_id"], "sha256": None, "size": None, "pages": None}
    try:
        data = get_bytes(row["pdf_url"])
        info = pdf_info(data)
    except Exception as error:
        return {**empty, "error": describe_error(error)}
    path = pdf_dir(root) / f"{info['sha256']}.pdf"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_bytes(data)
        part.replace(path)
    return {"record_id": row["record_id"], **info, "error": None}


def run(conn, root: Path, get_bytes: Callable[[str], bytes], config: DownloadConfig, progress) -> Counter:
    candidates = store.pdf_candidates(conn, config.commercial_only, config.languages or None)
    rows = select(candidates, config.limit, config.per_language, config.seed, store.downloaded_by_language(conn))
    task = progress.add_task("PDFs", total=len(rows))
    outcome = Counter()
    with ThreadPoolExecutor(config.workers) as pool:
        for n, result in enumerate(pool.map(lambda r: fetch_and_store(r, root, get_bytes), rows), 1):
            store.upsert_pdf_file(conn, downloaded_at=store.now(), **result)
            outcome["error" if result["error"] else "ok"] += 1
            if n % 20 == 0:
                conn.commit()
            progress.advance(task)
    conn.commit()
    return outcome
