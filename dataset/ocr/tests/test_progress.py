import os
from types import SimpleNamespace

from rich.console import Console

from progress import Monitor, Stats, SystemRow, WorkerRow, fmt_duration, render, summary
from scheduler import Job
from state import Run


def stats_sample():
    stats = Stats(total=4)
    stats.add(Run("s", "1", "done", classification="scanned", pages=10, duration_s=20.0, peak_rss_mb=300))
    stats.add(Run("s", "2", "done", classification="mixed", pages=30, duration_s=40.0, peak_rss_mb=500))
    stats.add(Run("s", "3", "skipped", classification="born_digital", pages=50))
    return stats


def test_stats():
    stats = stats_sample()
    assert stats.statuses == {"done": 2, "skipped": 1}
    assert stats.classifications == {"scanned": 1, "mixed": 1, "born_digital": 1}
    assert stats.pages == 90
    assert stats.ocr_pages == 40
    assert stats.seconds_per_page == 1.5
    assert stats.pages_per_second(20) == 2.0
    assert stats.peak_rss_mb == 500
    assert stats.eta(30) == 10


def test_stats_empty():
    stats = Stats(total=2)
    assert stats.seconds_per_page == 0
    assert stats.pages_per_second(0) == 0
    assert stats.eta(5) is None


def test_fmt_duration():
    assert fmt_duration(65) == "01:05"
    assert fmt_duration(3725) == "1:02:05"
    assert fmt_duration(None) == "-"


def to_text(renderable):
    console = Console(width=120, record=True)
    console.print(renderable)
    return console.export_text()


def test_render_shows_workers_and_system():
    text = to_text(render(
        stats_sample(), 20.0,
        [WorkerRow("336366", 12, 61.0, 790.0, 1234.0)],
        SystemRow(55.0, 8192.0, 20480.0, 1),
    ))
    assert "3/4 documents" in text
    assert "2.00 pages/s" in text
    assert "336366" in text and "790" in text and "1234" in text
    assert "held back 1" in text


def test_summary():
    text = to_text(summary(stats_sample(), 20.0))
    assert "class scanned" in text
    assert "mean s/page" in text and "1.50" in text


def test_monitor_samples_own_process():
    monitor = Monitor()
    job = Job(SimpleNamespace(id="1"), started=0.0, pid=os.getpid(), pages=3)
    [row] = monitor.workers([job], now=5.0)
    assert row.id == "1" and row.pages == 3 and row.elapsed == 5.0
    assert row.rss_mb > 0
    assert monitor.system(held=2).held == 2
