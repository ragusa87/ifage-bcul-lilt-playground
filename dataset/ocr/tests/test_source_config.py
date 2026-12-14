import pytest

from source_config import docker_network_flag, pdfs_target, push_target, remote

CONFIG = """
[public]
db = "x"
private = false

[explicit]
db = "x"
private = false
fetch = true

[unmarked]
db = "x"

[nda_fetching]
db = "x"
private = true
fetch = true

[private]
db = "x"
fetch = false
remote = "ifage_private:"
"""


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "sources.toml"
    path.write_text(CONFIG)
    return path


@pytest.mark.parametrize(("name", "flag"), [
    ("public", ""), ("explicit", ""), ("private", "--network none"), ("unmarked", "--network none"),
    ("nda_fetching", "--network none"),
])
def test_network_flag(config, name, flag):
    assert docker_network_flag(config, name) == flag


def test_unknown_source_exits(config):
    with pytest.raises(SystemExit):
        docker_network_flag(config, "nope")


def test_repo_sources_keep_patrinum_offline():
    from pathlib import Path

    config = Path(__file__).resolve().parents[2] / "sources.toml"
    assert docker_network_flag(config, "patrinum") == "--network none"
    assert docker_network_flag(config, "sonar") == ""


def test_remote(config):
    assert remote(config, "private") == "ifage_private:"
    with pytest.raises(SystemExit):
        remote(config, "public")


def test_repo_sources_push_sonar_public_and_patrinum_private():
    from pathlib import Path

    config = Path(__file__).resolve().parents[2] / "sources.toml"
    assert remote(config, "sonar").startswith("ifage_public:")
    assert remote(config, "patrinum") == "ifage_private:"


def test_push_target_joins_remote_and_enriched_dir(tmp_path):
    path = tmp_path / "sources.toml"
    path.write_text('[a]\nenriched_dir = "a/enriched/pdf"\nremote = "r:bucket"\n[b]\nenriched_dir = "b/e"\nremote = "crypt:"\n')
    assert push_target(path, "a") == "r:bucket/a/enriched/pdf"
    assert push_target(path, "b") == "crypt:b/e"


def test_pdfs_target_joins_remote_and_raw_dir(tmp_path):
    path = tmp_path / "sources.toml"
    path.write_text('[a]\nremote = "r:bucket"\nraw_dir = "a/pdf"\n[b]\nremote = "crypt:"\nraw_dir = "b/pdf"\n')
    assert pdfs_target(path, "a") == "r:bucket/a/pdf"
    assert pdfs_target(path, "b") == "crypt:b/pdf"
