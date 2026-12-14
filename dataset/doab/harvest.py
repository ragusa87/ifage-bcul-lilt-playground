from collections.abc import Callable

from ifage_common import sourcedb
from ifage_common.progress import NullProgress

import records
import store


def ingest_shard(conn, shard: str, rows: list[dict], fetched_at: str) -> int:
    kept = 0
    for row in rows:
        doc = records.parse_record(row)
        record_id = str(row.get("record_id") or "")
        if doc is None:
            if record_id:
                sourcedb.reject(conn, record_id, "missing_title_or_pdf")
            continue
        store.upsert_document(conn, doc, fetched_at)
        if row.get("raw_marc"):
            sourcedb.upsert_raw(conn, doc["record_id"], "marc_json", row["raw_marc"], fetched_at, batch=shard)
        kept += 1
    sourcedb.log_batch(conn, shard, total=len(rows), kept=kept)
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
    done = set() if refresh else sourcedb.finished_batches(conn)
    todo = [p for p in paths if p not in done][:limit]
    task = progress.add_task("shards", total=len(todo))
    summary = {}
    for shard in todo:
        progress.update(task, description=f"shard {shard.rsplit('/', 1)[-1]}")
        summary[shard] = ingest_shard(conn, shard, read(shard), store.now())
        progress.advance(task)
    progress.update(task, description="shards")
    return summary


def reparse(conn) -> int:
    rows = conn.execute("SELECT d.record_id, d.language, r.payload FROM documents d "
                        "JOIN raw_records r ON r.id = d.record_id AND r.source = 'marc_json'").fetchall()
    changed = [(lang, rid) for rid, old, payload in rows if (lang := records.marc_language(payload)) and lang != old]
    conn.executemany("UPDATE documents SET language = ? WHERE record_id = ?", changed)
    conn.commit()
    return len(changed)
