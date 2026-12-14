import io
import urllib.error

import pytest

from ifage_common.http import Fetcher


class FakeOpen:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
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
    assert len(opener.requests) == 3
    assert sleeps == [1, 2]


def test_does_not_retry_4xx():
    opener = FakeOpen([http_error(400)])
    with pytest.raises(urllib.error.HTTPError):
        Fetcher(delay=0, urlopen=opener, sleep=lambda _: None).get_bytes("https://x")
    assert len(opener.requests) == 1


def test_gives_up_after_retries():
    opener = FakeOpen([http_error(500)] * 3)
    with pytest.raises(urllib.error.HTTPError):
        Fetcher(delay=0, retries=2, urlopen=opener, sleep=lambda _: None).get_bytes("https://x")
    assert len(opener.requests) == 3


def test_sends_user_agent_and_extra_headers():
    opener = FakeOpen([b"x"])
    Fetcher("ua/1", {"Authorization": "Token t"}, delay=0, urlopen=opener).get_bytes("https://x")
    assert opener.requests[0].get_header("User-agent") == "ua/1"
    assert opener.requests[0].get_header("Authorization") == "Token t"


def test_waits_delay_before_each_request():
    sleeps = []
    Fetcher(delay=0.5, urlopen=FakeOpen([b"x"]), sleep=sleeps.append).get_bytes("https://x")
    assert sleeps == [0.5]
