import multiprocessing
from collections import Counter
from collections.abc import Callable, Hashable, Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool


class WorkerCrashed(RuntimeError):
    pass


def spawn_pool(workers: int) -> ProcessPoolExecutor:
    return ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn"))


def isolated(fn: Callable, *args):
    with spawn_pool(1) as pool:
        try:
            return pool.submit(fn, *args).result()
        except BrokenProcessPool as exc:
            raise WorkerCrashed(f"{fn.__name__} crashed its worker process") from exc


def run_tolerant(
    fn: Callable, items: Iterable, key: Callable[[object], Hashable], workers: int,
    on_result: Callable[[object, object], None], on_crash: Callable[[object, WorkerCrashed], None],
) -> None:
    pending, breaks = list(items), Counter()
    while pending:
        suspects = [item for item in pending if breaks[key(item)] >= 2]
        batch = [item for item in pending if breaks[key(item)] < 2]
        pending = []
        if batch:
            with spawn_pool(workers) as pool:
                futures = {pool.submit(fn, item): item for item in batch}
                for future in as_completed(futures):
                    item = futures[future]
                    try:
                        result = future.result()
                    except BrokenProcessPool:
                        breaks[key(item)] += 1
                        pending.append(item)
                        continue
                    on_result(item, result)
        for item in suspects:
            try:
                on_result(item, isolated(fn, item))
            except WorkerCrashed as exc:
                on_crash(item, exc)
