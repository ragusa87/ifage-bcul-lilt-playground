import dataclasses
import json
import shutil
import sqlite3
import sys
from pathlib import Path

import pymupdf
import pytest

import state
from ocr import (
    Measure, OcrError, Settings, backfill_rotations, build_args, execute, langs_for, ocr_file, process, threads_per_job,
    tool_versions,
)
from selection import Document, Source


def make_pdf(path: Path, pages_with_text: list[bool]) -> bytes:
    doc = pymupdf.open()
    for has_text in pages_with_text:
        page = doc.new_page()
        if has_text:
            page.insert_text((72, 72), "Synthetic text")
        else:
            page.draw_rect(pymupdf.Rect(72, 72, 300, 300))
    doc.save(path)
    return path.read_bytes()


@pytest.fixture
def source(tmp_path):
    return Source(
        name="sonar", db=tmp_path / "db", table="documents", id_column="pid", url_column="pdf_url",
        language_column="language", kind_column="kind", raw_dir=tmp_path / "raw",
        enriched_dir=tmp_path / "enriched" / "pdf", data_root=tmp_path,
    )


@pytest.mark.parametrize(
    "language, expected",
    [("fre", "fra"), ("ger", "deu"), ("ita", "ita"), ("eng", "eng"), ("spa", "fra+deu+ita+eng"), (None, "fra+deu+ita+eng")],
)
def test_langs_for(language, expected):
    assert langs_for(language) == expected


@pytest.mark.parametrize("cpus, jobs, expected", [(16, 1, 16), (16, 2, 8), (16, 3, 5), (4, 8, 1), (16, 0, 16)])
def test_threads_per_job(cpus, jobs, expected):
    assert threads_per_job(cpus, jobs) == expected


@pytest.mark.parametrize("mode, flag", [("skip", "--skip-text"), ("redo", "--redo-ocr"), ("force", "--force-ocr")])
def test_build_args_modes(mode, flag):
    args = build_args(Path("in.pdf"), Path("out.pdf"), mode=mode, langs="fra", threads=4, classification="mixed")
    assert args[0] == "ocrmypdf"
    assert flag in args
    assert args[args.index("--output-type") + 1] == "pdf"
    assert args[args.index("--jobs") + 1] == "4"
    assert args[args.index("--language") + 1] == "fra"
    assert args[args.index("--ocr-engine") + 1] == "tesseract"
    assert args[-2:] == ["in.pdf", "out.pdf"]
    assert ("--deskew" in args) == (mode != "redo")


def test_build_args_no_deskew_for_born_digital():
    args = build_args(Path("a"), Path("b"), mode="skip", langs="fra", threads=1, classification="born_digital")
    assert "--deskew" not in args and "--rotate-pages" not in args


def test_build_args_optimize_only_when_set():
    default = build_args(Path("a"), Path("b"), mode="skip", langs="fra", threads=1, classification="mixed")
    off = build_args(Path("a"), Path("b"), mode="skip", langs="fra", threads=1, classification="mixed", optimize=0)
    assert "--optimize" not in default
    assert off[off.index("--optimize") + 1] == "0"


def test_tool_versions():
    outputs = {"ocrmypdf": "17.15.1\n", "tesseract": "tesseract 5.5.0\n leptonica-1.85\n"}
    assert tool_versions(lambda args: outputs[args[0]]) == ("17.15.1", "5.5.0")


def test_execute_measures_a_process():
    measure = execute([sys.executable, "-c", "b = bytearray(50 * 2**20); import time; time.sleep(0.3)"], interval=0.05)
    assert measure.returncode == 0
    assert measure.duration_s >= 0.3
    assert measure.peak_rss_mb >= 50
    assert measure.cpu_s >= 0


def test_execute_reports_failure():
    measure = execute([sys.executable, "-c", "import sys; sys.stderr.write('bad'); sys.exit(3)"], interval=0.05)
    assert measure.returncode == 3
    assert measure.stderr_tail == "bad"


