from collections.abc import Callable

import records
import store


class NullProgress:
    def add_task(self, *args, **kwargs):
        return 0

    def update(self, *args, **kwargs):
        pass

    def advance(self, *args, **kwargs):
        pass


def ingest_shard(conn, shard: str, rows: list[dict], fetched_at: str) -> int:
    kept = 0
    for row in rows:
        doc = records.parse_record(row)
        record_id = str(row.get("record_id") or "")
        if doc is None:
            if record_id:
                store.reject(conn, record_id, "missing_title_or_pdf")
            continue
        store.upsert_document(conn, doc, fetched_at)
        if row.get("raw_marc"):
            store.upsert_raw(conn, doc["record_id"], row["raw_marc"], shard, fetched_at)
        kept += 1
    store.log_shard(conn, shard, len(rows), kept)
    conn.commit()
    return kept


def run(
    conn,
    paths: list[str],
    read: Callable[[str], list[dict]],
    refresh: bool = False,
    limit: int | None = None,
    progress=None,
) -> dict[str, int]:
    progress = progress or NullProgress()
    done = set() if refresh else store.finished_shards(conn)
    todo = [p for p in paths if p not in done][:limit]
    task = progress.add_task("shards", total=len(todo))
    summary = {}
    for shard in todo:
        progress.update(task, description=f"shard {shard.rsplit('/', 1)[-1]}")
        summary[shard] = ingest_shard(conn, shard, read(shard), store.now())
        progress.advance(task)
    progress.update(task, description="shards")
    return summary
