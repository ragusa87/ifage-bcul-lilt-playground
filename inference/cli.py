import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import predict
import config
from privacy import read_private, require_swiss
from windows import load_tokenizer


class SetupError(RuntimeError):
    pass


@dataclass(frozen=True)
class Loaded:
    model: object
    tokenizer: object
    device: object
    run: str
    load_seconds: float

    def __call__(self, pdf: Path) -> dict:
        result = predict.predict(pdf, self.model, self.tokenizer, self.device)
        return {**result, "run": self.run, "device": str(self.device)}


def add_model_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--run", default="stage1-e1", help="run name under $IFAGE_DATA_DIR/weights")
    p.add_argument("--tokenizer", default=config.BASE_MODEL)
    p.add_argument("--device", choices=("cpu", "cuda"))
    p.add_argument("--threads", type=int)


def load(run: str, tokenizer: str = config.BASE_MODEL, device: str | None = None, threads: int | None = None) -> Loaded:
    import torch
    from transformers import LiltForTokenClassification

    try:
        weights = config.run_dir(config.data_dir(), run)
    except config.ConfigError as error:
        raise SetupError(f"{error}; start it with `just predict` or `just serve`, which load .env") from error
    if not (weights / "model").is_dir():
        raise SetupError(f"no weights for {run} in {weights}; run `just training weights-pull {run}`")
    require_swiss(read_private(weights), f"running private weights {run}")
    if threads:
        torch.set_num_threads(threads)
    target = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    start = time.perf_counter()
    model = LiltForTokenClassification.from_pretrained(weights / "model").to(target).eval()
    return Loaded(model, load_tokenizer(tokenizer), target, run, round(time.perf_counter() - start, 3))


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