def fake_ocr(returncode=0):
    def run(args, on_start):
        on_start(123)
        if returncode == 0:
            make_pdf(Path(args[-1]), [True, True])
        return Measure(returncode, 1.5, 3.0, 200.0, "error details")
    return run


def test_process_scanned_document(tmp_path, source):
    pdf = make_pdf(tmp_path / "src.pdf", [False, False])
    pids, pages = [], []
    outcome = process(
        Document("1", "https://x/1.pdf", "fre"), Settings(source=source, threads=2, ocrmypdf_version="17", tesseract_version="5"),
        on_pages=pages.append, on_start=pids.append, fetch=lambda url: pdf, run=fake_ocr(),
    )
    run = outcome.run
    assert (run.status, run.classification, run.langs, run.pages, run.pages_ocred) == ("done", "scanned", "fra", 2, 2)
    assert run.chars_before == 0 and run.chars_after > 0
    assert run.output_path == "enriched/pdf/1.pdf"
    assert pids == [123] and pages == [2]
    assert "--deskew" in json.loads(run.args)
    assert (source.raw_dir / "1.pdf").exists()
    out = source.enriched_dir / "1.pdf"
    assert out.exists() and not list(source.enriched_dir.glob(".*"))
    assert outcome.obj.key == "enriched/pdf/1.pdf"
    assert outcome.obj.sha256 == run.output_sha256
    assert outcome.obj.size == out.stat().st_size
    assert json.loads(outcome.obj.generator) == {"langs": "fra", "mode": "skip", "ocrmypdf": "17", "tesseract": "5"}
    assert (run.pages_rotated, run.rotated_pages) == (0, "[]")


def test_process_records_rotated_pages(tmp_path, source):
    pdf = make_pdf(tmp_path / "src.pdf", [False, False])

    def rotating_ocr(args, on_start):
        doc = pymupdf.open(args[-2])
        doc[1].set_rotation(90)
        doc.save(args[-1])
        return Measure(0, 1.0, 1.0, 100.0, "")

    run = process(Document("1", "https://x/1.pdf", "fre"), Settings(source=source), fetch=lambda url: pdf, run=rotating_ocr).run
    assert (run.status, run.pages_rotated, json.loads(run.rotated_pages)) == ("done", 1, [[2, 90]])


def test_process_skips_born_digital(tmp_path, source):
    source.raw_dir.mkdir(parents=True)
    make_pdf(source.raw_dir / "1.pdf", [True])
    outcome = process(Document("1", "u", "fre"), Settings(source=source), run=fake_ocr())
    assert outcome.run.status == "skipped"
    assert outcome.run.classification == "born_digital"
    assert outcome.obj is None


def test_process_all_runs_born_digital(tmp_path, source):
    source.raw_dir.mkdir(parents=True)
    make_pdf(source.raw_dir / "1.pdf", [True])
    outcome = process(Document("1", "u", "eng"), Settings(source=source, only="all", langs="fra+eng"), run=fake_ocr())
    assert outcome.run.status == "done"
    assert outcome.run.langs == "fra+eng"
    assert outcome.run.pages_ocred == 0


def test_process_records_ocr_failure(tmp_path, source):
    source.raw_dir.mkdir(parents=True)
    make_pdf(source.raw_dir / "1.pdf", [False])
    outcome = process(Document("1", "u", "fre"), Settings(source=source), run=fake_ocr(returncode=2))
    assert outcome.run.status == "failed"
    assert "exited with 2" in outcome.run.error
    assert outcome.run.duration_s == 1.5
    assert outcome.obj is None
    assert not (source.enriched_dir / "1.pdf").exists()


