import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[1:1] = [str(ROOT / "training"), str(ROOT / "dataset" / "export")]

from ifage_common.pages import extract, page_count
from ifage_common.window import PageWindow

import build
import evaluate
from assemble import Span
from windows import windows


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


def span_json(span: Span | None) -> dict | None:
    return None if span is None else {"text": span.text, "confidence": round(span.confidence, 4), "page": span.page}


def fields_json(fields: dict) -> dict:
    return {"title": span_json(fields["title"]), "authors": [span_json(a) for a in fields["authors"]],
            "date": span_json(fields["date"]), "year": fields["year"]}


def predict(pdf: Path, model, tokenizer, device, settings: build.Settings | None = None) -> dict:
    settings = settings or build.Settings(PageWindow(), "")
    start = time.perf_counter()
    items, words_by_page, count = document_windows(pdf, tokenizer, settings)
    fields = evaluate.predict_pages(model, items, words_by_page, device, model.config.pad_token_id)
    return {**fields_json(fields), "pages": count, "pages_read": sorted(words_by_page), "windows": len(items),
            "seconds": round(time.perf_counter() - start, 3)}
