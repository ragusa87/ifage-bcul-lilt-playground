import threading
import time

from scheduler import Scheduler


class Tracker:
    def __init__(self, delay=0.05, fail=()):
        self.delay = delay
        self.fail = set(fail)
        self.running = 0
        self.peak = 0
        self.lock = threading.Lock()

    def __call__(self, job):
        with self.lock:
            self.running += 1
            self.peak = max(self.peak, self.running)
        time.sleep(self.delay)
        with self.lock:
            self.running -= 1
        if job.item in self.fail:
            raise RuntimeError(f"failed {job.item}")
        return job.item * 10


def run(scheduler, items):
    results = {}
    scheduler.run(items, lambda item, result: results.__setitem__(item, result), tick=0.01)
    return results


def test_runs_in_parallel():
    tracker = Tracker()
    results = run(Scheduler(tracker, jobs=3), range(9))
    assert results == {i: i * 10 for i in range(9)}
    assert tracker.peak == 3


def test_single_job_is_sequential():
    tracker = Tracker(delay=0.01)
    run(Scheduler(tracker, jobs=1), range(4))
    assert tracker.peak == 1


def test_failure_does_not_stop_the_run():
    results = run(Scheduler(Tracker(fail={2}), jobs=2), range(5))
    assert isinstance(results[2], RuntimeError)
    assert [results[i] for i in (0, 1, 3, 4)] == [0, 10, 30, 40]


def test_memory_gate_holds_new_jobs_but_keeps_one_running():
    tracker = Tracker()
    held = []
    scheduler = Scheduler(tracker, jobs=4, min_free=2**30, available=lambda: 2**20)
    scheduler.run(range(5), lambda item, result: None, on_tick=lambda s: held.append(s.held), tick=0.01)
    assert tracker.peak == 1
    assert max(held) == 3
    assert held[-1] == 0


def test_memory_gate_open_when_memory_available():
    tracker = Tracker()
    run(Scheduler(tracker, jobs=4, min_free=2**30, available=lambda: 2**33), range(8))
    assert tracker.peak == 4


def test_active_jobs_are_visible_to_the_tick():
    seen = []
    scheduler = Scheduler(Tracker(), jobs=2)
    scheduler.run(range(2), lambda item, result: None, on_tick=lambda s: seen.append(sorted(j.item for j in s.active)), tick=0.01)
    assert seen[0] == [0, 1]
    assert seen[-1] == []
