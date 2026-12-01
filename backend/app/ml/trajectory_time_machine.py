"""
Trajectory Time Machine — multi-horizon trend projection for the well path.

Ported from the HEINZERBERG trading engine's "Time Machine" (multi-horizon
linear-trend alignment), re-grounded for directional drilling. Where the trading
version regressed *price vs time* over two horizons and asked "do the horizons
agree?", this regresses a *survey channel vs measured depth* (inclination /
azimuth) over a short and a long depth window and asks the same question — then
projects the bit's path AHEAD with an OLS prediction cone and a plan-adherence
verdict.

For each channel it computes:
  · short-window and long-window linear fits (slope = build/turn rate),
  · trend alignment between the two horizons (same direction + similar rate),
  · a forward projection with a 95% OLS prediction band (the uncertainty cone
    that widens as we extrapolate away from the data),
  · a plan-adherence status by projecting the plan trend alongside the actual.

Pure NumPy, no external services — mirrors the drill_ai.py graceful pattern.
The trading-specific enrichments (Kraken/yfinance feeds, Lyapunov/chaos damping,
skip-trigrams, fingerprints) are intentionally dropped; only the transferable
core survives.
"""
from __future__ import annotations

import math

import numpy as np

# a survey is taken every 30 m; "build/turn rate" is conventionally per 30 m
PER = 30.0
# alignment: short- vs long-horizon build rates within this many deg/30m agree
BUILD_DELTA_THRESHOLD = 0.6
# rate spread (deg/30m) at which horizon confidence decays to zero
BUILD_SPREAD_ZERO = 3.0
# ~95% two-sided prediction band
T_CRIT = 2.0
DEFAULT_HORIZON_M = 150.0
N_SHORT = 8    # recent points → responsive near-term trend
N_LONG = 20    # longer points → structural trend


