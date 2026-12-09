import argparse
import os
import signal

import pytest

import main
from main import blacklist_entries, filters_from, outcome_of, parse_size, parser, pending, without_blacklisted
from ocr import Outcome
from selection import Document
from state import Run


@pytest.mark.parametrize("value, expected", [("2G", 2**31), ("512M", 2**29), ("1.5g", 3 * 2**29), ("100", 100), ("4GB", 2**32)])
def test_parse_size(value, expected):
    assert parse_size(value) == expected


def test_parse_size_invalid():
    with pytest.raises(argparse.ArgumentTypeError):
        parse_size("lots")


def test_parser_defaults_and_filters(tmp_path):
    ids_file = tmp_path / "ids.txt"
    ids_file.write_text("3\n4\n")
    args = parser().parse_args(
        ["run", "--source", "sonar", "--id", "1", "--id", "2", "--ids-file", str(ids_file), "--language", "fre", "--limit", "5"]
    )
    assert (args.only, args.mode, args.jobs, args.min_free_mem, args.force, args.dry_run) == ("needs-ocr", "skip", 1, 2**31, False, False)
    filters = filters_from(args)
    assert filters.ids == ("1", "2", "3", "4")
    assert (filters.language, filters.kind, filters.limit) == ("fre", None, 5)


def test_parser_rejects_unknown_mode():
    with pytest.raises(SystemExit):
        parser().parse_args(["run", "--source", "sonar", "--mode", "strip"])


def test_pending_drops_finished():
    docs = [Document("1", "u", None), Document("2", "u", None)]
    assert pending(docs, {"1"}) == [docs[1]]


def test_outcome_of_wraps_exceptions():
    doc = Document("1", "u", None)
    outcome = outcome_of(doc, RuntimeError("boom"), "sonar")
    assert (outcome.run.status, outcome.run.error) == ("failed", "RuntimeError: boom")
    ok = Outcome(Run("sonar", "1", "done"))
    assert outcome_of(doc, ok, "sonar") is ok


def test_main_requires_data_dir(monkeypatch):
    monkeypatch.delenv("IFAGE_DATA_DIR", raising=False)
    assert main.main(["run", "--source", "sonar", "--data-dir", ""]) == 2


def test_main_requires_source_db(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "ROOT", tmp_path)
    assert main.main(["run", "--source", "patrinum", "--data-dir", str(tmp_path)]) == 2


def test_parser_rotations():
    args = parser().parse_args(["rotations", "--source", "sonar", "--data-dir", "/data"])
    assert (args.command, args.source, args.data_dir, args.force) == ("rotations", "sonar", "/data", False)
    assert parser().parse_args(["rotations", "--source", "sonar", "--force"]).force


def test_exit_on_sigterm_raises_keyboard_interrupt():
    previous = signal.getsignal(signal.SIGTERM)
    try:
        main.exit_on_sigterm()
        with pytest.raises(KeyboardInterrupt):
            os.kill(os.getpid(), signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, previous)


def test_without_blacklisted():
    docs = [Document("1", "u", None), Document("2", "u", None)]
    assert without_blacklisted(docs, {"2"}) == [docs[0]]


def test_blacklist_entries():
    failed = [("1", "OcrError: ocrmypdf exited with 4: x" * 20), ("2", "OcrError: ocrmypdf exited with 15: y")]
    entries = blacklist_entries(failed, [], None)
    assert [(i, r) for i, r, _ in entries] == [("1", "ocr_output_invalid"), ("2", "ocr_worker_crashed")]
    assert len(entries[0][2]) == 300
    assert blacklist_entries(failed, ["2", "3"], "manual") == [
        ("1", "manual", failed[0][1][:300]), ("2", "manual", failed[1][1]), ("3", "manual", None)]


def test_parser_blacklist():
    args = parser().parse_args(["blacklist", "--source", "sonar", "--failed", "--id", "7", "--dry-run"])
    assert (args.command, args.failed, args.ids, args.dry_run, args.reason) == ("blacklist", True, ["7"], True, None)
