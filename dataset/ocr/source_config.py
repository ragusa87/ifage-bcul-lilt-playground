import sys
import tomllib
from pathlib import Path


def load(config: Path, name: str) -> dict:
    sources = tomllib.loads(config.read_text())
    if name not in sources:
        raise SystemExit(f"unknown source {name!r}, known: {', '.join(sorted(sources))}")
    return sources[name]


def is_private(entry: dict) -> bool:
    return entry.get("private", True)


def docker_network_flag(config: Path, name: str) -> str:
    entry = load(config, name)
    return "--network none" if is_private(entry) or not entry.get("fetch", True) else ""


def remote(config: Path, name: str) -> str:
    entry = load(config, name)
    if "remote" not in entry:
        raise SystemExit(f"source {name!r} has no remote in {config.name}")
    return entry["remote"]


def push_target(config: Path, name: str) -> str:
    root = remote(config, name)
    return f"{root}{'' if root.endswith(':') else '/'}{load(config, name)['enriched_dir']}"


def pdfs_target(config: Path, name: str) -> str:
    root = remote(config, name)
    return f"{root}{'' if root.endswith(':') else '/'}{load(config, name)['raw_dir']}"


def field(key: str):
    return lambda config, name: load(config, name)[key]


COMMANDS = {
    "network": docker_network_flag,
    "remote": remote,
    "push-target": push_target,
    "pdfs-target": pdfs_target,
    "db": field("db"),
    "db-remote": field("db_remote"),
    "raw-dir": field("raw_dir"),
    "enriched-dir": field("enriched_dir"),
}

if __name__ == "__main__":
    print(COMMANDS[sys.argv[1]](Path(sys.argv[2]), sys.argv[3]))
