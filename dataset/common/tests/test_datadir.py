import os

import pytest

from ifage_common import datadir


def test_resolve_accepts_writable_dir(tmp_path):
    assert datadir.resolve(str(tmp_path)) == tmp_path
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("value", [None, ""])
def test_resolve_rejects_unset(value):
    with pytest.raises(datadir.DataDirError, match="not set"):
        datadir.resolve(value)


def test_resolve_rejects_missing(tmp_path):
    with pytest.raises(datadir.DataDirError, match="does not exist"):
        datadir.resolve(str(tmp_path / "unplugged"))


def test_resolve_rejects_file(tmp_path):
    target = tmp_path / "file"
    target.write_text("x")
    with pytest.raises(datadir.DataDirError, match="not a directory"):
        datadir.resolve(str(target))


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_resolve_rejects_read_only(tmp_path):
    tmp_path.chmod(0o500)
    try:
        with pytest.raises(datadir.DataDirError, match="not writable"):
            datadir.resolve(str(tmp_path))
    finally:
        tmp_path.chmod(0o700)


def test_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv(datadir.ENV_VAR, str(tmp_path))
    assert datadir.from_env() == tmp_path
