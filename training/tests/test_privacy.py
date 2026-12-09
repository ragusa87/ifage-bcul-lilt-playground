import json

import pytest

import config
import privacy
from config import SourceConfig

PUBLIC = SourceConfig("sonar", "sonar.ch", "ifage_public:ifage-public", "x", "label_documents", False)
PRIVATE = SourceConfig("patrinum", "patrinum", "ifage_private:", "y", "label_documents", True)


def test_run_is_private_when_any_source_or_init_is():
    assert not privacy.run_private([PUBLIC])
    assert privacy.run_private([PUBLIC, PRIVATE])
    assert privacy.run_private([PUBLIC], init_private=True)


def test_private_work_needs_swiss_host():
    privacy.require_swiss(False, "train", {})
    privacy.require_swiss(True, "train", {privacy.SWISS_VAR: "1"})
    with pytest.raises(privacy.PrivacyError):
        privacy.require_swiss(True, "train", {privacy.SWISS_VAR: "0"})


def test_weights_remote_never_public_for_private_runs():
    assert privacy.weights_remote("s2", True, {}) == "ifage_private:weights/s2"
    assert privacy.weights_remote("s1", False, {"IFAGE_PUBLIC_BUCKET": "b"}) == "ifage_public:b/weights/s1"


def test_missing_run_json_counts_as_private(tmp_path):
    assert privacy.read_private(tmp_path)
    (tmp_path / "run.json").write_text(json.dumps({"private": False}))
    assert not privacy.read_private(tmp_path)


def test_load_sources_reads_repo_config():
    sources = config.load_sources()
    assert not sources["sonar"].private and sources["patrinum"].private
    assert sources["sonar"].remote_input_dir("v1") == "ifage_public:ifage-public/sonar.ch/model-input/v1"
    assert sources["patrinum"].remote_input_dir("v1") == "ifage_private:patrinum/model-input/v1"


def test_missing_private_key_means_private(tmp_path):
    toml = tmp_path / "s.toml"
    toml.write_text('[x]\nraw_dir = "x/pdf"\nlabels_table = "t"\n')
    assert config.load_sources(toml)["x"].private


@pytest.mark.parametrize("run", ["", "../x", "a/b", ".hidden"])
def test_run_dir_rejects_bad_names(tmp_path, run):
    with pytest.raises(config.ConfigError):
        config.run_dir(tmp_path, run)
