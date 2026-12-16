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
from recase import restore_case
from windows import load_tokenizer, windows

DEFAULT_RUN = "stage1-e1"
DEFAULT_THREADS = 4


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
    p.add_argument("--run", default=DEFAULT_RUN, help="run name under $IFAGE_DATA_DIR/weights")
    p.add_argument("--tokenizer", default=core.BASE_MODEL)
    p.add_argument("--device", choices=("cpu", "cuda"))
    p.add_argument("--threads", type=int, default=DEFAULT_THREADS, help="CPU threads (4: fastest on the laptop)")


def load(run: str, tokenizer: str = core.BASE_MODEL, device: str | None = None,
         threads: int = DEFAULT_THREADS) -> Loaded:
    import torch

    try:
        weights = core.run_dir(core.data_dir(), run)
    except core.ConfigError as error:
        raise SetupError(f"{error}; start it with `just predict` or `just serve`, which load .env") from error
    if not (weights / "model").is_dir():
        raise SetupError(f"no weights for {run} in {weights}; run `just training weights-pull {run}`")
    torch.set_num_threads(threads)
    target = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    start = time.perf_counter()
    model = core.load_model(weights).to(target).eval()
    return Loaded(model, load_tokenizer(tokenizer), run, round(time.perf_counter() - start, 3))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Extract title, authors and date from one PDF as JSON")
    p.add_argument("pdf", type=Path)
    add_model_options(p)
    args = p.parse_args(argv)
    try:
        loaded = load(args.run, args.tokenizer, args.device, args.threads)
    except SetupError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps({**loaded(args.pdf), "load_seconds": loaded.load_seconds}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