def _fit(x: np.ndarray, y: np.ndarray) -> dict | None:
    """OLS fit y = slope*x + intercept plus everything needed for a prediction
    band: residual std, n, x-mean and Sxx = Σ(x-x̄)²."""
    n = len(x)
    if n < 3:
        return None
    x = x.astype(float)
    y = y.astype(float)
    A = np.vstack([x, np.ones_like(x)]).T
    slope, intercept = np.linalg.lstsq(A, y, rcond=None)[0]
    pred = slope * x + intercept
    ss_res = float(np.sum((y - pred) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-12 else 1.0
    dof = max(1, n - 2)
    resid_std = math.sqrt(ss_res / dof)
    xbar = float(x.mean())
    sxx = float(np.sum((x - xbar) ** 2)) or 1e-9
    return {
        "slope": float(slope), "intercept": float(intercept),
        "r2": max(0.0, min(1.0, r2)), "resid_std": resid_std,
        "n": n, "xbar": xbar, "sxx": sxx,
        "rate_per30": float(slope * PER),  # deg per 30 m (build / turn rate)
    }


def _band(fit: dict, x0: float) -> float:
    """95% OLS prediction half-width at x0 — widens as x0 leaves the data."""
    se = fit["resid_std"] * math.sqrt(1.0 + 1.0 / fit["n"] + (x0 - fit["xbar"]) ** 2 / fit["sxx"])
    return T_CRIT * se


def _sign(rate: float, tol: float = 0.05) -> int:
    if abs(rate) < tol:
        return 0
    return 1 if rate > 0 else -1


def _compass(imm: float, short: float, long: float, kind: str) -> dict:
    """Three-horizon agreement badge (immediate / short / long build rate)."""
    up, dn = ("building", "dropping") if kind == "inc" else ("turning right", "turning left")
    si, ss, sl = _sign(imm), _sign(short), _sign(long)
    table = {
        (1, 1, 1): (f"Consistently {up}", ["🟢", "🟢", "🟢"]),
        (-1, -1, -1): (f"Consistently {dn}", ["🔴", "🔴", "🔴"]),
        (-1, 1, 1): (f"Near-term correction — trend still {up}", ["🟡", "🟢", "🟢"]),
        (1, -1, -1): (f"Near-term kick — trend still {dn}", ["🟡", "🔴", "🔴"]),
        (1, 1, -1): (f"Turning to {up}", ["🟢", "🟢", "🟡"]),
        (-1, -1, 1): (f"Rolling over to {dn}", ["🔴", "🔴", "🟡"]),
    }
    label, badges = table.get((si, ss, sl), ("Trend unclear — mixed horizons", ["⚪", "⚪", "⚪"]))
    return {"signal": label, "badges": badges, "signs": {"immediate": si, "short": ss, "long": sl}}


def _channel(name: str, kind: str, md: np.ndarray, actual: np.ndarray,
             plan: np.ndarray | None, horizon_m: float, step: float) -> dict:
    long_fit = _fit(md[-N_LONG:], actual[-N_LONG:])
    short_fit = _fit(md[-N_SHORT:], actual[-N_SHORT:])
    imm_fit = _fit(md[-4:], actual[-4:]) if len(md) >= 4 else short_fit
    if not long_fit or not short_fit:
        return {"name": name, "error": "insufficient survey history"}

    b_short, b_long = short_fit["rate_per30"], long_fit["rate_per30"]
    delta = abs(b_short - b_long)
    same_sign = (b_short >= 0) == (b_long >= 0)
    aligned = delta < BUILD_DELTA_THRESHOLD and same_sign
    direction = "hold" if _sign(b_short) == 0 else ("build" if b_short > 0 else "drop")
    if kind == "azi":
        direction = "hold" if _sign(b_short) == 0 else ("right" if b_short > 0 else "left")

    r2_avg = (short_fit["r2"] + long_fit["r2"]) / 2.0
    confidence = 100.0 * (1.0 - min(1.0, delta / BUILD_SPREAD_ZERO)) * r2_avg
    confidence = round(max(0.0, min(100.0, confidence)), 1)

    # forward projection with widening OLS prediction cone (short-horizon slope
    # drives the near-term path; the long horizon informs confidence)
    md_now = float(md[-1])
    val_now = float(actual[-1])
    proj = []
    x = md_now + step
    while x <= md_now + horizon_m + 1e-6:
        v = short_fit["slope"] * x + short_fit["intercept"]
        hw = _band(short_fit, x)
        proj.append({"md": round(x, 1), "value": round(v, 3),
                     "lo": round(v - hw, 3), "hi": round(v + hw, 3)})
        x += step
    end = proj[-1] if proj else {"md": md_now, "value": val_now, "lo": val_now, "hi": val_now}

    ch = {
        "name": name, "kind": kind,
        "value_now": round(val_now, 3), "md_now": round(md_now, 1),
        "short": {"rate_per30": round(b_short, 3), "r2": round(short_fit["r2"], 3)},
        "long": {"rate_per30": round(b_long, 3), "r2": round(long_fit["r2"], 3)},
        "aligned": bool(aligned), "delta_rate": round(delta, 3),
        "direction": direction, "confidence": confidence,
        "compass": _compass(imm_fit["rate_per30"] if imm_fit else b_short, b_short, b_long, kind),
        "projection": proj,
        "projected_at_horizon": {"md": end["md"], "value": end["value"],
                                 "lo": end["lo"], "hi": end["hi"]},
    }

    # plan adherence: project the plan trend alongside the actual and compare gaps
    if plan is not None and len(plan) >= N_SHORT:
        plan_fit = _fit(md[-N_LONG:], plan[-N_LONG:])
        gap_now = float(plan[-1] - actual[-1])
        if plan_fit:
            plan_end = plan_fit["slope"] * end["md"] + plan_fit["intercept"]
            gap_proj = float(plan_end - end["value"])
        else:
            plan_end, gap_proj = float(plan[-1]), gap_now
        widening = abs(gap_proj) > abs(gap_now) + 0.2
        # projected band clears the plan line → the path will miss the plan
        off_plan = not (end["lo"] <= plan_end <= end["hi"])
        if off_plan and widening:
            status = "diverging"
        elif abs(gap_proj) < abs(gap_now) - 0.2:
            status = "converging"
        else:
            status = "on-plan"
        ch["plan"] = {
            "status": status,
            "gap_now": round(gap_now, 2),
            "gap_projected": round(gap_proj, 2),
            "plan_at_horizon": round(plan_end, 3),
        }
    return ch


def _explain(channels: list[dict], horizon_m: float) -> str:
    parts = []
    for ch in channels:
        if ch.get("error"):
            continue
        unit = "inclination" if ch["kind"] == "inc" else "azimuth"
        rate = ch["short"]["rate_per30"]
        verb = ch["direction"]
        line = (f"{unit.capitalize()} {verb} at {rate:+.2f}°/30m "
                f"→ ~{ch['projected_at_horizon']['value']:.1f}° in {horizon_m:.0f} m "
                f"(±{(ch['projected_at_horizon']['hi'] - ch['projected_at_horizon']['value']):.1f}°, "
                f"{ch['confidence']:.0f}% conf).")
        if ch.get("plan"):
            st = ch["plan"]["status"]
            if st == "diverging":
                line += f" ⚠ Diverging from plan (gap {ch['plan']['gap_now']:+.1f}° → {ch['plan']['gap_projected']:+.1f}°)."
            elif st == "converging":
                line += " Converging back onto plan."
            else:
                line += " Tracking the plan."
        parts.append(line)
    return " ".join(parts) if parts else "Acquiring survey history…"


def project_trajectory(inc: list[dict] | None, azi: list[dict] | None,
                       horizon_m: float = DEFAULT_HORIZON_M,
                       step_m: float = 10.0) -> dict:
    """Main entry. `inc`/`azi` are lists of {md, actual, plan?} survey samples
    ordered by increasing MD. Returns per-channel projections + cones + a
    plan-adherence verdict + an XAI explanation."""
    horizon_m = float(max(30.0, min(600.0, horizon_m)))
    channels: list[dict] = []
    for name, kind, rows in (("Inclination", "inc", inc), ("Azimuth", "azi", azi)):
        if not rows or len(rows) < N_SHORT:
            channels.append({"name": name, "kind": kind,
                             "error": "insufficient survey history"})
            continue
        md = np.array([r["md"] for r in rows], dtype=float)
        actual = np.array([r["actual"] for r in rows], dtype=float)
        has_plan = all("plan" in r and r["plan"] is not None for r in rows)
        plan = np.array([r["plan"] for r in rows], dtype=float) if has_plan else None
        channels.append(_channel(name, kind, md, actual, plan, horizon_m, step_m))

    ok = [c for c in channels if not c.get("error")]
    overall_conf = round(float(np.mean([c["confidence"] for c in ok])), 1) if ok else 0.0
    statuses = [c["plan"]["status"] for c in ok if c.get("plan")]
    if "diverging" in statuses:
        verdict = "diverging"
    elif statuses and all(s in ("on-plan", "converging") for s in statuses):
        verdict = "on-plan"
    else:
        verdict = "unknown"

    return {
        "horizon_m": horizon_m,
        "channels": channels,
        "overall_confidence": overall_conf,
        "plan_verdict": verdict,
        "explanation": _explain(channels, horizon_m),
    }
