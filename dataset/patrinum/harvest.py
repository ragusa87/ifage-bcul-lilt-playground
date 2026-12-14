from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from ifage_common import sourcedb

import marc
import store
import tind

DEFAULT_COLLECTION = "DNLBooks"


@dataclass
class HarvestConfig:
    collection: str = DEFAULT_COLLECTION
    max_pages: int | None = None


def classify(conn, recid: str, record, when: str) -> str:
    reason = marc.reject_reason(record)
    if reason:
        store.reject(conn, recid, reason, marc.control(record, "005"), when)
        return reason
    store.upsert_document(conn, marc.parse(record), when)
    return "kept"


def ingest(conn, records, when: str) -> tuple[Counter, set[str]]:
    outcome, seen = Counter(), set()
    for element in records:
        record = marc.strip_staff(element)
        recid = marc.control(record, "001")
        if not recid:
            outcome["no_recid"] += 1
            continue
        seen.add(recid)
        sourcedb.upsert_raw(conn, recid, "marcxml", marc.to_xml(record), when, datestamp=marc.control(record, "005"))
        outcome[classify(conn, recid, record, when)] += 1
    return outcome, seen


def run(conn, get_bytes: Callable[[str], bytes], config: HarvestConfig, on_page=None) -> Counter:
    sourcedb.start_batch(conn, config.collection, f"c={config.collection}")
    total, seen = Counter(), set()
    search_id, pages, complete = None, 0, False
    while config.max_pages is None or pages < config.max_pages:
        page = tind.parse_page(get_bytes(tind.search_url(config.collection, search_id)))
        outcome, ids = ingest(conn, page.records, store.now())
        total += outcome
        seen |= ids
        pages += 1
        complete = not page.records or not page.search_id or (page.total is not None and len(seen) >= page.total)
        store.save_progress(conn, config.collection, page.total, complete)
        conn.commit()
        if on_page:
            on_page(pages, page.total, total)
        if complete:
            break
        search_id = page.search_id
    if complete:
        total["pruned"] = store.prune(conn, seen)
        conn.commit()
    return total


def reparse(conn) -> Counter:
    when = store.now()
    outcome = Counter()
    for row in sourcedb.raw_records(conn, "marcxml").fetchall():
        outcome[classify(conn, row["id"], marc.from_xml(row["payload"]), when)] += 1
    conn.commit()
    return outcome
