import pytest

from fetch import NotAPdfError, ensure_raw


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
