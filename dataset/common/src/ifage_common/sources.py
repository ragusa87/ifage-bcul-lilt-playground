import tomllib
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[3] / "sources.toml"


def entry(name: str, config: Path = CONFIG) -> dict:
    with config.open("rb") as f:
        sources = tomllib.load(f)
    if name not in sources:
        raise KeyError(f"{name} is not in {config}")
    return sources[name]


def raw_dir(data_root: Path, name: str, config: Path = CONFIG) -> Path:
    return data_root / entry(name, config)["raw_dir"]
