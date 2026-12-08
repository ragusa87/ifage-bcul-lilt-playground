import time
from collections import deque
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any

import psutil


@dataclass
class Job:
    item: Any
    started: float
    pid: int | None = None
    pages: int | None = None


def available_memory() -> int:
    return psutil.virtual_memory().available


class Scheduler:
    def __init__(
        self,
        runner: Callable[[Job], Any],
        jobs: int = 1,
        min_free: int = 0,
        available: Callable[[], int] = available_memory,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.runner = runner
        self.jobs = max(1, jobs)
        self.min_free = min_free
        self.available = available
        self.clock = clock
        self.active: list[Job] = []
        self.held = 0

    def _call(self, job: Job) -> Any:
        try:
            return self.runner(job)
        except Exception as exc:
            return exc

    def _start(self, pool: ThreadPoolExecutor, pending: deque, futures: dict[Future, Job]) -> None:
        self.held = 0
        while pending and len(futures) < self.jobs:
            if futures and self.available() < self.min_free:
                self.held = min(len(pending), self.jobs - len(futures))
                return
            job = Job(pending.popleft(), self.clock())
            futures[pool.submit(self._call, job)] = job

    def run(
        self,
        items: Iterable[Any],
        on_result: Callable[[Any, Any], None],
        on_tick: Callable[["Scheduler"], None] = lambda scheduler: None,
        tick: float = 1.0,
    ) -> None:
        pending = deque(items)
        futures: dict[Future, Job] = {}
        with ThreadPoolExecutor(self.jobs) as pool:
            while pending or futures:
                self._start(pool, pending, futures)
                self.active = list(futures.values())
                on_tick(self)
                done, _ = wait(futures, timeout=tick, return_when=FIRST_COMPLETED)
                for future in done:
                    job = futures.pop(future)
                    on_result(job.item, future.result())
            self.active = []
            on_tick(self)
