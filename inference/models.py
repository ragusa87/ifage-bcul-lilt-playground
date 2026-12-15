"""Runs found under $IFAGE_DATA_DIR/weights, loaded on first use, only the last one kept in memory."""
from collections.abc import Callable
from pathlib import Path

Predictor = Callable[[Path], dict]


class MissingWeights(LookupError):
    pass


class Models:
    def __init__(self, weights: Path | None, default: str, loader: Callable[[str], Predictor]):
        self.weights = weights
        self.default = default
        self.loader = loader
        self.loaded: str | None = None
        self._predictor: Predictor | None = None

    def available(self) -> list[str]:
        if self.weights is None or not self.weights.is_dir():
            return []
        return sorted(p.name for p in self.weights.iterdir() if (p / "model").is_dir())

    def get(self, run: str | None = None) -> Predictor:
        run = run or self.default
        if run != self.loaded:
            if run not in self.available():
                raise MissingWeights(f"no weights for {run}; run `just training weights-pull {run}`")
            self._predictor, self.loaded = None, None
            self._predictor, self.loaded = self.loader(run), run
        return self._predictor
