"""
PyTorch success-model trainer + exploration diagnostics.

This is the "we actually use PyTorch" path for the operational memory model.
It fits the SAME P(SUCCESS | state) target as the NumPy trainer, but with a real
torch.nn logistic model trained by autograd + Adam, and it returns a rich
diagnostics payload (training curve, feature importance, ROC, confusion matrix,
per-feature distributions, cross-plot points) that drives the AI Memory
data-exploration panel.

Honest scope:
  * If PyTorch is installed and there is enough labelled/varied history, it trains
    a torch nn.Linear logistic model (autograd, Adam, BCE loss) and reports
    backend="pytorch" with the real torch version.
  * If PyTorch is NOT installed, it transparently falls back to the NumPy
    gradient-descent trainer (backend="numpy") — the diagnostics still render,
    only the badge changes. We never claim torch when torch did not run.
  * If there aren't enough resolved episodes, it degrades to the statistics
    fallback and returns no charts — never a fabricated model.

Because the fitted model is a standardised linear logistic, its weights map
exactly onto the existing success_model.json format, so the live P(success)
prediction path (episode_trainer.SuccessModel) keeps working unchanged — it just
gets weights that PyTorch learned.
"""
from __future__ import annotations

import logging

import numpy as np

from ..agent.episode_memory import EpisodeMemory
from .episode_trainer import (
    DEFAULT_SEED,
    FEATURES,
    MIN_SAMPLES,
    SuccessModel,
    _labelled,
    _load_file,
    _save,
)

logger = logging.getLogger(__name__)


def torch_available() -> tuple[bool, str | None]:
    try:
        import torch  # noqa: F401
        return True, torch.__version__
    except Exception:
        return False, None


# ---------------------------------------------------------------------------
# metric helpers (NumPy, no sklearn) — kept dependency-light and inspectable
# ---------------------------------------------------------------------------
def _roc(y: np.ndarray, p: np.ndarray) -> dict:
    """ROC curve + AUC by sweeping every unique score as a threshold."""
    order = np.argsort(-p)
    ys = y[order]
    P = float(ys.sum())
    N = float(len(ys) - P)
    if P == 0 or N == 0:
        return {"fpr": [0.0, 1.0], "tpr": [0.0, 1.0], "auc": 0.5}
    tp = np.cumsum(ys)
    fp = np.cumsum(1 - ys)
    tpr = np.concatenate([[0.0], tp / P])
    fpr = np.concatenate([[0.0], fp / N])
    # trapezoidal AUC (np.trapz was removed in NumPy 2.x)
    auc = float(np.sum((fpr[1:] - fpr[:-1]) * (tpr[1:] + tpr[:-1]) / 2.0))
    return {"fpr": [round(float(x), 4) for x in fpr],
            "tpr": [round(float(x), 4) for x in tpr],
            "auc": round(auc, 4)}


def _confusion(y: np.ndarray, p: np.ndarray, thr: float = 0.5) -> dict:
    pred = (p >= thr).astype(float)
    tp = int(((pred == 1) & (y == 1)).sum())
    fp = int(((pred == 1) & (y == 0)).sum())
    tn = int(((pred == 0) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum())
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn}


def _permutation_importance(predict_prob, X: np.ndarray, y: np.ndarray,
                            base_ll: float, rng: np.random.Generator, reps: int = 8) -> dict:
    """Model-agnostic feature importance: mean rise in log-loss when a feature's
    column is shuffled. Higher = the model relies on that feature more."""
    out = {}
    for j, f in enumerate(FEATURES):
        rises = []
        for _ in range(reps):
            Xp = X.copy()
            Xp[:, j] = rng.permutation(Xp[:, j])
            p = np.clip(predict_prob(Xp), 1e-9, 1 - 1e-9)
            ll = float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())
            rises.append(ll - base_ll)
        out[f] = round(float(np.mean(rises)), 4)
    return out


def _distributions(X: np.ndarray, y: np.ndarray) -> dict:
    """Raw feature values split by outcome, for success-vs-failure histograms."""
    out = {}
    for j, f in enumerate(FEATURES):
        out[f] = {
            "success": [round(float(v), 2) for v in X[y == 1, j]],
            "failure": [round(float(v), 2) for v in X[y == 0, j]],
        }
    return out


def _scatter(X: np.ndarray, y: np.ndarray, p: np.ndarray) -> list[dict]:
    """One point per labelled episode for the interactive cross-plot."""
    pts = []
    for i in range(len(y)):
        row = {f: round(float(X[i, j]), 2) for j, f in enumerate(FEATURES)}
        row["outcome"] = "SUCCESS" if y[i] == 1 else "FAILURE"
        row["p_success"] = round(float(p[i]), 3)
        pts.append(row)
    return pts


