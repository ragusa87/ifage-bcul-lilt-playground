import hashlib
import json
import os
import random
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from ifage_common import datadir, window
from ifage_common.pool import run_tolerant
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn, TimeRemainingColumn
from rich.table import Table

import split
import store
from bio import TAGGING
from export_cmd import git_commit
from sources import Doc, Source, best_layers, has_table, source_docs

TOKENIZER = "nielsr/lilt-xlm-roberta-base"
INPUT_FORMAT = 1


def add_parsers(sub, sources: list[str]) -> None:
    s = sub.add_parser("split", help="assign the documents of a new export to train / val / test")
    s.add_argument("--source", choices=sources, required=True)
    s.add_argument("--name", required=True)
    s.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    s.add_argument("--strategy", choices=("group", "random"), default="group")
    s.add_argument("--ratios", type=split.Ratios.parse, default=split.Ratios())
    s.add_argument("--test-cap", type=float, default=0.05, help="largest group share of the test set")
    s.add_argument("--min-cluster-size", type=int, default=10)
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--limit", type=int, help="seeded random sample of this many documents (smoke test)")
    s.add_argument("--jobs", type=int, default=4)
    s.add_argument("--tokenizer", default=TOKENIZER)
    s.add_argument("--max-length", type=int, default=512)
    s.add_argument("--stride", type=int, default=128)
    p = sub.add_parser("pin", help="force documents into the test split of future exports")
    p.add_argument("--source", choices=sources, required=True)
    p.add_argument("ids", nargs="*")
    p.add_argument("--file", type=Path, help="one id per line")
    p.add_argument("--note")
    p.add_argument("--remove", action="store_true")


@dataclass(frozen=True)
class InspectTask:
    id: str
    pdf: Path
    raw: Path


@dataclass(frozen=True)
class Inspection:
    fingerprint: list[float] | None
    producer: str | None
    error: str | None = None


def inspect(task: InspectTask) -> Inspection:
    import pymupdf
    from ifage_common.pages import extract

    try:
        page = next(extract(task.pdf, [1]), None)
        fp = split.fingerprint(page.boxes, page.width, page.height).tolist() if page else None
        producer = None
        if task.raw.exists():
            with pymupdf.open(task.raw) as doc:
                meta = doc.metadata or {}
            producer = split.producer_family(meta.get("creator"), meta.get("producer"))
        return Inspection(fp, producer)
    except Exception as exc:
        return Inspection(None, None, f"{type(exc).__name__}: {exc}"[:300])


def input_version(page_window: window.PageWindow, tokenizer: str, max_length: int, stride: int,
                  tagging: str = TAGGING) -> str:
    spec = json.dumps({"window": asdict(page_window), "tokenizer": tokenizer, "max_length": max_length,
                       "stride": stride, "format": INPUT_FORMAT, "tagging": tagging}, sort_keys=True)
    digest = hashlib.sha256(spec.encode()).hexdigest()[:6]
    return f"p{page_window.first}-{page_window.last}-t{max_length}-s{stride}-{digest}"


def split_metadata(conn, source: Source) -> dict[str, dict]:
    if not has_table(conn, "split_metadata"):
        return {}
    return {str(r["id"]): dict(r) for r in conn.execute("SELECT * FROM split_metadata")}


def inspect_all(docs: list[Doc], source: Source, data_dir: Path, jobs: int, console: Console) -> dict[str, Inspection]:
    tasks = [InspectTask(d.id, d.pdf, data_dir / source.raw_dir / f"{d.id}.pdf") for d in docs]
    found: dict[str, Inspection] = {}
    columns = (TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), TimeElapsedColumn(),
               TimeRemainingColumn())
    with Progress(*columns, console=console) as progress:
        bar = progress.add_task("first pages", total=len(tasks))

        def done(task: InspectTask, result: Inspection) -> None:
            found[task.id] = result
            progress.advance(bar)

        run_tolerant(inspect, tasks, key=lambda t: t.id, workers=jobs, on_result=done,
                     on_crash=lambda t, e: done(t, Inspection(None, None, str(e))))
    return found


