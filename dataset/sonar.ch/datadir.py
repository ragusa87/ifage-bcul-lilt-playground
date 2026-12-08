import os
import uuid
from pathlib import Path

ENV_VAR = "IFAGE_DATA_DIR"


class DataDirError(RuntimeError):
    pass


def resolve(value: str | None) -> Path:
    if not value:
        raise DataDirError(f"{ENV_VAR} is not set; add it to .env (see .env.example)")
    path = Path(value).expanduser()
    if not path.exists():
        raise DataDirError(f"{ENV_VAR}={path} does not exist; is the drive mounted?")
    if not path.is_dir():
        raise DataDirError(f"{ENV_VAR}={path} is not a directory")
    probe = path / f".write-test-{uuid.uuid4().hex}"
    try:
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as error:
        raise DataDirError(f"{ENV_VAR}={path} is not writable: {error.strerror}") from error
    return path


def from_env() -> Path:
    return resolve(os.environ.get(ENV_VAR))
