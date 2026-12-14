import hashlib
import random
import urllib.error
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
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
    per_publisher: int | None = None
    languages: list[str] = field(default_factory=lambda: list(DEFAULT_LANGUAGES))
    commercial_only: bool = True
    seed: int = 42
    retry: bool = False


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
    candidates: list[dict],
    limit: int | None,
    seed: int,
    caps: dict[str, int | None] | None = None,
    already: dict[str, dict] | None = None,
) -> list[dict]:
    rows = list(candidates)
    random.Random(seed).shuffle(rows)
    caps = {column: cap for column, cap in (caps or {}).items() if cap}
    if caps:
        counts = {column: defaultdict(int, (already or {}).get(column, {})) for column in caps}
        kept = []
        for row in rows:
            if all(counts[column][row[column]] < cap for column, cap in caps.items()):
                for column in caps:
                    counts[column][row[column]] += 1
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
    if config.retry:
        rows = store.failed_downloads(conn)[: config.limit]
    else:
        candidates = store.pdf_candidates(conn, config.commercial_only, config.languages or None)
        caps = {"language": config.per_language, "publisher": config.per_publisher}
        already = {column: store.downloaded_by(conn, column) for column in caps}
        rows = select(candidates, config.limit, config.seed, caps, already)
    task = progress.add_task("PDFs", total=len(rows), errors=0)
    outcome = Counter()
    with ThreadPoolExecutor(config.workers) as pool:
        futures = [pool.submit(fetch_and_store, row, root, get_bytes) for row in rows]
        for n, future in enumerate(as_completed(futures), 1):
            result = future.result()
            store.upsert_pdf_file(conn, downloaded_at=store.now(), **result)
            outcome["error" if result["error"] else "ok"] += 1
            if n % 20 == 0:
                conn.commit()
            progress.update(task, advance=1, errors=outcome["error"])
    conn.commit()
    return outcome
