import argparse
import json
import time
from pathlib import Path

import predict
import config
from privacy import read_private, require_swiss
from windows import load_tokenizer


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Extract title, authors and date from one PDF as JSON")
    p.add_argument("pdf", type=Path)
    p.add_argument("--run", default="stage1-e1", help="run name under $IFAGE_DATA_DIR/weights")
    p.add_argument("--tokenizer", default=config.BASE_MODEL)
    p.add_argument("--device", choices=("cpu", "cuda"))
    p.add_argument("--threads", type=int)
    return p


def main(argv: list[str] | None = None) -> int:
    import torch
    from transformers import LiltForTokenClassification

    args = parser().parse_args(argv)
    weights = config.run_dir(config.data_dir(), args.run)
    require_swiss(read_private(weights), f"running private weights {args.run}")
    if args.threads:
        torch.set_num_threads(args.threads)
    device = torch.device(args.device or ("cuda" if torch.cuda.is_available() else "cpu"))
    start = time.perf_counter()
    model = LiltForTokenClassification.from_pretrained(weights / "model").to(device).eval()
    tokenizer = load_tokenizer(args.tokenizer)
    load = round(time.perf_counter() - start, 3)
    result = predict.predict(args.pdf, model, tokenizer, device)
    print(json.dumps({**result, "run": args.run, "device": str(device), "load_seconds": load}, ensure_ascii=False,
                     indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
