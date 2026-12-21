import json
import os
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient
from flask import Flask, url_for

import server

STATUS = {"sources": [("sonar", 14483), ("doab", None)], "runs": ["stage1-e1"], "default_run": "stage1-e1",
          "data_dir": True}


def flask_app():
    app = Flask(__name__)

    @app.route("/")
    def pipeline():
        return f'<a href="{url_for("labels")}">labels</a>'

    @app.route("/labels")
    def labels():
        return "labels"

    return app


def model_app():
    app = FastAPI()

    @app.get("/runs")
    def runs():
        return {"runs": ["stage1-e1"]}

    return app


def client(tmp_path, results=None, curves=lambda run: None, status=STATUS):
    slides = tmp_path / "slides"
    slides.mkdir()
    (slides / "index.html").write_text("<html>deck</html>")
    (slides / "assets").mkdir()
    (slides / "assets" / "favicon.svg").write_text("<svg/>")
    results = results or (lambda: {"records": [], "baselines": [], "error": None})
    app = server.create_app(flask_app(), model_app(), slides, results, lambda: status, curves)
    return TestClient(app)


def test_home_links_every_section_with_status(tmp_path):
    html = client(tmp_path).get("/").text
    for href in ('href="/data/"', 'href="/slides"', 'href="/results"', 'href="/model/"'):
        assert href in html
    assert "sonar 14,483" in html and "doab no DB" in html and "default stage1-e1" in html


def test_dashboard_is_mounted_with_its_prefix(tmp_path):
    c = client(tmp_path)
    assert c.get("/data/").text == '<a href="/data/labels">labels</a>'
    assert c.get("/data/labels").text == "labels"
    assert c.get("/data", follow_redirects=False).status_code in (301, 307, 308)


def test_model_app_is_mounted(tmp_path):
    assert client(tmp_path).get("/model/runs").json() == {"runs": ["stage1-e1"]}


def test_slides_shell_and_deck(tmp_path):
    c = client(tmp_path)
    shell = c.get("/slides").text
    version = (tmp_path / "slides" / "index.html").stat().st_mtime_ns
    assert f'src="/slides/deck/?v={version}"' in shell and 'href="/slides" class="active"' in shell
    assert 'id="fullscreen"' in shell and "history.replaceState" in shell
    assert c.get("/slides/deck/").text == "<html>deck</html>"


def test_results_page(tmp_path):
    record = {"run": "baseline", "config": "baseline", "source": "sonar", "export": "s3", "changes": {"epochs": 1},
              "own": {"val": {"all": {"title": {"accuracy": 0.9}}}}, "train_seconds": 6120, "curves": True,
              "outside": [{"source": "doab", "export": "d2", "split": "test", "all": {"year": {"accuracy": 0.5}}}]}
    results = {"records": [record], "baselines": [{"source": "sonar", "export": "s3", "split": "test",
                                                   "all": {"year": {"accuracy": 0.42}}}], "error": None,
               "field_scores": lambda m: {f: m["all"].get(f, {}).get("accuracy") for f in ("title", "author", "year")},
               "duration": lambda s: f"{s} s"}
    png = tmp_path / "curves.png"
    png.write_bytes(b"\x89PNG")
    c = client(tmp_path, lambda: results, lambda run: png if run == "baseline" else None)
    html = c.get("/results").text
    assert "0.900" in html and "doab/d2" in html and "0.420" in html and "epochs=1" in html and "6120 s" in html
    assert c.get("/results/baseline/curves.png").status_code == 200
    assert c.get("/results/other/curves.png").status_code == 404
    assert 'id="compare"' not in html


def test_results_compare_charts(tmp_path):
    chart = [{"run": "fast", "f1": {"all": [[1.0, 0.7]]}, "scores": {"val": {"title": 0.9}}, "checked": True}]
    results = {"records": [], "baselines": [], "error": None, "chart": chart}
    c = client(tmp_path, lambda: {**results, "records": [{"run": "fast", "own": {}, "outside": [], "changes": None}],
                                  "field_scores": lambda m: {}, "duration": lambda s: ""})
    html = c.get("/results").text
    assert 'id="compare"' in html and '"run": "fast"' in html and 'src="/static/compare.js"' in html
    assert c.get("/static/compare.js").status_code == 200 and c.get("/static/compare.css").status_code == 200


def test_results_without_data_dir(tmp_path):
    c = client(tmp_path, lambda: {"records": [], "baselines": [], "error": "$IFAGE_DATA_DIR is not set"})
    assert "IFAGE_DATA_DIR is not set" in c.get("/results").text


def test_results_root_falls_back_to_the_snapshot(tmp_path):
    drive, snapshot = tmp_path / "drive", tmp_path / "results"
    assert server.results_root(drive, None, snapshot) == (drive, None)
    assert server.results_root(None, "gone", snapshot) == (None, None)
    (snapshot / "weights").mkdir(parents=True)
    root, notice = server.results_root(None, "gone", snapshot)
    assert root == snapshot and notice.startswith("gone: showing the snapshot")


