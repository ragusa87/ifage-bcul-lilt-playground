import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES_TOML = ROOT / "dataset" / "sources.toml"
DATA_DIR_VAR = "IFAGE_DATA_DIR"
BASE_MODEL = "nielsr/lilt-xlm-roberta-base"
LABELS = ("O", "B-TITLE", "I-TITLE", "B-AUTHOR", "I-AUTHOR", "B-DATE", "I-DATE")


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class SourceConfig:
    name: str
    data_root: str
    remote: str | None
    db_remote: str | None
    labels_table: str
    private: bool
    db: str | None = None

    def input_dir(self, version: str) -> str:
        return f"{self.data_root}/model-input/{version}"

    def remote_input_dir(self, version: str) -> str:
        remote = self.remote or ""
        joiner = "" if remote.endswith((":", "/")) else "/"
        return f"{remote}{joiner}{self.input_dir(version)}"


def load_sources(path: Path = SOURCES_TOML) -> dict[str, SourceConfig]:
    sources = {}
    for name, entry in tomllib.loads(path.read_text()).items():
        if "labels_table" not in entry:
            continue
        sources[name] = SourceConfig(name, Path(entry["raw_dir"]).parent.as_posix(), entry.get("remote"),
                                     entry.get("db_remote"), entry["labels_table"], entry.get("private", True),
                                     entry.get("db"))
    return sources


def data_dir(environ: Mapping[str, str] = os.environ) -> Path:
    value = environ.get(DATA_DIR_VAR)
    if not value or not Path(value).expanduser().is_dir():
        raise ConfigError(f"{DATA_DIR_VAR} must point to an existing directory (see .env.example)")
    return Path(value).expanduser()


def db_path(root: Path, source: SourceConfig) -> Path:
    return root / "training" / f"{source.name}.db"


def run_dir(root: Path, run: str) -> Path:
    if not run or "/" in run or run.startswith("."):
        raise ConfigError(f"invalid run name {run!r}")
    return root / "weights" / run
