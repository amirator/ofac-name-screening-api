"""Three-way decision from the best match score."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_THRESHOLDS = Path(__file__).resolve().parents[2] / "reports" / "thresholds.json"


@dataclass(frozen=True)
class Thresholds:
    review: float
    block: float
    source: str = "default"

    def decide(self, score: float) -> str:
        if score >= self.block:
            return "block"
        if score >= self.review:
            return "review"
        return "clear"

    def as_dict(self) -> dict:
        return asdict(self)


def load_thresholds(path: str | Path | None = None) -> Thresholds:
    p = Path(path) if path else DEFAULT_THRESHOLDS
    if p.exists():
        d = json.loads(p.read_text())
        return Thresholds(float(d["review"]), float(d["block"]), source=str(p.name))
    # Fallback before the evaluation has been run; the evaluation overwrites thresholds.json.
    return Thresholds(85.0, 97.0, source="fallback-unevaluated")
