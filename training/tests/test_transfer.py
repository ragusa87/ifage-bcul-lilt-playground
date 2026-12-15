import json
import shutil
import sqlite3
from pathlib import Path

import pytest

import fetch
import weights
from config import SourceConfig

PUBLIC = SourceConfig("sonar", "sonar.ch", "ifage_public:ifage-public", "remote:sonar.db", "label_documents")


def make_db(path, source="sonar"):
    conn = sqlite3.connect(path)
    conn.executescript("""
    CREATE TABLE exports (source TEXT, name TEXT, input_version TEXT);
    CREATE TABLE export_documents (source TEXT, export TEXT, id TEXT, status TEXT, file TEXT, sha256 TEXT);
    """)
    conn.execute("INSERT INTO exports VALUES (?, 's1', 'v1')", (source,))
    return conn


class FakeRemote:
    def __init__(self, tmp_path, db, files):
        self.db, self.files, self.calls = db, files, []

    def __call__(self, args):
        self.calls.append(list(args))
        if args[0] == "copyto":
            shutil.copy(self.db, args[2])
        elif args[0] == "copy":
            for name, data in self.files.items():
                (Path(args[2]) / name).write_bytes(data)


def test_pull_export_copies_db_and_listed_files(tmp_path):
    remote_db = tmp_path / "remote.db"
    conn = make_db(remote_db)
    good = b"good"
    conn.execute("INSERT INTO export_documents VALUES ('sonar', 's1', '1', 'built', 'sonar.ch/model-input/v1/1.parquet', ?)",
                 (fetch.hashlib.sha256(good).hexdigest(),))
    conn.execute("INSERT INTO export_documents VALUES ('sonar', 's1', '2', 'built', 'sonar.ch/model-input/v1/2.parquet', 'x')")
    conn.execute("INSERT INTO export_documents VALUES ('sonar', 's1', '3', 'failed', NULL, NULL)")
    conn.commit()
    conn.close()
    root = tmp_path / "data"
    fake = FakeRemote(tmp_path, remote_db, {"1.parquet": good, "2.parquet": b"corrupt"})
    result = fetch.pull_export(PUBLIC, "s1", root, fake)
    assert (root / "training/sonar.db").exists()
    assert result.files == 2 and result.mismatched == ["sonar.ch/model-input/v1/2.parquet"]
    assert fake.calls[1][1] == "ifage_public:ifage-public/sonar.ch/model-input/v1"


def write_run(root, run, meta):
    path = root / "weights" / run
    path.mkdir(parents=True)
    (path / "run.json").write_text(json.dumps(meta))
    return path


def test_weights_remote_uses_the_public_bucket():
    assert weights.weights_remote("s1", {"IFAGE_PUBLIC_BUCKET": "b"}) == "ifage_public:b/weights/s1"
    assert weights.weights_remote("s1", {}) == "ifage_public:ifage-public/weights/s1"


def test_push_goes_to_public_bucket(tmp_path):
    write_run(tmp_path, "s1", {"private": False})
    calls = []
    assert weights.push("s1", tmp_path, calls.append).startswith("ifage_public:")
    assert "checkpoints/**" in calls[0]


def test_pull_accepts_old_run_json(tmp_path):
    local = weights.pull("s1", tmp_path, lambda args: write_run(tmp_path, "s1", {"private": False}))
    assert local == tmp_path / "weights" / "s1"
    with pytest.raises(FileNotFoundError):
        weights.pull("s2", tmp_path, lambda args: None)


def test_copy_local_db_snapshots_repo_db(tmp_path):
    repo = tmp_path / "repo"
    make_db(repo.mkdir() or repo / "s.db").commit()
    source = SourceConfig("sonar", "sonar.ch", None, None, "label_documents", "s.db")
    copied = fetch.copy_local_db(source, tmp_path / "data", repo)
    assert sqlite3.connect(copied).execute("SELECT input_version FROM exports").fetchone() == ("v1",)
