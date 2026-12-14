import json
import math
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from ifage_common import sourcedb
from ifage_common.progress import NullProgress

import sonar_api
import store
import swisscovery


@dataclass
class HarvestConfig:
    workers: int = 4
    article_quotas: dict = field(default_factory=lambda: {"fre": 1000, "ger": 300, "ita": 200})
    seed: int = 42
    limit: int | None = None
    refresh: bool = False


@dataclass
class SliceResult:
    kept: int = 0
    skipped: Counter = field(default_factory=Counter)


def discover_slices(get_json: Callable[[str], dict], config: HarvestConfig) -> list[sonar_api.Slice]:
    overview = get_json(sonar_api.list_url(1, size=1, q=sonar_api.NON_ARTICLE_QUERY))
    slices = sonar_api.build_kind_slices(overview["aggregations"]["document_type"]["buckets"])
    totals = {}
    for language in config.article_quotas:
        response = get_json(sonar_api.list_url(1, size=1, document_type=sonar_api.ARTICLE, language=language))
        totals[language] = response["hits"]["total"]["value"]
    slices += sonar_api.build_article_slices(totals, config.article_quotas, config.seed)
    if config.limit:
        per_slice = max(1, math.ceil(config.limit / len(slices)))
        for s in slices:
            s.quota = min(s.quota or per_slice, per_slice)
    return slices


def process_hits(conn, hits: Iterable[dict], result: SliceResult, quota: int | None, fetched_at: str) -> bool:
    for hit in hits:
        if quota is not None and result.kept >= quota:
            return True
        metadata = hit["metadata"]
        doc, reason = sonar_api.parse_document(metadata)
        if reason:
            result.skipped[reason] += 1
            if metadata.get("pid"):
                sourcedb.reject(conn, str(metadata["pid"]), reason, rejected_at=fetched_at)
            continue
        store.upsert_document(conn, doc, fetched_at)
        sourcedb.upsert_raw(conn, doc["pid"], "sonar_json", json.dumps(metadata, ensure_ascii=False), fetched_at)
        result.kept += 1
    return quota is not None and result.kept >= quota


def safe(fn: Callable, arg):
    try:
        return fn(arg), None
    except Exception as error:
        return None, error


def harvest_slice(conn, pool, get_json, s: sonar_api.Slice, batch_size: int, progress, task, overall) -> SliceResult:
    result = SliceResult()
    pages = list(s.pages)
    done = False
    while pages and not done:
        size = batch_size if s.quota is None else min(batch_size, math.ceil((s.quota - result.kept) / sonar_api.PAGE_SIZE))
        batch, pages = pages[:size], pages[size:]
        urls = [sonar_api.list_url(page, **s.params) for page in batch]
        for response, error in pool.map(lambda url: safe(get_json, url), urls):
            if error:
                result.skipped["page_error"] += 1
                progress.update(task, errors=result.skipped["page_error"])
            elif not done:
                done = process_hits(conn, response["hits"]["hits"], result, s.quota, store.now())
            progress.advance(task)
            progress.advance(overall)
        conn.commit()
    if done:
        skipped_pages = len(pages)
        progress.update(task, completed=len(s.pages))
        progress.advance(overall, skipped_pages)
    return result


def harvest_marc(conn, pool, get_bytes: Callable[[str], bytes], progress) -> dict:
    todo = store.missing_marc(conn)
    task = progress.add_task("swisscovery MARC", total=len(todo), errors=0)
    stats = Counter(total=len(todo))
    for (pid, _), (record, error) in zip(todo, pool.map(lambda item: safe(fetch_marc(get_bytes), item[1]), todo)):
        if error:
            stats["error"] += 1
            progress.update(task, errors=stats["error"])
        elif record is None:
            stats["not_found"] += 1
        else:
            sourcedb.upsert_raw(conn, pid, "swisscovery_marcxml", record, store.now())
            store.set_pages_if_missing(conn, pid, swisscovery.marc_pages(record))
            stats["stored"] += 1
        progress.advance(task)
        if stats["stored"] and stats["stored"] % 50 == 0:
            conn.commit()
    conn.commit()
    return dict(stats)


def fetch_marc(get_bytes: Callable[[str], bytes]) -> Callable[[str], str | None]:
    return lambda mms_id: swisscovery.extract_marc_record(get_bytes(swisscovery.sru_url(mms_id)))


def run(conn, get_json, get_bytes, config: HarvestConfig, progress=None) -> dict:
    progress = progress or NullProgress()
    slices = discover_slices(get_json, config)
    todo = [s for s in slices if config.refresh or config.limit or not sourcedb.finished_batch(conn, s.name, s.total)]
    overall = progress.add_task("overall", total=sum(len(s.pages) for s in todo), errors=0)
    tasks = {s.name: progress.add_task(s.name, total=len(s.pages), errors=0) for s in todo}
    summary = {}
    with ThreadPoolExecutor(max_workers=config.workers) as pool:
        for s in todo:
            result = harvest_slice(conn, pool, get_json, s, config.workers * 2, progress, tasks[s.name], overall)
            finished = not config.limit and not result.skipped.get("page_error")
            sourcedb.log_batch(conn, s.name, query=s.query, total=s.total, kept=result.kept,
                               skipped=dict(result.skipped), finished=finished)
            conn.commit()
            summary[s.name] = {"total": s.total, "kept": result.kept, "skipped": dict(result.skipped)}
        marc = harvest_marc(conn, pool, get_bytes, progress)
    sourcedb.log_batch(
        conn, "swisscovery", query="alma.mms_id", total=marc.get("total", 0), kept=marc.get("stored", 0),
        skipped={k: marc.get(k, 0) for k in ("not_found", "error")},
    )
    conn.commit()
    summary["swisscovery"] = marc
    return summary


def reparse(conn) -> int:
    count = 0
    for row in sourcedb.raw_records(conn, "sonar_json").fetchall():
        doc, reason = sonar_api.parse_document(json.loads(row["payload"]))
        if doc:
            store.upsert_document(conn, doc, row["fetched_at"])
            count += 1
    for row in sourcedb.raw_records(conn, "swisscovery_marcxml").fetchall():
        store.set_pages_if_missing(conn, row["id"], swisscovery.marc_pages(row["payload"]))
    store.fill_pages_from_pdfs(conn)
    conn.commit()
    return count
