import sys
import tomllib
from pathlib import Path


def docker_network_flag(config: Path, name: str) -> str:
    sources = tomllib.loads(config.read_text())
    if name not in sources:
        raise SystemExit(f"unknown source {name!r}, known: {', '.join(sorted(sources))}")
    return "" if sources[name].get("fetch", True) else "--network none"


if __name__ == "__main__":
    print(docker_network_flag(Path(sys.argv[1]), sys.argv[2]))
