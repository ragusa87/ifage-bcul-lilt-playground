from pathlib import Path

import pytest

from ifage_common import sources


def test_raw_dir_reads_entry(tmp_path):
    config = tmp_path / "sources.toml"
    config.write_text('[a]\nraw_dir = "a/pdf"\n')
    assert sources.raw_dir(Path("/data"), "a", config) == Path("/data/a/pdf")
    with pytest.raises(KeyError):
        sources.entry("b", config)


def test_repo_config_has_every_source():
    for name in ("sonar", "doab", "patrinum"):
        assert sources.entry(name)["raw_dir"]
