import io
import urllib.error

import pytest

from http_client import Fetcher


class FakeOpen:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def __call__(self, request, timeout):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return io.BytesIO(outcome)


def http_error(code):
    return urllib.error.HTTPError("https://x", code, "err", {}, None)


def test_retries_on_5xx_and_timeouts():
    opener = FakeOpen([http_error(503), TimeoutError(), b'{"ok": 1}'])
    sleeps = []
    fetcher = Fetcher(delay=0, backoff=1, urlopen=opener, sleep=sleeps.append)
    assert fetcher.get_json("https://x") == {"ok": 1}
    assert opener.calls == 3
    assert sleeps == [1, 2]


def test_does_not_retry_4xx():
    opener = FakeOpen([http_error(400)])
    with pytest.raises(urllib.error.HTTPError):
        Fetcher(delay=0, urlopen=opener, sleep=lambda _: None).get_bytes("https://x")
    assert opener.calls == 1


def test_gives_up_after_retries():
    opener = FakeOpen([http_error(500)] * 3)
    with pytest.raises(urllib.error.HTTPError):
        Fetcher(delay=0, retries=2, urlopen=opener, sleep=lambda _: None).get_bytes("https://x")
    assert opener.calls == 3
