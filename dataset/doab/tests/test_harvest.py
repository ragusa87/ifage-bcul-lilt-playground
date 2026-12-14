import json

import pytest

import harvest
import store
from tests.fixtures import hf_row


@pytest.fixture
def conn():
    connection = store.connect(":memory:")
    yield connection
    connection.close()


def reader(shards: dict):
    calls = []

    def read(path):
        calls.append(path)
        return shards[path]

    read.calls = calls
    return read


def test_run_stores_documents_raw_and_rejects(conn):
    read = reader({"s0": [hf_row("r1"), hf_row("r2", title=None)]})
    assert harvest.run(conn, ["s0"], read) == {"s0": 1}
    row = conn.execute("SELECT * FROM documents").fetchone()
    assert json.loads(row["authors"]) == ["Jane Doe"]
    assert conn.execute("SELECT COUNT(*) FROM raw_records").fetchone()[0] == 1
    assert conn.execute("SELECT reason FROM rejects WHERE id = 'r2'").fetchone()[0] == "missing_title_or_pdf"


def test_run_skips_finished_shards_unless_refresh(conn):
    read = reader({"s0": [hf_row("r1")], "s1": [hf_row("r2")]})
    harvest.run(conn, ["s0"], read)
    harvest.run(conn, ["s0", "s1"], read)
    assert read.calls == ["s0", "s1"]
    harvest.run(conn, ["s0"], read, refresh=True)
    assert read.calls == ["s0", "s1", "s0"]


def test_run_limit_counts_new_shards_only(conn):
    read = reader({"s0": [hf_row("r1")], "s1": [hf_row("r2")], "s2": [hf_row("r3")]})
    harvest.run(conn, ["s0"], read)
    assert list(harvest.run(conn, ["s0", "s1", "s2"], read, limit=1)) == ["s1"]


def test_reharvest_clears_previous_reject(conn):
    harvest.run(conn, ["s0"], reader({"s0": [hf_row("r1", title=None)]}))
    harvest.run(conn, ["s0"], reader({"s0": [hf_row("r1")]}), refresh=True)
    assert conn.execute("SELECT COUNT(*) FROM rejects").fetchone()[0] == 0


class RecordingProgress:
    def __init__(self):
        self.totals, self.advanced = [], 0

    def add_task(self, description, total):
        self.totals.append(total)
        return 0

    def update(self, *args, **kwargs):
        pass

    def advance(self, task, n=1):
        self.advanced += n


def test_run_reports_progress_per_new_shard(conn):
    read = reader({"s0": [hf_row("r1")], "s1": [hf_row("r2")]})
    harvest.run(conn, ["s0"], read)
    progress = RecordingProgress()
    harvest.run(conn, ["s0", "s1"], read, progress=progress)
    assert (progress.totals, progress.advanced) == ([1], 1)


def test_reparse_takes_the_language_from_008(conn):
    marc = json.dumps({"fields": [{"008": "240222s2019    xx |||||o     ||| 0|ita d"}]})
    harvest.run(conn, ["s0"], reader({"s0": [hf_row("r1", language="fre", raw_marc=marc), hf_row("r2", language="fre")]}))
    conn.execute("UPDATE documents SET language = 'fre'")
    assert harvest.reparse(conn) == 1
    assert dict(conn.execute("SELECT record_id, language FROM documents").fetchall()) == {"r1": "ita", "r2": "fre"}
    assert harvest.reparse(conn) == 0
