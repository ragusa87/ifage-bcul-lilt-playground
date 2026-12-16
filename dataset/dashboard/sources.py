import re
import sqlite3
import tomllib
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parent / "sources.toml"
ROOT = HERE.parents[1]
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class Source:
    name: str
    db: Path
    table: str
    raw_dir: str
    enriched_dir: str
    fetch: bool = False
    labels_table: str = "label_documents"


def load_sources(config: Path = CONFIG, root: Path = ROOT) -> dict[str, Source]:
    sources = {}
    for name, entry in tomllib.loads(config.read_text()).items():
        for key in ("table", "labels_table"):
            if not IDENTIFIER.match(entry.get(key, "label_documents")):
                raise ValueError(f"invalid {key} for {name}: {entry[key]!r}")
        sources[name] = Source(name, root / entry["db"], entry["table"], entry["raw_dir"], entry["enriched_dir"],
                               entry.get("fetch", False),
                               entry.get("labels_table", "label_documents"))
    return sources


def connect(source: Source) -> sqlite3.Connection | None:
    if not source.db.exists():
        return None
    conn = sqlite3.connect(f"file:{source.db}?mode=ro", uri=True, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn
