import os
import tempfile
import urllib.request
from collections.abc import Callable
from pathlib import Path

USER_AGENT = "bcul-ifage-ocr/0.1"


class NotAPdfError(ValueError):
    pass


def download(url: str, timeout: float = 120) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def ensure_raw(path: Path, url: str, fetch: Callable[[str], bytes] = download) -> bool:
    if path.exists():
        return False
    data = fetch(url)
    if not data.startswith(b"%PDF-"):
        raise NotAPdfError(f"{url} did not return a PDF ({len(data)} bytes)")
    write_atomic(path, data)
    return True


class MissingRawError(FileNotFoundError):
    pass


def obtain_raw(path: Path, url: str, allow_fetch: bool, fetch: Callable[[str], bytes] = download) -> bool:
    if allow_fetch:
        return ensure_raw(path, url, fetch)
    if not path.exists():
        raise MissingRawError(f"raw PDF missing and fetching is disabled for this source: {path.name}")
    return False