def test_process_records_download_failure(source):
    outcome = process(Document("1", "u", "fre"), Settings(source=source), fetch=lambda url: b"<html>", run=fake_ocr())
    assert outcome.run.status == "failed"
    assert outcome.run.error.startswith("NotAPdfError")
    assert outcome.run.finished_at is not None


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("ocrmypdf") is None, reason="needs ocrmypdf")
def test_ocr_image_only_pdf(tmp_path, source):
    text_doc = pymupdf.open()
    page = text_doc.new_page()
    page.insert_text((72, 120), "Universite de Lausanne", fontsize=28)
    page.insert_text((72, 180), "Bibliotheque cantonale", fontsize=28)
    pixmap = page.get_pixmap(dpi=300)
    scan = pymupdf.open()
    scan.new_page(width=page.rect.width, height=page.rect.height).insert_image(page.rect, pixmap=pixmap)
    source.raw_dir.mkdir(parents=True)
    scan.save(source.raw_dir / "1.pdf")
    outcome = process(Document("1", "u", "fre"), Settings(source=source, threads=2))
    assert outcome.run.error is None
    assert outcome.run.classification == "scanned"
    assert outcome.run.status == "done"
    assert outcome.run.chars_after > 0
    assert outcome.run.cpu_s > 0 and outcome.run.peak_rss_mb > 0


def test_process_without_fetch_fails_on_missing_raw(source):
    offline = dataclasses.replace(source, fetch=False)

    def no_network(url):
        raise AssertionError("must not fetch")

    outcome = process(Document("1", "u", "fre"), Settings(source=offline), fetch=no_network, run=fake_ocr())
    assert outcome.run.status == "failed"
    assert outcome.run.error.startswith("MissingRawError")


def test_backfill_rotations(source):
    conn = sqlite3.connect(":memory:")
    state.init(conn)
    for id in ("1", "2", "3", "4"):
        state.record_run(conn, state.Run(source="sonar", id=id, status="done", output_path=f"enriched/pdf/{id}.pdf"))
    for id in ("1", "2", "3"):
        for path in (source.raw_dir / f"{id}.pdf", source.enriched_dir / f"{id}.pdf"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
    changes = {"1": [(2, 270)], "2": []}

    def change(raw, out, on_warning):
        if raw.stem == "2":
            on_warning(["format error: cmsOpenProfileFromMem failed"])
        return changes[raw.stem]

    errors, missing, totals, warnings = [], [], [], []

    def progress(rows):
        totals.append(len(rows))
        return rows

    counts = backfill_rotations(
        conn, source, change, on_error=lambda id, exc: errors.append(id), on_missing=missing.append, progress=progress,
        on_warning=lambda id, messages: warnings.append((id, messages)),
    )
    assert warnings == [("2", ["format error: cmsOpenProfileFromMem failed"])]
    assert totals == [4]
    assert counts == {"documents": 2, "rotated_documents": 1, "rotated_pages": 1, "failed": 1, "missing": 1, "warned": 1}
    assert (errors, missing) == (["3"], ["4"])
    rows = conn.execute("SELECT id, pages_rotated, rotated_pages FROM ocr_runs ORDER BY id").fetchall()
    assert rows == [("1", 1, "[[2, 270]]"), ("2", 0, "[]"), ("3", None, None), ("4", None, None)]


def test_ocr_file_copies_born_digital(tmp_path):
    make_pdf(tmp_path / "src.pdf", [True])
    calls = []
    assert ocr_file(tmp_path / "src.pdf", tmp_path / "dst.pdf", run=lambda *a, **k: calls.append(a)) == ("born_digital", None)
    assert (tmp_path / "dst.pdf").read_bytes() == (tmp_path / "src.pdf").read_bytes() and not calls


def test_ocr_file_runs_ocrmypdf_on_scans(tmp_path):
    make_pdf(tmp_path / "src.pdf", [False, False])
    classification, measure = ocr_file(tmp_path / "src.pdf", tmp_path / "dst.pdf", langs="fra", run=fake_ocr())
    assert classification == "scanned" and measure.duration_s == 1.5 and (tmp_path / "dst.pdf").exists()


def test_ocr_file_raises_on_failure(tmp_path):
    make_pdf(tmp_path / "src.pdf", [False])
    with pytest.raises(OcrError):
        ocr_file(tmp_path / "src.pdf", tmp_path / "dst.pdf", run=fake_ocr(returncode=1))
