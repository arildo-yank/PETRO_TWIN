"""
Episode trainer — loads the operational episodic memory and learns from it.

This is the "load data & train our ML" step: it turns the accumulated Episodes
(the JSONL written by episode_memory) into a training set and fits a small
success-probability model, so the twin's advice improves as real operational
history accumulates.

Honest scope:
  * With enough episodes it fits a NumPy logistic-regression on the domain
    features (differential, envelope utilisation, axial load, temperature) →
    P(SUCCESS). Real gradient descent, standardised features.
  * With too few labelled episodes it degrades to a per-(type,spec) success-rate
    table (the success_patterns) — never fabricates a model it can't support.

Usage:
    python -m app.ml.episode_trainer train            # train from live memory
    python -m app.ml.episode_trainer import <file>    # bulk-load episodes to seed
    python -m app.ml.episode_trainer stats
"""
from __future__ import annotations

import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

from ..agent.episode_memory import Episode, EpisodeMemory

logger = logging.getLogger(__name__)

FEATURES = ("differential_psi", "util_pct", "axial_lbf", "temp_f")
MIN_SAMPLES = 8            # below this we don't pretend to have a model
MODEL_FILE = "data/episodes/success_model.json"
# bundled seed corpus — used for TRAINING only (never injected into live memory),
# so the model is useful out-of-the-box while the operational log stays clean.
DEFAULT_SEED = str(Path(__file__).parent / "episode_seed.jsonl")


def _load_file(path: str) -> list[Episode]:
    """Read episodes from a JSON list or JSONL file (read-only, for training)."""
    p = Path(path)
    if not p.exists():
        return []
    text = p.read_text().strip()
    recs = json.loads(text) if text.startswith("[") else [json.loads(l) for l in text.splitlines() if l.strip()]
    out = []
    for r in recs:
        r = {k: v for k, v in r.items() if k in Episode.__dataclass_fields__}
        r.setdefault("id", "seed"); r.setdefault("t", 0.0); r.setdefault("wall", 0.0)
        r.setdefault("type", "UNKNOWN")
        try:
            out.append(Episode(**r))
        except Exception:
            continue
    return out


def _labelled(eps: list[Episode]) -> tuple[np.ndarray, np.ndarray]:
    """Feature matrix X and binary label y (SUCCESS=1) over resolved episodes."""
    rows, ys = [], []
    for e in eps:
        if e.outcome in ("SUCCESS", "FAILURE"):
            rows.append([e.differential_psi, e.util_pct, e.axial_lbf, e.temp_f])
            ys.append(1.0 if e.outcome == "SUCCESS" else 0.0)
    if not rows:
        return np.empty((0, len(FEATURES))), np.empty((0,))
    return np.array(rows, dtype=float), np.array(ys, dtype=float)


class SuccessModel:
    """Logistic-regression P(SUCCESS | state), with standardisation, or a
    statistics fallback when there isn't enough labelled history."""

    def __init__(self, w=None, b=0.0, mu=None, sd=None, backend="untrained", meta=None):
        self.w = np.array(w) if w is not None else None
        self.b = float(b)
        self.mu = np.array(mu) if mu is not None else None
        self.sd = np.array(sd) if sd is not None else None
        self.backend = backend
        self.meta = meta or {}

    def predict(self, state: dict) -> float | None:
        if self.backend != "logistic" or self.w is None:
            return None
        x = np.array([[state.get(f, 0.0) for f in FEATURES]], dtype=float)
        z = (x - self.mu) / self.sd
        return float(1 / (1 + np.exp(-(z @ self.w + self.b)))[0])

    def to_dict(self) -> dict:
        return {"backend": self.backend, "meta": self.meta,
                "w": None if self.w is None else self.w.tolist(), "b": self.b,
                "mu": None if self.mu is None else self.mu.tolist(),
                "sd": None if self.sd is None else self.sd.tolist()}

    @classmethod
    def load(cls, path: str = MODEL_FILE) -> "SuccessModel":
        p = Path(path)
        if not p.exists():
            return cls()
        try:
            d = json.loads(p.read_text())
            return cls(w=d.get("w"), b=d.get("b", 0.0), mu=d.get("mu"), sd=d.get("sd"),
                       backend=d.get("backend", "untrained"), meta=d.get("meta", {}))
        except Exception:
            return cls()


