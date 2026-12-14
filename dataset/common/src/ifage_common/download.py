import hashlib
import os
import random
import tempfile
import urllib.error
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from ifage_common import sourcedb

Fetch = Callable[[dict], "bytes | tuple[bytes, object]"]


@dataclass
class DownloadConfig:
    workers: int = 4
    limit: int | None = None
    seed: int = 42
    retry: bool = False
    caps: dict[str, int | None] = field(default_factory=dict)
    filters: dict[str, list] = field(default_factory=dict)


def pdf_info(data: bytes) -> dict:
    if b"%PDF-" not in data[:1024]:
        raise ValueError("not a PDF")
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages = doc.page_count
    if not pages:
        raise ValueError("PDF has no pages")
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "pages": pages}


def describe_error(error: Exception) -> str:
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    return f"{type(error).__name__}: {error}"[:200]


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".part")
    try:
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def pdf_path(raw_dir: Path, id: str) -> Path:
    return raw_dir / f"{id}.pdf"


def select(rows: list[dict], limit: int | None, seed: int, caps: dict[str, int | None] | None = None,
           already: dict[str, dict] | None = None) -> list[dict]:
    rows = list(rows)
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


def where(filters: dict[str, list]) -> tuple[str, list]:
    clauses, params = [], []
    for column, values in filters.items():
        if values:
            clauses.append(f"{column} IN ({', '.join('?' * len(values))})")
            params.extend(values)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def candidates(conn, filters: dict[str, list], retry: bool) -> list[dict]:
    clause, params = where(filters)
    rows = [dict(r) for r in conn.execute(f"SELECT * FROM download_candidates{clause} ORDER BY sort_key, id", params)]
    if retry:
        failed = sourcedb.failed_ids(conn)
        return [r for r in rows if r["id"] in failed]
    tried = sourcedb.done_ids(conn) | sourcedb.failed_ids(conn)
    return [r for r in rows if r["id"] not in tried]


def downloaded_by(conn, column: str) -> dict:
    sql = (f"SELECT c.{column}, COUNT(*) FROM download_candidates c JOIN pdf_files f ON f.id = c.id "
           f"WHERE f.error IS NULL GROUP BY c.{column}")
    return {r[0]: r[1] for r in conn.execute(sql)}


def fetch_and_store(row: dict, raw_dir: Path, fetch: Fetch) -> dict:
    path = pdf_path(raw_dir, row["id"])
    result = {"id": row["id"], "record_id": row["record_id"], "sha256": None, "size": None, "pages": None,
              "error": None, "extra": None}
    try:
        if path.exists():
            data = path.read_bytes()
        else:
            fetched = fetch(row)
            data, result["extra"] = fetched if isinstance(fetched, tuple) else (fetched, None)
        result.update(pdf_info(data))
    except Exception as error:
        return {**result, "error": describe_error(error)}
    if not path.exists():
        write_atomic(path, data)
    return result


def run(conn, raw_dir: Path, fetch: Fetch, config: DownloadConfig, progress,
        on_extra: Callable[[object, dict], None] | None = None) -> Counter:
    rows = candidates(conn, config.filters, config.retry)
    if config.retry:
        rows = rows[: config.limit] if config.limit else rows
    else:
        already = {column: downloaded_by(conn, column) for column, cap in config.caps.items() if cap}
        rows = select(rows, config.limit, config.seed, config.caps, already)
    task = progress.add_task("PDFs", total=len(rows), errors=0)
    outcome = Counter()
    with ThreadPoolExecutor(config.workers) as pool:
        futures = [pool.submit(fetch_and_store, row, raw_dir, fetch) for row in rows]
        for n, future in enumerate(as_completed(futures), 1):
            result = future.result()
            extra = result.pop("extra")
            if extra is not None and on_extra:
                on_extra(extra, result)
            sourcedb.upsert_pdf_file(conn, result.pop("id"), result.pop("record_id"), sourcedb.now(), **result)
            outcome["error" if result["error"] else "ok"] += 1
            if n % 20 == 0:
                conn.commit()
            progress.update(task, advance=1, errors=outcome["error"])
    conn.commit()
    return outcome
