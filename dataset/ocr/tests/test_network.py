import pytest

from network import docker_network_flag

CONFIG = """
[public]
db = "x"

[explicit]
db = "x"
fetch = true

[private]
db = "x"
fetch = false
"""


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "sources.toml"
    path.write_text(CONFIG)
    return path


@pytest.mark.parametrize(("name", "flag"), [("public", ""), ("explicit", ""), ("private", "--network none")])
def test_network_flag(config, name, flag):
    assert docker_network_flag(config, name) == flag


def test_unknown_source_exits(config):
    with pytest.raises(SystemExit):
        docker_network_flag(config, "nope")


def test_repo_sources_keep_patrinum_offline():
    from pathlib import Path

    config = Path(__file__).resolve().parents[1] / "sources.toml"
    assert docker_network_flag(config, "patrinum") == "--network none"
