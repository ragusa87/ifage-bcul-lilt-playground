import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from config import SourceConfig

SWISS_VAR = "IFAGE_SWISS_HOST"
PUBLIC_BUCKET_VAR = "IFAGE_PUBLIC_BUCKET"


class PrivacyError(RuntimeError):
    pass


def is_swiss(environ: Mapping[str, str] = os.environ) -> bool:
    return environ.get(SWISS_VAR, "").strip() == "1"


def require_swiss(private: bool, action: str, environ: Mapping[str, str] = os.environ) -> None:
    if private and not is_swiss(environ):
        raise PrivacyError(f"{action} touches private data and runs only on a Swiss host ({SWISS_VAR}=1 in .env)")


def run_private(sources: Iterable[SourceConfig], init_private: bool = False) -> bool:
    return init_private or any(s.private for s in sources)


def read_private(run_path: Path) -> bool:
    meta = run_path / "run.json"
    return json.loads(meta.read_text()).get("private", True) if meta.exists() else True


def weights_remote(run: str, private: bool, environ: Mapping[str, str] = os.environ) -> str:
    if private:
        return f"ifage_private:weights/{run}"
    return f"ifage_public:{environ.get(PUBLIC_BUCKET_VAR, 'ifage-public')}/weights/{run}"
