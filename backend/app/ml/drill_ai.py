"""
AI Drilling Advisor — predictive ML for autonomous steering.

Two engines power the YANKCO drilling demo:

1. DrillRiskCNN — a 1D convolutional network that looks at a rolling window of
   downhole telemetry (8 channels) and forecasts the probability of three failure
   modes *ahead of the bit*: stuck pipe, lost circulation, washout. Runs on a real
   **PyTorch** Conv1d net trained at startup on simulated failure signatures when
   torch is available; otherwise a dependency-free **NumPy** matched-filter CNN
   (physics-informed kernels) serves the same interface. Mirrors the repo's
   torch-optional Phoenix pattern.

2. whatif_optimize — a **NumPy** Monte-Carlo trajectory optimizer: samples
   thousands of candidate steering plans and picks the one that minimizes a cost
   of plan-deviation + dogleg + offset-well collision risk while protecting ROP.

Every prediction ships an XAI natural-language explanation (idea 8: explainable AI).
"""
from __future__ import annotations

import os
import numpy as np

# telemetry channels the models reason over
FEATURES = [
    "rop_m_hr", "wob_klbf", "torque_kftlbf", "standpipe_psi",
    "flowout_deficit_pct", "dls_deg30m", "inc_error_deg", "vibration_g",
]
N_CH = len(FEATURES)
T = 64  # window length (samples ahead-of-bit horizon)

# per-channel baseline + scale for standardization (physical units → z-ish)
_BASE = np.array([24.0, 25.0, 12.0, 2600.0, 2.0, 1.5, 0.0, 0.4])
_SCALE = np.array([8.0, 8.0, 5.0, 500.0, 6.0, 1.2, 1.5, 0.5])

RISKS = ["stuck_pipe", "lost_circulation", "washout"]


# --------------------------------------------------------------------------- #
# synthetic failure-signature generator (shared by training + the demo API)
# --------------------------------------------------------------------------- #
def make_window(scenario: str = "normal", intensity: float = 1.0, rng=None) -> np.ndarray:
    """Return a physical-units (T, N_CH) telemetry window for a scenario.
    intensity in [0,1] ramps the failure signature so risk grows over time."""
    rng = rng or np.random.default_rng()
    t = np.linspace(0.0, 1.0, T)
    w = _BASE + _SCALE * 0.05 * rng.standard_normal((T, N_CH))  # noisy baseline
    k = float(np.clip(intensity, 0.0, 1.0))

    if scenario == "stuck_pipe":
        w[:, 2] += _SCALE[2] * 2.6 * k * t            # torque ramps up
        w[:, 0] -= _SCALE[0] * 2.2 * k * t            # ROP falls
        w[:, 1] += _SCALE[1] * 1.4 * k * t            # WOB creeps up
        w[:, 7] += _SCALE[7] * 2.0 * k * t            # vibration rises
    elif scenario == "lost_circulation":
        w[:, 3] -= _SCALE[3] * 2.8 * k * t            # standpipe pressure drops
        w[:, 4] += _SCALE[4] * 2.6 * k * t            # flow-out deficit rises
        w[:, 0] += _SCALE[0] * 0.9 * k * t            # slight drilling break
    elif scenario == "washout":
        w[:, 3] -= _SCALE[3] * 1.6 * k * t            # gradual pressure decline
        w[:, 2] += _SCALE[2] * 1.4 * k * np.sin(t * 22.0)  # erratic torque
        w[:, 0] += _SCALE[0] * 1.0 * k * np.sin(t * 17.0)
    # "normal" → just noisy baseline
    return w


def _standardize(win: np.ndarray) -> np.ndarray:
    return (win - _BASE) / _SCALE


def _labels_for(scenario: str, intensity: float) -> np.ndarray:
    y = np.zeros(3, dtype=np.float32)
    idx = {"stuck_pipe": 0, "lost_circulation": 1, "washout": 2}.get(scenario)
    if idx is not None:
        y[idx] = float(np.clip(intensity, 0.0, 1.0) > 0.35)
    return y


