from collections import Counter
from dataclasses import dataclass, field

import psutil
from rich.console import Group
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text

from procs import TreeSampler
from scheduler import Job
from state import Run


@dataclass
class Stats:
    total: int
    finished: int = 0
    statuses: Counter = field(default_factory=Counter)
    classifications: Counter = field(default_factory=Counter)
    pages: int = 0
    ocr_pages: int = 0
    ocr_seconds: float = 0.0
    peak_rss_mb: float = 0.0

    def add(self, run: Run) -> None:
        self.finished += 1
        self.statuses[run.status] += 1
        if run.classification:
            self.classifications[run.classification] += 1
        self.pages += run.pages or 0
        if run.status == "done":
            self.ocr_pages += run.pages or 0
            self.ocr_seconds += run.duration_s or 0.0
            self.peak_rss_mb = max(self.peak_rss_mb, run.peak_rss_mb or 0.0)

    def pages_per_second(self, elapsed: float) -> float:
        return self.ocr_pages / elapsed if elapsed > 0 else 0.0

    @property
    def seconds_per_page(self) -> float:
        return self.ocr_seconds / self.ocr_pages if self.ocr_pages else 0.0

    def eta(self, elapsed: float) -> float | None:
        if not self.finished:
            return None
        return elapsed / self.finished * (self.total - self.finished)


@dataclass(frozen=True)
class WorkerRow:
    id: str
    pages: int | None
    elapsed: float
    cpu_percent: float
    rss_mb: float


@dataclass(frozen=True)
class SystemRow:
    cpu_percent: float
    used_mb: float
    available_mb: float
    held: int


def fmt_duration(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def render(stats: Stats, elapsed: float, workers: list[WorkerRow], system: SystemRow) -> Group:
    header = Text(
        f"{stats.finished}/{stats.total} docs  "
        f"{stats.pages_per_second(elapsed):.2f} pages/s  "
        f"failed {stats.statuses['failed']}  "
        f"{fmt_duration(elapsed)}  ETA {fmt_duration(stats.eta(elapsed))}"
    )
    table = Table(expand=False, box=None, header_style="bold")
    for column in ("id", "pages", "elapsed", "CPU%", "RSS MB"):
        table.add_column(column, justify="right")
    for w in workers:
        table.add_row(w.id, "-" if w.pages is None else str(w.pages), fmt_duration(w.elapsed),
                      f"{w.cpu_percent:.0f}", f"{w.rss_mb:.0f}")
    footer = Text(
        f"system CPU {system.cpu_percent:.0f}%  memory used {system.used_mb / 1024:.1f} GB  "
        f"available {system.available_mb / 1024:.1f} GB  held back {system.held}",
        style="dim",
    )
    top = Table.grid(padding=(0, 1))
    top.add_row(ProgressBar(total=max(stats.total, 1), completed=stats.finished, width=30), header)
    return Group(top, table, footer)


def summary(stats: Stats, elapsed: float) -> Table:
    table = Table(title="OCR summary", show_header=False)
    table.add_column("metric")
    table.add_column("value", justify="right")
    for status, count in sorted(stats.statuses.items()):
        table.add_row(f"status {status}", str(count))
    for classification, count in sorted(stats.classifications.items()):
        table.add_row(f"class {classification}", str(count))
    table.add_row("pages (all analysed)", str(stats.pages))
    table.add_row("pages OCRed (done docs)", str(stats.ocr_pages))
    table.add_row("wall time", fmt_duration(elapsed))
    table.add_row("pages/s", f"{stats.pages_per_second(elapsed):.2f}")
    table.add_row("mean s/page", f"{stats.seconds_per_page:.2f}")
    table.add_row("peak RSS MB", f"{stats.peak_rss_mb:.0f}")
    return table


class Monitor:
    def __init__(self, sampler: TreeSampler | None = None):
        self.sampler = sampler or TreeSampler()
        psutil.cpu_percent(None)

    def workers(self, jobs: list[Job], now: float) -> list[WorkerRow]:
        rows = []
        for job in jobs:
            cpu, rss = self.sampler.sample(job.pid) if job.pid else (0.0, 0)
            rows.append(WorkerRow(str(job.item.id), job.pages, now - job.started, cpu, rss / 2**20))
        return rows

    def system(self, held: int) -> SystemRow:
        memory = psutil.virtual_memory()
        return SystemRow(psutil.cpu_percent(None), memory.used / 2**20, memory.available / 2**20, held)
