"""One PDF to title, authors and date as JSON, with the windowing of dataset/export and the prediction of training."""
import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[1:1] = [str(ROOT / "training"), str(ROOT / "dataset" / "export")]

from ifage_common.pages import extract, page_count
from ifage_common.window import PageWindow

import build
import core
from models import pick_default, run_path, runs
from recase import restore_case
from windows import load_tokenizer, windows

DEFAULT_RUN = "stage1-e1"
DEFAULT_THREADS = 4
LOCAL_WEIGHTS = Path(__file__).resolve().parent / "weights"


class SetupError(RuntimeError):
    pass


def document_windows(pdf: Path, tokenizer, settings: build.Settings) -> tuple[list[dict], dict[int, list[str]], int]:
    count = page_count(pdf)
    items, words_by_page = [], {}
    for page in extract(pdf, settings.window.pages(count)):
        words = list(page.words)
        words_by_page[page.number] = words
        page_windows = windows(tokenizer, words, list(page.boxes), ["O"] * len(words), settings.max_length,
                               settings.stride)
        items += [{"page": page.number, **w} for w in page_windows]
    return items, words_by_page, count


def span_json(span: core.Span | None, words_by_page: dict[int, list[str]]) -> dict | None:
    if span is None:
        return None
    return {"text": span.text, "display": restore_case(span.text, words_by_page),
            "confidence": round(span.confidence, 4), "page": span.page}


def fields_json(fields: dict, words_by_page: dict[int, list[str]]) -> dict:
    return {"title": span_json(fields["title"], words_by_page),
            "authors": [span_json(a, words_by_page) for a in fields["authors"]],
            "date": span_json(fields["date"], words_by_page), "year": fields["year"]}


def predict(pdf: Path, model, tokenizer, settings: build.Settings | None = None) -> dict:
    settings = settings or build.Settings(PageWindow(), "")
    start = time.perf_counter()
    items, words_by_page, count = document_windows(pdf, tokenizer, settings)
    fields = core.predict_pages(model, items, words_by_page)
    return {**fields_json(fields, words_by_page), "pages": count, "pages_read": sorted(words_by_page), "windows": len(items),
            "seconds": round(time.perf_counter() - start, 3)}


@dataclass(frozen=True)
class Loaded:
    model: object
    tokenizer: object
    run: str
    load_seconds: float

    def __call__(self, pdf: Path) -> dict:
        return {**predict(pdf, self.model, self.tokenizer), "run": self.run,
                "device": str(core.model_device(self.model))}


def add_model_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--run", default=DEFAULT_RUN, help="run name under $IFAGE_DATA_DIR/weights or inference/weights")
    p.add_argument("--tokenizer", default=core.BASE_MODEL)
    p.add_argument("--device", choices=("cpu", "cuda"))
    p.add_argument("--threads", type=int, default=DEFAULT_THREADS, help="CPU threads (4: fastest on the laptop)")


def weight_roots(local: Path = LOCAL_WEIGHTS) -> list[Path]:
    try:
        return [core.data_dir() / "weights", local]
    except core.ConfigError:
        return [local]


def bundled_tokenizer(weights: Path, tokenizer: str) -> str:
    bundled = weights / "model" / "tokenizer.json"
    return str(bundled.parent) if tokenizer == core.BASE_MODEL and bundled.exists() else tokenizer


def load(run: str, tokenizer: str = core.BASE_MODEL, device: str | None = None,
         threads: int = DEFAULT_THREADS, local: Path = LOCAL_WEIGHTS) -> Loaded:
    import torch

    roots = weight_roots(local)
    weights = run_path(roots, run)
    if weights is None:
        hint = "" if len(roots) > 1 else "; $IFAGE_DATA_DIR is not set or not accessible, start it with `just predict` or `just serve`, which load .env"
        raise SetupError(f"no weights for {run} in {', '.join(map(str, roots))}; run `just training weights-pull {run}`{hint}")
    torch.set_num_threads(threads)
    target = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    start = time.perf_counter()
    model = core.load_model(weights).to(target).eval()
    return Loaded(model, load_tokenizer(bundled_tokenizer(weights, tokenizer)), run, round(time.perf_counter() - start, 3))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Extract title, authors and date from one PDF as JSON")
    p.add_argument("pdf", type=Path)
    add_model_options(p)
    args = p.parse_args(argv)
    try:
        loaded = load(pick_default(args.run, runs(weight_roots())), args.tokenizer, args.device, args.threads)
    except SetupError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps({**loaded(args.pdf), "load_seconds": loaded.load_seconds}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