def test_unavailable_names_the_path_when_set():
    assert server.unavailable(None) == "$IFAGE_DATA_DIR is not set"
    assert server.unavailable("") == "$IFAGE_DATA_DIR is not set"
    assert server.unavailable("/mnt/drive") == "$IFAGE_DATA_DIR is not set or /mnt/drive is not accessible"


def test_data_dir_reports_a_missing_path(tmp_path):
    missing = tmp_path / "unplugged"
    assert server.data_dir(str(missing)) == (None, f"$IFAGE_DATA_DIR is not set or {missing} is not accessible")
    assert server.data_dir(str(tmp_path)) == (tmp_path, None)


def test_results_error_carries_the_problem():
    server.add_paths()
    results, _ = server.results_provider(None, "$IFAGE_DATA_DIR is not set or /mnt/drive is not accessible")
    assert results()["error"] == "$IFAGE_DATA_DIR is not set or /mnt/drive is not accessible"


def test_home_notice_names_the_inaccessible_path(tmp_path):
    status = {**STATUS, "data_dir": False, "runs": [],
              "data_dir_problem": "$IFAGE_DATA_DIR is not set or /mnt/drive is not accessible"}
    html = client(tmp_path, status=status).get("/").text
    assert "/mnt/drive is not accessible: PDF links, results and the model are unavailable." in html


def test_home_notice_names_the_local_model_without_the_drive(tmp_path):
    html = client(tmp_path, status={**STATUS, "data_dir": False, "runs": ["baseline"]}).get("/").text
    assert "the drive models are unavailable; the local copy of baseline still runs." in html


def test_theme_is_served(tmp_path):
    assert client(tmp_path).get("/theme.css").headers["content-type"].startswith("text/css")


def test_favicon_is_served_and_linked(tmp_path):
    app = client(tmp_path)
    for path in ("/favicon.svg", "/favicon.ico"):
        assert app.get(path).headers["content-type"] == "image/svg+xml"
    assert '<link rel="icon" type="image/svg+xml" href="/favicon.svg"' in app.get("/").text


def test_dashboard_sources_module_wins_over_export(tmp_path):
    server.add_paths()
    import app as dashboard_app
    import predict

    assert dashboard_app.load_sources.__module__ == "sources"
    assert sys.modules["sources"].__file__.endswith("dataset/dashboard/sources.py") and predict.build


def test_results_provider_reads_runs(tmp_path, monkeypatch):
    server.add_paths()
    run = tmp_path / "weights" / "r"
    run.mkdir(parents=True)
    (run / "run.json").write_text(json.dumps({"source": "sonar", "export": "s3", "config": {"config": "fast"}}))
    (run / "curves.png").write_bytes(b"png")
    results, curves = server.results_provider(tmp_path)
    assert [r["run"] for r in results()["records"]] == ["r"] and curves("r") == run / "curves.png"
    assert curves("missing") is None and server.results_provider(None)[0]()["error"]


def test_samples_provider_maps_the_dashboard_sources(tmp_path):
    server.add_paths()
    from sources import Source

    source = Source("s", tmp_path / "s.db", "ocr_documents", "raw", "enriched", labels_table="labels")
    provider = server.samples_provider({"s": source}, tmp_path)
    assert provider.sources["s"].labels_table == "labels" and provider.data_dir == tmp_path
    assert provider.options() == {"sources": {}, "splits": ["val", "test", "train"]}


def test_run_cards_provider_reads_a_run_folder(tmp_path):
    server.add_paths()
    run = tmp_path / "weights" / "r"
    run.mkdir(parents=True)
    (run / "run.json").write_text(json.dumps({"source": "sonar", "export": "s3", "config": {"config": "fast", "epochs": 1},
                                              "train": {"documents": 5}}))
    (run / "trainer_state.json").write_text(json.dumps({"log_history": [{"epoch": 1.0, "loss": 0.2}]}))
    info = server.run_cards_provider(tmp_path)
    card = info("r")
    assert card["documents"] == 5 and card["changes"]["epochs"] == 1 and card["loss"]["train"] == [[1.0, 0.2]]
    assert info("missing") is None and server.run_cards_provider(None)("r") is None


def test_deck_is_revalidated_and_serves_edits(tmp_path):
    c, slides = client(tmp_path), tmp_path / "slides"
    first = c.get("/slides/deck/")
    assert first.headers["cache-control"] == "no-cache"
    assert c.get("/slides/deck/", headers={"if-none-match": first.headers["etag"]}).status_code == 304
    (slides / "index.html").write_text("<html>edited deck</html>")
    later = (slides / "index.html").stat().st_mtime + 5
    os.utime(slides / "index.html", (later, later))
    again = c.get("/slides/deck/", headers={"if-none-match": first.headers["etag"]})
    assert again.status_code == 200 and again.text == "<html>edited deck</html>"


def test_slides_shell_points_to_a_new_deck_url_after_an_edit(tmp_path):
    c, deck = client(tmp_path), tmp_path / "slides" / "index.html"
    before = c.get("/slides").text
    later = deck.stat().st_mtime + 5
    os.utime(deck, (later, later))
    after = c.get("/slides").text
    assert before != after and f"?v={deck.stat().st_mtime_ns}" in after
