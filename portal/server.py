"""One server: dataset dashboard at /data, slides, training results and the model test page at /model."""
import argparse
import os
import sys
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from ifage_common import ui

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "dataset" / "dashboard"
SLIDES = ROOT / "slides"
TEMPLATES = Jinja2Templates(Path(__file__).resolve().parent / "templates")
STATIC = Path(__file__).resolve().parent / "static"
SNAPSHOT = ROOT / "training" / "results"


def add_paths() -> None:
    for path in (ROOT / "inference", DASHBOARD):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


class FreshFiles(StaticFiles):
    """Static files the browser revalidates on every load, so an edited deck shows on refresh."""

    def file_response(self, *args, **kwargs) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(dashboard, model_app, slides_dir: Path, results: Callable[[], dict], status: Callable[[], dict],
               curves: Callable[[str], Path | None] = lambda run: None) -> FastAPI:
    from a2wsgi import WSGIMiddleware

    app = FastAPI(title="IFAGE metadata extraction", docs_url=None, redoc_url=None, openapi_url=None)
    css = ui.theme_css()

    def page(request: Request, name: str, active: str | None, **context) -> HTMLResponse:
        header = ui.header(ui.portal_links(), active, "/")
        return TEMPLATES.TemplateResponse(request, name, {"header": header, **context})

    @app.get("/theme.css")
    def theme() -> Response:
        return Response(css, media_type="text/css")

    @app.get("/favicon.svg")
    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(slides_dir / "assets" / "favicon.svg", media_type="image/svg+xml")

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        return page(request, "home.html", None, status=status())

    @app.get("/slides", response_class=HTMLResponse)
    def slides(request: Request):
        deck = slides_dir / "index.html"
        return page(request, "slides.html", "slides", version=deck.stat().st_mtime_ns if deck.exists() else 0)

    @app.get("/results", response_class=HTMLResponse)
    def results_page(request: Request):
        return page(request, "results.html", "results", **results())

    @app.get("/results/{run}/curves.png")
    def curves_png(run: str) -> FileResponse:
        path = curves(run)
        if path is None:
            raise HTTPException(404)
        return FileResponse(path, media_type="image/png")

    app.mount("/static", FreshFiles(directory=STATIC), name="static")
    app.mount("/slides/deck", FreshFiles(directory=slides_dir, html=True), name="deck")
    app.mount("/data", WSGIMiddleware(dashboard), name="data")
    app.mount("/model", model_app, name="model")
    return app


def unavailable(value: str | None) -> str:
    if not value:
        return "$IFAGE_DATA_DIR is not set"
    return f"$IFAGE_DATA_DIR is not set or {value} is not accessible"


def data_dir(value: str | None) -> tuple[Path | None, str | None]:
    from ifage_common import datadir

    try:
        return datadir.resolve(value), None
    except datadir.DataDirError:
        return None, unavailable(value)


def results_root(root: Path | None, problem: str | None, snapshot: Path) -> tuple[Path | None, str | None]:
    """The data drive, else the committed snapshot of the score files (`just training results-snapshot`)."""
    if root is not None:
        return root, None
    if (snapshot / "weights").is_dir():
        return snapshot, f"{problem or unavailable(None)}: showing the snapshot committed in training/results"
    return None, None


def results_provider(root: Path | None, problem: str | None = None,
                     snapshot: Path = SNAPSHOT) -> tuple[Callable[[], dict], Callable[[str], Path | None]]:
    from predict import core
    import comparison
    import tools

    def history(run: Path) -> list[dict]:
        try:
            return tools.log_history(run)
        except FileNotFoundError:
            return []

    root, notice = results_root(root, problem, snapshot)

    def results() -> dict:
        if root is None:
            return {"records": [], "baselines": [], "error": problem or unavailable(None)}
        reference = core.load_config("baseline")
        found = tools.runs(root)
        records = [tools.experiment_record(run, reference) for run in found]
        chart = comparison.chart_data([comparison.series(r, history(run), tools.field_scores)
                                       for r, run in zip(records, found)])
        return {"records": records, "baselines": tools.baseline_records(root), "error": None, "chart": chart, "notice": notice,
                "field_scores": tools.field_scores, "duration": tools.duration}

    def curves(run: str) -> Path | None:
        if root is None:
            return None
        found = {p.name: p for p in tools.runs(root)}
        path = found[run] / "curves.png" if run in found else None
        return path if path is not None and path.exists() else None

    return results, curves


def run_cards_provider(root: Path | None) -> Callable[[str], dict | None]:
    import json

    from predict import core
    import runcards
    import tools

    def info(run: str) -> dict | None:
        folder = None if root is None else root / "weights" / run
        if folder is None or not (folder / "run.json").exists():
            return None
        state = folder / "trainer_state.json"
        history = json.loads(state.read_text()).get("log_history", []) if state.exists() else []
        record = tools.experiment_record(folder, core.load_config("baseline"))
        return runcards.card(record, core.read_run(folder), history)

    return info


def samples_provider(sources: dict, root: Path | None):
    from samples import SampleSource, SplitSamples

    return SplitSamples({name: SampleSource(name, s.db, s.raw_dir, s.enriched_dir, s.labels_table)
                         for name, s in sources.items()}, root)


def main(argv: list[str] | None = None) -> int:
    add_paths()
    import app as dashboard_app
    from ifage_common import window
    from sources import load_sources

    import predict
    import service
    import uvicorn

    p = argparse.ArgumentParser(description="One server for the dataset, slides, results and the model test page")
    predict.add_model_options(p)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args(argv)

    root, problem = data_dir(os.environ.get("IFAGE_DATA_DIR"))
    sources = load_sources()
    models = service.make_models(args.run, args.tokenizer, args.device, args.threads)
    dashboard = dashboard_app.create_app(sources, root, window.from_env(), nav=ui.portal_links(), home="/")
    model_app = service.create_app(models, nav=ui.portal_links(), home="/", samples=samples_provider(sources, root),
                                   run_info=run_cards_provider(root), data_problem=problem)
    results, curves = results_provider(root, problem)

    def status() -> dict:
        rows = dashboard_app.pipeline_data(list(sources.values()))["rows"]
        return {"sources": [(r["source"], None if r["missing"] else r["documents"]) for r in rows],
                "runs": models.available(), "default_run": models.default, "data_dir": root is not None,
                "data_dir_problem": problem}

    app = create_app(dashboard, model_app, SLIDES, results, status, curves)
    print(f"http://{args.host}:{args.port}/")
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