# ---------------------------------------------------------------------------
# core training
# ---------------------------------------------------------------------------
def _fit_torch(Z: np.ndarray, y: np.ndarray, epochs: int, lr: float, l2: float):
    """Real PyTorch logistic regression. Returns (w, b, history, final_probs)."""
    import torch
    import torch.nn as nn

    torch.manual_seed(7)
    Zt = torch.tensor(Z, dtype=torch.float32)
    yt = torch.tensor(y, dtype=torch.float32).unsqueeze(1)
    model = nn.Linear(Z.shape[1], 1)
    opt = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=l2)
    loss_fn = nn.BCEWithLogitsLoss()

    history = []
    for ep in range(epochs):
        opt.zero_grad()
        logits = model(Zt)
        loss = loss_fn(logits, yt)
        loss.backward()
        opt.step()
        if ep % max(1, epochs // 120) == 0 or ep == epochs - 1:
            with torch.no_grad():
                p = torch.sigmoid(logits)
                acc = float(((p >= 0.5).float() == yt).float().mean())
            history.append({"epoch": ep, "loss": round(float(loss.item()), 4),
                            "acc": round(acc, 4)})
    with torch.no_grad():
        w = model.weight.detach().numpy().reshape(-1).astype(float)
        b = float(model.bias.detach().numpy().reshape(-1)[0])
        p = torch.sigmoid(model(Zt)).detach().numpy().reshape(-1)
    return w, b, history, p


def _fit_numpy(Z: np.ndarray, y: np.ndarray, epochs: int, lr: float, l2: float):
    """NumPy gradient-descent fallback with the same interface as _fit_torch."""
    n = len(y)
    w = np.zeros(Z.shape[1])
    b = 0.0
    history = []
    for ep in range(epochs):
        p = 1 / (1 + np.exp(-(Z @ w + b)))
        g = p - y
        w -= lr * (Z.T @ g / n + l2 * w)
        b -= lr * g.mean()
        if ep % max(1, epochs // 120) == 0 or ep == epochs - 1:
            acc = float(((p >= 0.5) == (y >= 0.5)).mean())
            ll = float(-(y * np.log(p + 1e-9) + (1 - y) * np.log(1 - p + 1e-9)).mean())
            history.append({"epoch": ep, "loss": round(ll, 4), "acc": round(acc, 4)})
    p = 1 / (1 + np.exp(-(Z @ w + b)))
    return w, b, history, p


def train_with_diagnostics(memory: EpisodeMemory | None = None, epochs: int = 300,
                           lr: float = 0.05, l2: float = 1e-3,
                           seed_path: str | None = DEFAULT_SEED) -> dict:
    """Fit the success model (PyTorch if available, else NumPy) and return a rich
    diagnostics payload for the AI Memory exploration panel."""
    memory = memory or EpisodeMemory()
    live = memory.all()
    n_live = len(live)
    seed = _load_file(seed_path) if seed_path else []
    X, y = _labelled(live + seed)
    n = len(y)

    has_torch, torch_ver = torch_available()

    if n < MIN_SAMPLES or len(set(y.tolist())) < 2:
        patterns = memory.success_patterns()
        model = SuccessModel(backend="statistics",
                             meta={"n_labelled": int(n), "patterns": patterns["patterns"][:8]})
        _save(model)
        return {"backend": "statistics", "torch_version": torch_ver,
                "torch_available": has_torch, "n_labelled": int(n),
                "n_live": n_live, "n_seed": len(seed), "charts": None,
                "reason": f"need >= {MIN_SAMPLES} resolved episodes with both outcomes"}

    # standardise features (shared with SuccessModel.predict)
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd

    if has_torch:
        w, b, history, p = _fit_torch(Z, y, epochs, lr, l2)
        backend = "pytorch"
    else:
        w, b, history, p = _fit_numpy(Z, y, epochs, lr, l2)
        backend = "numpy"

    # persist in the existing SuccessModel format → live predict path uses these weights
    model = SuccessModel(w=w, b=b, mu=mu, sd=sd, backend=backend,
                         meta={"n_labelled": int(n), "features": list(FEATURES)})
    _save(model)

    p = np.clip(p, 1e-9, 1 - 1e-9)
    acc = float(((p >= 0.5) == (y >= 0.5)).mean())
    ll = float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())

    def predict_prob(Xraw: np.ndarray) -> np.ndarray:
        z = (Xraw - mu) / sd
        return 1 / (1 + np.exp(-(z @ w + b)))

    rng = np.random.default_rng(7)
    charts = {
        "history": history,
        "importance": _permutation_importance(predict_prob, X, y, ll, rng),
        "weights": {f: round(float(w[j]), 4) for j, f in enumerate(FEATURES)},
        "roc": _roc(y, p),
        "confusion": _confusion(y, p),
        "distributions": _distributions(X, y),
        "scatter": _scatter(X, y, p),
        "features": list(FEATURES),
    }

    return {"backend": backend, "torch_version": torch_ver, "torch_available": has_torch,
            "n_labelled": int(n), "n_live": n_live, "n_seed": len(seed),
            "train_accuracy": round(acc, 3), "log_loss": round(ll, 4),
            "auc": charts["roc"]["auc"], "epochs": epochs, "charts": charts}
