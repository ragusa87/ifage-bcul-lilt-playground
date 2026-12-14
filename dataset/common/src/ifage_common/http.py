import json
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Callable

DEFAULT_USER_AGENT = "bcul-ifage-harvester/0.1 (research dataset)"
RETRY_STATUS = {429, 500, 502, 503, 504}


class Fetcher:
    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        headers: dict[str, str] | None = None,
        delay: float = 0.1,
        retries: int = 4,
        backoff: float = 1.0,
        timeout: float = 60.0,
        urlopen: Callable = urllib.request.urlopen,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.headers = {"User-Agent": user_agent, **(headers or {})}
        self.delay = delay
        self.retries = retries
        self.backoff = backoff
        self.timeout = timeout
        self._urlopen = urlopen
        self._sleep = sleep

    def get_bytes(self, url: str) -> bytes:
        request = urllib.request.Request(url, headers=self.headers)
        for attempt in range(self.retries + 1):
            if self.delay:
                self._sleep(self.delay)
            try:
                with self._urlopen(request, timeout=self.timeout) as response:
                    return response.read()
            except urllib.error.HTTPError as error:
                if error.code not in RETRY_STATUS or attempt == self.retries:
                    raise
            except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError):
                if attempt == self.retries:
                    raise
            self._sleep(self.backoff * 2**attempt)
        raise AssertionError("unreachable")

    def get_json(self, url: str) -> dict:
        return json.loads(self.get_bytes(url))
