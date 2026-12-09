import argparse
import os
import random
import time
from dataclasses import asdict

from ifage_common import datadir
from ifage_common.pool import run_tolerant
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table

import export_cmd
import split_cmd
import stats
import store
from labels import Thresholds
from sources import load_sources, source_docs
from worker import Task, run

PARAMS_VERSION = 2
SOURCES = load_sources()


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    loc = sub.add_parser("locate", help="find every title, author and year match in each PDF")
    loc.add_argument("--source", choices=sorted(SOURCES), required=True)
    loc.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    loc.add_argument("--limit", type=int, help="seeded random sample of this many pending documents")
    loc.add_argument("--seed", type=int, default=42)
    loc.add_argument("--jobs", type=int, default=2)
    loc.add_argument("--force", action="store_true", help="redo documents already located")
    loc.add_argument("--title-threshold", type=float, default=90)
    loc.add_argument("--author-threshold", type=float, default=90)
    split_cmd.add_parsers(sub, sorted(SOURCES))
    export_cmd.add_parsers(sub, sorted(SOURCES))
    st = sub.add_parser("stats", help="print where labels were found (views in the source DB)")
    st.add_argument("--source", choices=sorted(SOURCES), required=True)
    return p


FIELDS = ("title", "author", "date")


def pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "-"


def rates_table(rows: list[dict], by: str | None, title: str) -> Table:
    table = Table(*([by] if by else []), "field", "labelled", "found", "rate", title=title)
    for r in rows:
        table.add_row(*([str(r[by])] if by else []), r["field"], str(r["labelled"]), str(r["found"]),
                      pct(r["found"], r["labelled"]))
    return table


def histogram_table(hist: dict, buckets: list, label, title: str) -> Table:
    table = Table("page", *FIELDS, title=title)
    totals = {f: sum(hist.get(f, {}).values()) for f in FIELDS}
    for bucket in buckets:
        table.add_row(label(bucket), *(pct(hist.get(f, {}).get(bucket, 0), totals[f]) for f in FIELDS))
    return table


def cmd_stats(args, console: Console) -> int:
    source = SOURCES[args.source]
    conn = store.connect(str(source.db))
    stats.ensure_views(conn, source.meta_sql)
    docs = dict(conn.execute("SELECT status, COUNT(*) FROM label_docs WHERE source = ? GROUP BY status",
                             (source.name,)).fetchall())
    console.print(f"documents: {docs}")
    console.print(rates_table(stats.found_rates(conn, source.name), None, "Labels found in the PDF"))
    console.print(rates_table(stats.found_rates(conn, source.name, "layer"), "layer", "By PDF layer"))
    by_kind = stats.found_rates(conn, source.name, "kind")
    top = sorted({r["kind"] for r in by_kind}, key=lambda k: -sum(r["labelled"] for r in by_kind if r["kind"] == k))
    console.print(rates_table([r for r in by_kind if r["kind"] in top[:8]], "kind", "By kind (8 largest)"))
    console.print(histogram_table(stats.histogram(conn, "label_first_page", "page", source.name), list(range(1, 12)),
                                  lambda b: ">10" if b == 11 else str(b), "First match page (% of found)"))
    console.print(histogram_table(stats.histogram(conn, "label_last_page", "from_end", source.name),
                                  list(range(1, 7)), lambda b: ">5 from end" if b == 6 else f"last-{b - 1}",
                                  "Match closest to the end (% of found)"))
    for field in (*FIELDS, "all"):
        grid = stats.window(conn, source.name, field)
        table = Table("first N", *(f"+ last {m}" for m in stats.LAST_PAGES),
                      title=f"{field}: found labels covered by first N + last M pages")
        for n in stats.FIRST_PAGES:
            table.add_row(str(n), *(pct(grid[(n, m)][1], grid[(n, m)][0]) if (n, m) in grid else "-"
                                    for m in stats.LAST_PAGES))
        console.print(table)
    for view, column, title in (("label_first_position", "band", "First match vertical position"),
                                ("label_match_counts", "matches", "Matches per document")):
        hist = stats.histogram(conn, view, column, source.name)
        buckets = sorted({b for f in hist.values() for b in f}, key=str)
        console.print(histogram_table(hist, buckets, str, f"{title} (% of found)"))
    return 0


def select(docs, done: set[tuple[str, str]], limit: int | None, seed: int, force: bool):
    todo = [d for d in docs if force or d.key not in done]
    if limit:
        todo = random.Random(seed).sample(todo, min(limit, len(todo)))
    return todo


def cmd_locate(args, console: Console) -> int:
    try:
        data_dir = datadir.resolve(args.data_dir)
    except datadir.DataDirError as error:
        console.print(f"[red]{error}")
        return 2
    source = SOURCES[args.source]
    conn = store.connect(str(source.db))
    thresholds = Thresholds(title=args.title_threshold, author=args.author_threshold)
    params = {"version": PARAMS_VERSION, **asdict(thresholds)}
    docs = source_docs(conn, source, data_dir)
    pruned = store.prune(conn, source.name, {d.key for d in docs})
    if pruned:
        console.print(f"removed {pruned} stale document layers")
    todo = select(docs, store.located_ids(conn, source.name), args.limit, args.seed, args.force)
    ready = [d for d in todo if d.pdf]
    for doc in todo:
        if not doc.pdf:
            store.save(conn, source.name, doc.id, "skipped", layer=doc.layer, reason=doc.reason)
            conn.commit()
    conn.commit()
    console.print(f"{len(todo)} document layers selected, {len(ready)} with a PDF, {len(todo) - len(ready)} skipped")
    counts = {"located": 0, "failed": 0}
    started = time.monotonic()
    columns = (TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), TimeElapsedColumn(),
               TimeRemainingColumn())
    with Progress(*columns, console=console) as progress:
        bar = progress.add_task("locate", total=len(ready))

        def record(task: Task, status: str, result=None, reason=None):
            store.save(conn, source.name, task.id, status, layer=task.layer, reason=reason,
                       pages=result.pages if result else None, params=params,
                       locations=result.locations if result else [])
            conn.commit()
            counts[status] += 1
            progress.advance(bar)

        run_tolerant(
            run, [Task(d.id, d.layer, d.pdf, d.labels, thresholds) for d in ready], key=lambda t: f"{t.id}/{t.layer}",
            workers=args.jobs,
            on_result=lambda t, r: record(t, "failed" if r.error else "located", r, r.error),
            on_crash=lambda t, e: record(t, "failed", reason=str(e)),
        )
    conn.commit()
    console.print(f"located {counts['located']}, failed {counts['failed']} in {time.monotonic() - started:.0f} s")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    console = Console()
    if args.command == "build":
        return export_cmd.cmd_build(args, SOURCES, console)
    if args.command == "push":
        return export_cmd.cmd_push(args, SOURCES, console)
    if args.command == "split":
        return split_cmd.cmd_split(args, SOURCES, console)
    if args.command == "pin":
        return split_cmd.cmd_pin(args, SOURCES, console)
    return {"locate": cmd_locate, "stats": cmd_stats}[args.command](args, console)


if __name__ == "__main__":
    raise SystemExit(main())
