"""Runs found under the weight roots ($IFAGE_DATA_DIR/weights, then the local copy), loaded on first use, only the last one kept in memory."""
from collections.abc import Callable, Sequence
from pathlib import Path

Predictor = Callable[[Path], dict]


class MissingWeights(LookupError):
    pass


class Models:
    def __init__(self, weights: Sequence[Path], default: str, loader: Callable[[str], Predictor]):
        self.weights = list(weights)
        self.default = default
        self.loader = loader
        self.loaded: str | None = None
        self._predictor: Predictor | None = None

    def available(self) -> list[str]:
        return runs(self.weights)

    def get(self, run: str | None = None) -> Predictor:
        run = run or self.default
        if run != self.loaded:
            if run not in self.available():
                raise MissingWeights(f"no weights for {run}; run `just training weights-pull {run}`")
            self._predictor, self.loaded = None, None
            self._predictor, self.loaded = self.loader(run), run
        return self._predictor


def runs(roots: Sequence[Path]) -> list[str]:
    return sorted({p.name for root in roots if root.is_dir() for p in root.iterdir() if (p / "model").is_dir()})


def run_path(roots: Sequence[Path], run: str) -> Path | None:
    if not run or "/" in run or run.startswith("."):
        return None
    return next((root / run for root in roots if (root / run / "model").is_dir()), None)


def pick_default(requested: str, available: Sequence[str]) -> str:
    return requested if requested in available or not available else available[0]