def group_documents(docs: list[Doc], meta: dict[str, dict], found: dict[str, Inspection],
                    min_cluster_size: int) -> tuple[dict[str, str], dict[str, int | None]]:
    with_fp = [d.id for d in docs if found[d.id].fingerprint]
    labels = split.cluster_layouts(np.array([found[i].fingerprint for i in with_fp]), min_cluster_size) if with_fp else []
    clusters = dict.fromkeys((d.id for d in docs), None) | dict(zip(with_fp, labels, strict=True))
    infos = [split.DocInfo(d.id, d.labels.title, d.labels.authors[0] if d.labels.authors else None,
                           meta.get(d.id, {}).get("institution"), meta.get(d.id, {}).get("series"),
                           found[d.id].producer, d.labels.year, clusters[d.id], meta.get(d.id, {}).get("sha256"))
             for d in docs]
    return split.group_ids(infos), clusters


def report(console: Console, assignments: list[store.Assignment], docs: dict[str, Doc]) -> None:
    table = Table("split", "documents", "groups", "pinned", "largest group", "no year", title="Split")
    total = Counter(a.split for a in assignments)
    for name in split.SPLITS:
        rows = [a for a in assignments if a.split == name]
        sizes = Counter(a.group_id for a in rows)
        table.add_row(name, str(total[name]), str(len(sizes)), str(sum(a.pinned for a in rows)),
                      str(max(sizes.values(), default=0)), str(sum(docs[a.id].labels.year is None for a in rows)))
    console.print(table)
    clusters = {a.cluster for a in assignments if a.cluster is not None}
    console.print(f"{len(clusters)} layout clusters, {sum(a.cluster is None for a in assignments)} documents in none")


def cmd_split(args, sources: dict[str, Source], console: Console) -> int:
    try:
        data_dir = datadir.resolve(args.data_dir)
        page_window = window.from_env()
    except (datadir.DataDirError, ValueError) as error:
        console.print(f"[red]{error}")
        return 2
    source = sources[args.source]
    conn = store.connect(str(source.db))
    if store.get_export(conn, source.name, args.name):
        console.print(f"[red]export {args.name} already exists for {source.name}")
        return 2
    chosen, skipped = best_layers(source_docs(conn, source, data_dir))
    if args.limit:
        chosen = random.Random(args.seed).sample(chosen, min(args.limit, len(chosen)))
    docs = {d.id: d for d in sorted(chosen, key=lambda d: split.sort_key(d.id))}
    pinned = store.pinned_ids(conn, source.name)
    missing = pinned - docs.keys()
    if missing and not args.limit:
        console.print(f"[yellow]{len(missing)} pinned documents have no usable PDF and are left out")
    if args.strategy == "group":
        found = inspect_all(list(docs.values()), source, data_dir, args.jobs, console)
        failed = sum(1 for r in found.values() if r.error)
        if failed:
            console.print(f"[yellow]{failed} first pages could not be read; they keep metadata groups only")
        groups, clusters = group_documents(list(docs.values()), split_metadata(conn, source), found,
                                           args.min_cluster_size)
    else:
        groups, clusters = {i: f"g{i}" for i in docs}, dict.fromkeys(docs)
    strata = {i: split.decade(d.labels.year) for i, d in docs.items()}
    splits = split.assign(groups, strata, pinned & docs.keys(), args.ratios, args.seed, args.test_cap)
    assignments = [store.Assignment(i, splits[i], groups[i], d.layer, clusters[i], i in pinned)
                   for i, d in docs.items()]
    version = input_version(page_window, args.tokenizer, args.max_length, args.stride)
    params = {"window": asdict(page_window), "tokenizer": args.tokenizer, "max_length": args.max_length,
              "stride": args.stride, "format": INPUT_FORMAT, "tagging": TAGGING, "ratios": asdict(args.ratios),
              "test_cap": args.test_cap, "min_cluster_size": args.min_cluster_size, "limit": args.limit,
              "skipped": len(skipped), "layers": "enriched if OCR done, else raw",
              "git_commit": git_commit()}
    store.create_export(conn, source.name, args.name, input_version=version, strategy=args.strategy, params=params,
                        seed=args.seed, assignments=assignments)
    conn.commit()
    report(console, assignments, docs)
    console.print(f"export {args.name}: {len(assignments)} documents, {len(skipped)} without a usable PDF, "
                  f"input version {version}")
    return 0


def cmd_pin(args, sources: dict[str, Source], console: Console) -> int:
    ids = list(args.ids)
    if args.file:
        ids += [line.strip() for line in args.file.read_text().splitlines() if line.strip()]
    source = sources[args.source]
    conn = store.connect(str(source.db))
    if args.remove:
        store.remove_pins(conn, source.name, ids)
    else:
        store.add_pins(conn, source.name, ids, args.note)
    conn.commit()
    console.print(f"{len(store.pinned_ids(conn, source.name))} documents pinned to test for {source.name}")
    return 0
