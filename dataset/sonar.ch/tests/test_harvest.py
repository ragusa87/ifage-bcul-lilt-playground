import json
from urllib.parse import parse_qs, urlparse

import harvest
import sonar_api
import store
from ifage_common import browse, sourcedb
from ifage_common.browse import Filters
from tests.fixtures import SRU_RESPONSE, hit, pdf_file


class FakeApi:
    def __init__(self, kinds: dict[str, list[dict]], articles: dict[str, list[dict]]):
        self.kinds = kinds
        self.articles = articles
        self.urls = []

    def get_json(self, url: str) -> dict:
        self.urls.append(url)
        params = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        size, page = int(params["size"]), int(params["page"])
        if "q" in params:
            buckets = [{"key": k, "doc_count": len(v)} for k, v in self.kinds.items()]
            return {"hits": {"total": {"value": 0}, "hits": []}, "aggregations": {"document_type": {"buckets": buckets}}}
        if params["document_type"] == sonar_api.ARTICLE:
            hits = self.articles.get(params["language"], [])
        else:
            hits = self.kinds[params["document_type"]]
        return {"hits": {"total": {"value": len(hits)}, "hits": hits[(page - 1) * size : page * size]}}

    def get_bytes(self, url: str) -> bytes:
        return SRU_RESPONSE


def make_api():
    theses = [hit(pid=str(i)) for i in range(1, 151)]
    theses[0] = hit(pid="1", _files=[pdf_file(restriction={"restricted": True})])
    theses[1] = hit(pid="2", _files=[])
    books = [hit(pid=str(1000 + i), documentType="coar:c_2f33", identifiedBy=[]) for i in range(5)]
    articles = [hit(pid=str(5000 + i), documentType="coar:c_6501", identifiedBy=[]) for i in range(250)]
    return FakeApi({"coar:c_db06": theses, "coar:c_2f33": books}, {"fre": articles})


def test_full_run_is_idempotent():
    conn = store.connect(":memory:")
    api = make_api()
    config = harvest.HarvestConfig(workers=2, article_quotas={"fre": 120, "ger": 10})
    summary = harvest.run(conn, api.get_json, api.get_bytes, config)
    assert summary["kind=coar:c_db06"] == {"total": 150, "kept": 148, "skipped": {"restricted": 1, "no_file": 1}}
    assert summary["kind=coar:c_2f33"]["kept"] == 5
    assert summary["article lang=fre"]["kept"] == 120
    assert "article lang=ger" not in summary
    assert summary["swisscovery"] == {"total": 148, "stored": 148}
    assert browse.count(conn, Filters()) == 273
    assert browse.count(conn, Filters(article=True)) == 120
    assert browse.count(conn, Filters(has_marc=True)) == 148

    calls = len(api.urls)
    again = harvest.run(conn, api.get_json, api.get_bytes, config)
    assert set(again) == {"swisscovery"}
    assert again["swisscovery"] == {"total": 0}
    assert len(api.urls) - calls == 3
    assert browse.count(conn, Filters()) == 273


def test_article_sample_is_reproducible():
    picks = []
    for _ in range(2):
        conn = store.connect(":memory:")
        harvest.run(conn, make_api().get_json, lambda url: b"<x/>", harvest.HarvestConfig(article_quotas={"fre": 120}))
        picks.append({r[0] for r in conn.execute("SELECT pid FROM documents WHERE is_article = 1")})
    assert picks[0] == picks[1] and len(picks[0]) == 120


def test_limit_spreads_over_slices_and_does_not_finish():
    conn = store.connect(":memory:")
    api = make_api()
    summary = harvest.run(conn, api.get_json, api.get_bytes, harvest.HarvestConfig(limit=6, article_quotas={"fre": 100}))
    assert [summary[k]["kept"] for k in ("kind=coar:c_db06", "kind=coar:c_2f33", "article lang=fre")] == [2, 2, 2]
    assert all(row["finished_at"] is None for row in sourcedb.harvest_log(conn) if row["batch"] != "swisscovery")


def test_page_errors_are_counted():
    api = make_api()

    def flaky(url):
        if "page=2" in url and "c_db06" in url:
            raise TimeoutError
        return api.get_json(url)

    conn = store.connect(":memory:")
    summary = harvest.run(conn, flaky, api.get_bytes, harvest.HarvestConfig(article_quotas={}))
    assert summary["kind=coar:c_db06"]["skipped"]["page_error"] == 1
    assert not sourcedb.finished_batch(conn, "kind=coar:c_db06", 150)


def test_marc_not_found_and_errors():
    api = make_api()
    conn = store.connect(":memory:")

    def sru(url):
        if url.endswith("0"):
            raise TimeoutError
        return b'<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"><records/></searchRetrieveResponse>'

    summary = harvest.run(conn, api.get_json, sru, harvest.HarvestConfig(article_quotas={}))
    assert summary["swisscovery"]["total"] == 148
    assert summary["swisscovery"]["not_found"] + summary["swisscovery"].get("error", 0) == 148


def test_reparse_rebuilds_documents():
    conn = store.connect(":memory:")
    api = make_api()
    harvest.run(conn, api.get_json, api.get_bytes, harvest.HarvestConfig(article_quotas={}))
    conn.execute("UPDATE documents SET title = 'broken', pages = NULL")
    assert harvest.reparse(conn) == 153
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE title = 'broken'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE pages IS NULL").fetchone()[0] == 0
    payload = conn.execute("SELECT payload FROM raw_records WHERE id = '3' AND source = 'sonar_json'").fetchone()[0]
    assert json.loads(payload)["pid"] == "3"


def test_reparse_keeps_pdf_page_counts():
    from tests.test_store import add

    conn = store.connect(":memory:")
    add(conn, pid="1", extent=None)
    sourcedb.upsert_pdf_file(conn, "1", "1", "now", size=10, sha256="a", pages=9)
    harvest.reparse(conn)
    assert store.get_document(conn, "1")["pages"] == 9
