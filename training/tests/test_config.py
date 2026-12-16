import pytest

import cli
import core


def write(folder, name, text):
    (folder / f"{name}.toml").write_text(text)
    return folder


def test_defaults_are_stage1_settings():
    cfg = core.Config()
    assert (cfg.epochs, cfg.learning_rate, cfg.batch_size, cfg.warmup_ratio, cfg.weight_decay, cfg.seed) == (
        5, 5e-5, 8, 0.1, 0.01, 42)
    assert cfg.empty_window_ratio == 1 and cfg.head == "linear" and cfg.lr_scheduler == "linear"


def test_load_names_the_run_after_the_file_and_applies_overrides(tmp_path):
    write(tmp_path, "try", 'export = "s3"\nepochs = 2\noutside = ["doab:d2"]\n')
    cfg = core.load_config("try", {"epochs": 1.0, "seed": None}, folder=tmp_path)
    assert (cfg.run, cfg.config, cfg.export, cfg.epochs, cfg.seed) == ("try", "try", "s3", 1.0, 42)
    assert cfg.outside == ("doab:d2",) and cfg.outside_exports() == [("doab", "d2")]
    assert core.load_config("try", {"run": "other"}, folder=tmp_path).run == "other"


@pytest.mark.parametrize("text", ['epoch = 3\n', 'head = "cnn"\n', 'lr_scheduler = "step"\n',
                                  'empty_window_ratio = 1.5\n', 'outside = ["doab"]\n'])
def test_bad_settings_are_refused(tmp_path, text):
    write(tmp_path, "bad", text)
    with pytest.raises(core.ConfigError):
        core.load_config("bad", folder=tmp_path)


def test_missing_config_lists_known(tmp_path):
    write(tmp_path, "a", "")
    with pytest.raises(core.ConfigError, match="known: a"):
        core.load_config("b", folder=tmp_path)


@pytest.mark.parametrize("name", ["smoke", "baseline", "fast", "fast-freeze", "fast-lr", "fast-empty", "doab-ft", "doab-scratch"])
def test_shipped_configs_load(name):
    assert core.load_config(name).run == name


def test_cli_flags_override_the_file():
    args = cli.parser(["sonar"]).parse_args(["train", "fast", "--learning-rate", "1e-4", "--head", "mlp",
                                             "--outside", "doab:d1", "--run", "fast-mlp"])
    cfg = cli.config_from(args)
    assert (cfg.run, cfg.learning_rate, cfg.head, cfg.outside, cfg.max_docs) == (
        "fast-mlp", 1e-4, "mlp", ("doab:d1",), 3000)
