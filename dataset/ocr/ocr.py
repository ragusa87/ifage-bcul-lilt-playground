import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import state
from analysis import Analysis, analyse_isolated, needs_ocr, visual_turns_isolated
from fetch import download, obtain_raw
from procs import tree_rss
from selection import Document, Source
from state import Run, StoredObject

ALL_LANGS = "fra+deu+ita+eng"
LANGS = {"fre": "fra", "fra": "fra", "ger": "deu", "deu": "deu", "ita": "ita", "eng": "eng"}
MODE_FLAGS = {"skip": "--skip-text", "redo": "--redo-ocr", "force": "--force-ocr"}


def langs_for(language: str | None) -> str:
    return LANGS.get(language or "", ALL_LANGS)


def threads_per_job(cpu_count: int, jobs: int) -> int:
    return max(1, cpu_count // max(1, jobs))


def build_args(
    src: Path, dst: Path, *, mode: str, langs: str, threads: int, classification: str, optimize: int | None = None,
) -> list[str]:
    args = [
        "ocrmypdf",
        "--ocr-engine", "tesseract",
        "--output-type", "pdf",
        "--jobs", str(threads),
        "--language", langs,
        MODE_FLAGS[mode],
    ]
    if optimize is not None:
        args += ["--optimize", str(optimize)]
    if classification != "born_digital" and mode != "redo":
        args += ["--rotate-pages", "--deskew"]
    return [*args, str(src), str(dst)]


@dataclass(frozen=True)
class Measure:
    returncode: int
    duration_s: float
    cpu_s: float
    peak_rss_mb: float
    stderr_tail: str


def execute(args: list[str], on_start: Callable[[int], None] = lambda pid: None, interval: float = 0.5) -> Measure:
    started = time.monotonic()
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=err)
        on_start(proc.pid)
        peak = 0
        while True:
            pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
            if pid:
                break
            peak = max(peak, tree_rss(proc.pid))
            time.sleep(interval)
        proc.returncode = os.waitstatus_to_exitcode(status)
        err.seek(0)
        tail = err.read().decode(errors="replace")[-800:]
    return Measure(
        returncode=proc.returncode,
        duration_s=time.monotonic() - started,
        cpu_s=usage.ru_utime + usage.ru_stime,
        peak_rss_mb=max(peak / 2**20, usage.ru_maxrss / 1024),
        stderr_tail=tail,
    )


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tool_versions(run: Callable[[list[str]], str] | None = None) -> tuple[str, str]:
    run = run or (lambda args: subprocess.run(args, capture_output=True, text=True, check=True).stdout)
    ocrmypdf = run(["ocrmypdf", "--version"]).strip()
    tesseract = run(["tesseract", "--version"]).splitlines()[0].removeprefix("tesseract ").strip()
    return ocrmypdf, tesseract


@dataclass(frozen=True)
class Settings:
    source: Source
    mode: str = "skip"
    only: str = "needs-ocr"
    langs: str | None = None
    threads: int = 1
    optimize: int | None = None
    ocrmypdf_version: str = ""
    tesseract_version: str = ""


@dataclass
class Outcome:
    run: Run
    obj: StoredObject | None = None


class OcrError(RuntimeError):
    pass


