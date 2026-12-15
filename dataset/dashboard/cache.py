import argparse
import sqlite3

from ifage_common.progress import NullProgress, make_progress

import labelcache
import queries
from app import source_label_parts
from sources import Source, load_sources


def fill(source: Source, progress=NullProgress()) -> int:
    conn = sqlite3.connect(source.db, timeout=30)
    try:
        if not queries.has_label_views(conn):
            return 0
        stamp = queries.label_stamp(conn, source.name)
        task = progress.add_task(source.name, total=len(queries.VIEWS))
        for view in queries.VIEWS:
            labelcache.store(conn, source.name, view, stamp, source_label_parts(conn, source.name, view))
            conn.commit()
            progress.advance(task)
        return len(queries.VIEWS)
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    sources = load_sources()
    p = argparse.ArgumentParser(description="Store the label stats of every view in the source DB")
    p.add_argument("source", nargs="?", choices=sources)
    args = p.parse_args(argv)
    chosen = [sources[args.source]] if args.source else list(sources.values())
    with make_progress() as progress:
        for source in chosen:
            if not source.db.exists():
                print(f"{source.name}: no DB, run `just db-pull {source.name}`")
            elif not fill(source, progress):
                print(f"{source.name}: no label views, run `just export stats {source.name}` first")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
