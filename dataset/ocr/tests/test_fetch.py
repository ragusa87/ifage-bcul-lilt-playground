import pytest

import pytest

from fetch import MissingRawError, NotAPdfError, ensure_raw, obtain_raw


def test_ensure_raw_downloads_once(tmp_path):
    calls = []

    def fetch(url):
        calls.append(url)
        return b"%PDF-1.7 synthetic"

    path = tmp_path / "raw" / "1.pdf"
    assert ensure_raw(path, "https://x/1.pdf", fetch) is True
    assert ensure_raw(path, "https://x/1.pdf", fetch) is False
    assert calls == ["https://x/1.pdf"]
    assert path.read_bytes() == b"%PDF-1.7 synthetic"
    assert path.stat().st_mode & 0o777 == 0o644


def test_ensure_raw_rejects_non_pdf(tmp_path):
    path = tmp_path / "1.pdf"
    with pytest.raises(NotAPdfError):
        ensure_raw(path, "https://x/1.pdf", lambda url: b"<html>")
    assert not path.exists()
    assert list(tmp_path.iterdir()) == []


def test_obtain_raw_without_fetch_uses_existing_file(tmp_path):
    path = tmp_path / "1.pdf"
    path.write_bytes(b"%PDF-1.7")
    assert obtain_raw(path, "u", False, lambda url: pytest.fail("fetched")) is False


def test_obtain_raw_without_fetch_raises_on_missing(tmp_path):
    with pytest.raises(MissingRawError):
        obtain_raw(tmp_path / "1.pdf", "u", False, lambda url: pytest.fail("fetched"))


def test_obtain_raw_with_fetch_downloads(tmp_path):
    assert obtain_raw(tmp_path / "1.pdf", "u", True, lambda url: b"%PDF-1.7") is True
