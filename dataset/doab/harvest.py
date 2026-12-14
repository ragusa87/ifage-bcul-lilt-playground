from collections.abc import Callable

import records
import store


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
    on_shard=None,
) -> dict[str, int]:
    done = set() if refresh else store.finished_shards(conn)
    todo = [p for p in paths if p not in done][:limit]
    summary = {}
    for shard in todo:
        rows = read(shard)
        summary[shard] = ingest_shard(conn, shard, rows, store.now())
        if on_shard:
            on_shard(shard, len(rows), summary[shard])
    return summary