# --------------------------------------------------------------------------- #
# NumPy matched-filter CNN (always-available fallback)
# --------------------------------------------------------------------------- #
class _NumpyCNN:
    """Physics-informed 1D conv detector. A normalized ramp kernel convolved with
    each channel measures its trend (rising/falling) ahead of the bit; a small
    fixed dense layer maps trends → failure probabilities. Real conv arithmetic,
    zero dependencies, deterministic."""

    backend = "numpy-matched"

    def _trend(self, x: np.ndarray) -> float:
        """Trend ahead of the bit: mean of the last quarter minus the first
        quarter of the window (a length-T/4 box-difference 1D conv)."""
        q = max(1, T // 4)
        return float(x[-q:].mean() - x[:q].mean())

    def predict(self, win: np.ndarray) -> np.ndarray:
        z = _standardize(win)  # (T, N_CH)
        tr = {name: self._trend(z[:, i]) for i, name in enumerate(FEATURES)}
        relu = lambda v: max(0.0, v)
        hf_torque = float(np.std(np.diff(z[:, 2])))  # high-freq torque energy
        # discriminative matched filters (separate the three failure modes)
        stuck = relu(1.0 * tr["torque_kftlbf"] - 1.0 * tr["rop_m_hr"] + 0.5 * tr["vibration_g"])
        lost = relu(1.0 * tr["flowout_deficit_pct"] - 0.3 * tr["standpipe_psi"])
        wash = relu(3.6 * hf_torque + 0.7 * relu(-tr["standpipe_psi"]) - 0.6 * relu(tr["flowout_deficit_pct"]))
        scores = np.array([stuck, lost, wash])
        return 1.0 / (1.0 + np.exp(-(1.3 * scores - 1.8)))  # calibrated ramp


# --------------------------------------------------------------------------- #
# PyTorch Conv1d CNN (primary when torch is installed)
# --------------------------------------------------------------------------- #
class _TorchCNN:
    backend = "torch"

    def __init__(self):
        import torch
        import torch.nn as nn
        self.torch = torch
        self.net = nn.Sequential(
            nn.Conv1d(N_CH, 16, kernel_size=5, padding=2), nn.ReLU(),
            nn.Conv1d(16, 16, kernel_size=5, padding=2), nn.ReLU(),
            nn.AdaptiveMaxPool1d(1), nn.Flatten(),
            nn.Linear(16, 3),
        )
        cache = "/tmp/drill_cnn.pt"
        if os.path.exists(cache):
            self.net.load_state_dict(torch.load(cache, map_location="cpu"))
        else:
            self._train()
            try:
                torch.save(self.net.state_dict(), cache)
            except OSError:
                pass
        self.net.eval()

    def _train(self, n=3200, epochs=80):
        torch = self.torch
        rng = np.random.default_rng(0)
        X, Y = [], []
        scen = ["normal", "stuck_pipe", "lost_circulation", "washout"]
        for _ in range(n):
            s = scen[rng.integers(0, 4)]
            if s == "normal":
                inten = 0.0
            else:  # clear failures + hard negatives (mild signatures labeled normal)
                inten = rng.uniform(0.55, 1.0) if rng.random() < 0.7 else rng.uniform(0.0, 0.3)
            X.append(_standardize(make_window(s, inten, rng)).T)  # (N_CH, T)
            Y.append(_labels_for(s, inten))
        Xt = torch.tensor(np.array(X), dtype=torch.float32)
        Yt = torch.tensor(np.array(Y), dtype=torch.float32)
        opt = torch.optim.Adam(self.net.parameters(), lr=2e-3)
        lossf = torch.nn.BCEWithLogitsLoss()
        self.net.train()
        for _ in range(epochs):
            opt.zero_grad()
            loss = lossf(self.net(Xt), Yt)
            loss.backward()
            opt.step()

    def predict(self, win: np.ndarray) -> np.ndarray:
        torch = self.torch
        x = torch.tensor(_standardize(win).T[None], dtype=torch.float32)
        with torch.no_grad():
            return torch.sigmoid(self.net(x))[0].numpy()


_MODEL = None


def get_model():
    global _MODEL
    if _MODEL is None:
        try:
            _MODEL = _TorchCNN()
        except Exception:
            _MODEL = _NumpyCNN()
    return _MODEL


# --------------------------------------------------------------------------- #
# public API: risk forecast + XAI
# --------------------------------------------------------------------------- #
def _explain(risks: dict, dominant: str, p: float) -> str:
    if p < 0.4:
        return "All indicators nominal — telemetry trends are stable ahead of the bit; continue autonomous steering."
    msg = {
        "stuck_pipe": "Rising torque with falling ROP and increasing vibration — a stuck-pipe signature is developing. Recommend reducing WOB and working the string before it packs off.",
        "lost_circulation": "Standpipe pressure is dropping while flow-out deficit climbs — losses are building. Recommend a lost-circulation material sweep and reducing ECD.",
        "washout": "Gradual pressure decline with erratic torque — a washout may be forming in the string. Recommend a flow check and inspecting the BHA connections.",
    }[dominant]
    return f"⚠ {dominant.replace('_', ' ').title()} risk {p*100:.0f}% ({p:.2f}). {msg}"


def risk_forecast(scenario: str = "normal", intensity: float = 1.0,
                  window: list | None = None) -> dict:
    if window is not None:
        win = np.asarray(window, dtype=float).reshape(-1, N_CH)[-T:]
        if win.shape[0] < T:  # pad short windows with the first row
            win = np.vstack([np.repeat(win[:1], T - win.shape[0], axis=0), win])
    else:
        win = make_window(scenario, intensity)
    model = get_model()
    probs = np.asarray(model.predict(win), dtype=float)
    risks = {name: round(float(probs[i]), 3) for i, name in enumerate(RISKS)}
    di = int(np.argmax(probs))
    dominant, p = RISKS[di], float(probs[di])
    # channel tails for plotting (last value per channel, physical units)
    tail = {FEATURES[i]: round(float(win[-1, i]), 2) for i in range(N_CH)}
    return {
        "risks": risks,
        "dominant": dominant,
        "confidence": round(p, 3),
        "backend": model.backend,
        "explanation": _explain(risks, dominant, p),
        "channels": tail,
    }


# --------------------------------------------------------------------------- #
# NumPy Monte-Carlo what-if trajectory optimizer
# --------------------------------------------------------------------------- #
def whatif_optimize(inc: float = 68.0, azi: float = 85.0,
                    target_inc: float = 88.0, target_azi: float = 85.0,
                    offset_azi: float = 74.0, n: int = 10000, seed: int = 0) -> dict:
    """Sample n candidate 90 m steering plans (build + turn rate); score each by
    plan-deviation + dogleg + offset-well collision risk − ROP value; return the
    optimum and the population statistics."""
    rng = np.random.default_rng(seed)
    build = rng.uniform(0.0, 3.5, n)          # deg/30 m
    turn = rng.uniform(-2.5, 2.5, n)          # deg/30 m
    inc_end = inc + build * 3.0
    azi_end = azi + turn * 3.0
    dev = np.hypot(inc_end - target_inc, azi_end - target_azi)
    dls = np.hypot(build, turn)               # dogleg proxy
    collision = np.exp(-((azi_end - offset_azi) ** 2) / (2 * 4.0 ** 2))
    rop_gain = 1.0 - 0.15 * (dls / 3.5)       # aggressive doglegs cost ROP
    cost = dev + 0.6 * dls + 3.5 * collision - 1.2 * rop_gain
    b = int(np.argmin(cost))
    feasible = float(np.mean((collision < 0.2) & (dls < 3.0)))
    return {
        "n": n,
        "optimum": {
            "build_rate_deg30m": round(float(build[b]), 2),
            "turn_rate_deg30m": round(float(turn[b]), 2),
            "inc_end_deg": round(float(inc_end[b]), 2),
            "azi_end_deg": round(float(azi_end[b]), 2),
            "dogleg_deg30m": round(float(dls[b]), 2),
            "collision_risk": round(float(collision[b]), 3),
            "plan_deviation_deg": round(float(dev[b]), 2),
            "cost": round(float(cost[b]), 3),
        },
        "feasible_pct": round(feasible * 100, 1),
        "cost_min": round(float(cost.min()), 3),
        "cost_mean": round(float(cost.mean()), 3),
        # thinned scatter for the UI (deviation, dogleg, cost)
        "scatter": [
            {"dev": round(float(dev[i]), 2), "dls": round(float(dls[i]), 2), "cost": round(float(cost[i]), 2)}
            for i in rng.choice(n, size=min(400, n), replace=False)
        ],
        "explanation": (
            f"Evaluated {n:,} candidate steering plans. Optimum builds "
            f"{build[b]:.2f}°/30 m and turns {turn[b]:.2f}°/30 m → reaches inc "
            f"{inc_end[b]:.1f}° / azi {azi_end[b]:.1f}° at {dls[b]:.2f}°/30 m dogleg, "
            f"holding {collision[b]*100:.0f}% offset-well collision risk while protecting ROP."
        ),
    }