def ocr_file(
    src: Path, dst: Path, *, langs: str = ALL_LANGS, threads: int = 1, run: Callable[..., Measure] = execute,
) -> tuple[str, Measure | None]:
    classification = analyse_isolated(src).classification
    if not needs_ocr(classification):
        shutil.copyfile(src, dst)
        return classification, None
    measure = run(build_args(src, dst, mode="skip", langs=langs, threads=threads, classification=classification),
                  on_start=lambda pid: None)
    if measure.returncode != 0:
        raise OcrError(f"ocrmypdf exited with {measure.returncode}: {measure.stderr_tail.strip()}")
    return classification, measure


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def process(
    doc: Document,
    settings: Settings,
    on_pages: Callable[[int], None] = lambda pages: None,
    on_start: Callable[[int], None] = lambda pid: None,
    fetch: Callable[[str], bytes] | None = None,
    run: Callable[..., Measure] = execute,
    on_warning: Callable[[list[str]], None] = lambda messages: None,
) -> Outcome:
    source = settings.source
    record = Run(
        source=source.name,
        id=doc.id,
        status="failed",
        mode=settings.mode,
        ocrmypdf_version=settings.ocrmypdf_version,
        tesseract_version=settings.tesseract_version,
        started_at=now(),
    )
    tmp = source.enriched_dir / f".{doc.id}.pdf.tmp"
    try:
        raw = source.raw_dir / f"{doc.id}.pdf"
        obtain_raw(raw, doc.url, source.fetch, fetch or download)
        before = analyse_isolated(raw, on_warning=on_warning)
        on_pages(before.pages)
        record.classification = before.classification
        record.pages = before.pages
        record.chars_before = before.chars
        if settings.only == "needs-ocr" and not needs_ocr(before.classification):
            record.status, record.pages_ocred = "skipped", 0
            return Outcome(record)
        record.langs = settings.langs or langs_for(doc.language)
        args = build_args(
            raw, tmp, mode=settings.mode, langs=record.langs, threads=settings.threads, optimize=settings.optimize,
            classification=before.classification,
        )
        record.args = json.dumps(args)
        tmp.parent.mkdir(parents=True, exist_ok=True)
        measure = run(args, on_start=on_start)
        record.duration_s = round(measure.duration_s, 3)
        record.cpu_s = round(measure.cpu_s, 3)
        record.peak_rss_mb = round(measure.peak_rss_mb, 1)
        if measure.returncode != 0:
            raise OcrError(f"ocrmypdf exited with {measure.returncode}: {measure.stderr_tail.strip()}")
        return Outcome(record, finish(record, before, raw, tmp, source, on_warning))
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        record.status = "failed"
        record.error = f"{type(exc).__name__}: {exc}"[:2000]
        return Outcome(record)
    finally:
        record.finished_at = now()


def finish(
    record: Run, before: Analysis, raw: Path, tmp: Path, source: Source,
    on_warning: Callable[[list[str]], None] = lambda messages: None,
) -> StoredObject:
    after = analyse_isolated(tmp, on_warning=on_warning)
    out = source.enriched_dir / f"{record.id}.pdf"
    os.replace(tmp, out)
    record.status = "done"
    record.pages_ocred = before.pages_to_ocr(record.mode)
    record.chars_after = after.chars
    rotated = visual_turns_isolated(raw, out, on_warning=on_warning)
    record.pages_rotated = len(rotated)
    record.rotated_pages = json.dumps(rotated)
    record.output_path = source.relative(out)
    record.output_sha256 = sha256_of(out)
    generator = {
        "ocrmypdf": record.ocrmypdf_version,
        "tesseract": record.tesseract_version,
        "langs": record.langs,
        "mode": record.mode,
    }
    return StoredObject(
        source=source.name,
        id=record.id,
        layer="enriched",
        kind="pdf",
        key=source.relative(out),
        sha256=record.output_sha256,
        size=out.stat().st_size,
        generator=json.dumps(generator, sort_keys=True),
    )


def backfill_rotations(
    conn: sqlite3.Connection,
    source: Source,
    change: Callable[..., list[tuple[int, int]]] = visual_turns_isolated,
    on_error: Callable[[str, Exception], None] = lambda id, exc: None,
    on_warning: Callable[[str, list[str]], None] = lambda id, messages: None,
    on_missing: Callable[[str], None] = lambda id: None,
    progress: Callable[[list], Iterable] = lambda rows: rows,
    force: bool = False,
) -> Counter:
    counts = Counter()
    for id, output_path in progress(state.runs_missing_rotation(conn, source.name, force)):
        raw, out = source.raw_dir / f"{id}.pdf", source.data_root / output_path
        if not (raw.exists() and out.exists()):
            counts["missing"] += 1
            on_missing(id)
            continue
        warned = []
        try:
            rotated = change(raw, out, on_warning=warned.extend)
        except Exception as exc:
            counts["failed"] += 1
            on_error(id, exc)
            continue
        if warned:
            counts["warned"] += 1
            on_warning(id, warned)
        state.record_rotation(conn, source.name, id, len(rotated), json.dumps(rotated))
        counts["documents"] += 1
        counts["rotated_documents"] += bool(rotated)
        counts["rotated_pages"] += len(rotated)
    return counts
