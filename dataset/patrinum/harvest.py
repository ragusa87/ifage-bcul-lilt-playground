from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

import marc
import oai
import store

DEFAULT_SET = "Notices_bibliographiques"


@dataclass
class HarvestConfig:
    set_spec: str = DEFAULT_SET
    max_pages: int | None = None
    restart: bool = False


def classify(conn, recid: str, record, datestamp: str | None, when: str) -> str:
    reason = marc.reject_reason(record)
    if reason:
        store.reject(conn, recid, reason, datestamp, when)
        return reason
    store.upsert_document(conn, marc.parse(record), when)
    return "kept"


def ingest(conn, page: oai.OaiPage, when: str) -> Counter:
    outcome = Counter()
    for rec in page.records:
        if rec.deleted:
            store.delete_raw(conn, rec.recid)
            store.reject(conn, rec.recid, "deleted", rec.datestamp, when)
            outcome["deleted"] += 1
            continue
        record = marc.strip_staff(rec.marc)
        store.upsert_raw(conn, rec.recid, "oai_marcxml", marc.to_xml(record), rec.datestamp, when)
        outcome[classify(conn, rec.recid, record, rec.datestamp, when)] += 1
    return outcome


def resume_token(conn, config: HarvestConfig) -> str | None:
    state = store.harvest_state(conn, config.set_spec)
    if config.restart or not state or state["finished_at"] or not state["token"]:
        store.start_harvest(conn, config.set_spec)
        return None
    return state["token"]


def run(conn, get_bytes: Callable[[str], bytes], config: HarvestConfig, on_page=None) -> Counter:
    token = resume_token(conn, config)
    total = Counter()
    pages = 0
    while config.max_pages is None or pages < config.max_pages:
        try:
            page = oai.parse_page(get_bytes(oai.list_records_url(config.set_spec, token)))
        except oai.OaiError as error:
            if error.code != "badResumptionToken" or token is None:
                raise
            store.start_harvest(conn, config.set_spec)
            token = None
            continue
        total += ingest(conn, page, store.now())
        store.save_progress(conn, config.set_spec, page.token, page.complete_size)
        conn.commit()
        pages += 1
        if on_page:
            on_page(pages, page.complete_size, total)
        token = page.token
        if not token:
            break
    return total


def reparse(conn) -> Counter:
    when = store.now()
    outcome = Counter()
    for row in store.raw_records(conn).fetchall():
        outcome[classify(conn, row["recid"], marc.from_xml(row["payload"]), row["datestamp"], when)] += 1
    conn.commit()
    return outcome