def train_from_memory(memory: EpisodeMemory | None = None, epochs: int = 400,
                      lr: float = 0.3, l2: float = 1e-3,
                      seed_path: str | None = DEFAULT_SEED) -> dict:
    """Fit the success model from the live episodic memory PLUS the bundled seed
    corpus (read-only). The live memory grows the model over time; the seed makes
    it useful from the first deploy. Returns metrics."""
    memory = memory or EpisodeMemory()
    eps = memory.all()
    n_live = len(eps)
    seed = _load_file(seed_path) if seed_path else []
    eps = eps + seed
    X, y = _labelled(eps)
    n = len(y)

    if n < MIN_SAMPLES or len(set(y.tolist())) < 2:
        # not enough labelled/varied data — fall back to success statistics
        patterns = memory.success_patterns()
        model = SuccessModel(backend="statistics",
                             meta={"n_labelled": int(n), "patterns": patterns["patterns"][:8]})
        _save(model)
        return {"backend": "statistics", "n_labelled": int(n),
                "n_live": n_live, "n_seed": len(seed),
                "reason": f"need >= {MIN_SAMPLES} resolved episodes with both outcomes",
                "patterns": patterns}

    # standardise
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd
    w = np.zeros(Z.shape[1])
    b = 0.0
    for _ in range(epochs):
        p = 1 / (1 + np.exp(-(Z @ w + b)))
        g = p - y
        w -= lr * (Z.T @ g / n + l2 * w)
        b -= lr * g.mean()
    p = 1 / (1 + np.exp(-(Z @ w + b)))
    acc = float(((p >= 0.5) == (y >= 0.5)).mean())
    ll = float(-(y * np.log(p + 1e-9) + (1 - y) * np.log(1 - p + 1e-9)).mean())
    model = SuccessModel(w=w, b=b, mu=mu, sd=sd, backend="logistic",
                         meta={"n_labelled": int(n), "train_accuracy": round(acc, 3),
                               "features": list(FEATURES)})
    _save(model)
    return {"backend": "logistic", "n_labelled": int(n),
            "n_live": n_live, "n_seed": len(seed),
            "train_accuracy": round(acc, 3), "log_loss": round(ll, 4),
            "weights": dict(zip(FEATURES, [round(float(x), 4) for x in w]))}


def _save(model: SuccessModel, path: str = MODEL_FILE) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(model.to_dict(), indent=2))


def import_episodes(source: str, memory: EpisodeMemory | None = None) -> dict:
    """Bulk-load episodes from an external JSON list or JSONL file to seed
    training data (e.g. exported drills, synthetic scenarios)."""
    memory = memory or EpisodeMemory()
    text = Path(source).read_text().strip()
    records = []
    if text.startswith("["):
        records = json.loads(text)
    else:
        records = [json.loads(l) for l in text.splitlines() if l.strip()]
    for r in records:
        r.pop("id", None); r.pop("wall", None)  # let the store assign fresh ids
        memory.record(r)
    return {"imported": len(records), "total": len(memory.all())}


if __name__ == "__main__":  # pragma: no cover - CLI
    logging.basicConfig(level=logging.INFO)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "train"
    if cmd == "train":
        print(json.dumps(train_from_memory(), indent=2))
    elif cmd == "import" and len(sys.argv) > 2:
        print(json.dumps(import_episodes(sys.argv[2]), indent=2))
    elif cmd == "stats":
        print(json.dumps(EpisodeMemory().statistics(), indent=2))
    else:
        print("usage: python -m app.ml.episode_trainer [train|import <file>|stats]")
