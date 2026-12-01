"""
Geração de modelos sintéticos em camadas para demonstração e testes.
"""
from __future__ import annotations

from typing import Dict

import numpy as np

from .operators import acoustic_forward_operator, elastic_forward_operator

FACIES_PROPS = {
    "argila": {"Vp": 2000.0, "Vs": 1000.0, "rho": 2.10},
    "areia": {"Vp": 3000.0, "Vs": 1800.0, "rho": 2.30},
    "calcario": {"Vp": 4000.0, "Vs": 2500.0, "rho": 2.70},
    "sal": {"Vp": 4500.0, "Vs": 2800.0, "rho": 2.20},
}


def layered_earth(n: int, seed: int = 42, n_layers: int = 12) -> Dict:
    """Modelo 1D em camadas com fácies realistas e ruído intra-camada suave."""
    rng = np.random.default_rng(seed)
    names = list(FACIES_PROPS.keys())
    boundaries = np.sort(rng.choice(np.arange(20, n - 20), n_layers - 1, replace=False))
    boundaries = np.concatenate([[0], boundaries, [n]])

    Vp = np.zeros(n)
    Vs = np.zeros(n)
    rho = np.zeros(n)
    facies = np.empty(n, dtype=object)

    prev = None
    for lo, hi in zip(boundaries[:-1], boundaries[1:]):
        choices = [f for f in names if f != prev]
        f = rng.choice(choices)
        prev = f
        p = FACIES_PROPS[f]
        seg = hi - lo
        trend = rng.normal(0, 0.01) * np.linspace(0, 1, seg)
        Vp[lo:hi] = p["Vp"] * (1 + 0.005 * rng.standard_normal(seg) + trend)
        Vs[lo:hi] = p["Vs"] * (1 + 0.006 * rng.standard_normal(seg) + trend)
        rho[lo:hi] = p["rho"] * (1 + 0.002 * rng.standard_normal(seg))
        facies[lo:hi] = f

    return {"Vp": Vp, "Vs": Vs, "rho": rho, "impedance": Vp * rho, "facies": facies}


def _facies_of(formation_name: str) -> str:
    """Map a formation lithology label to one of the four inversion facies."""
    n = (formation_name or "").strip().lower()
    if "sand" in n or "areia" in n or "arenito" in n:
        return "areia"
    if "shale" in n or "argila" in n or "folhelho" in n:
        return "argila"
    if "carbon" in n or "calc" in n or "lime" in n or "dolomit" in n:
        return "calcario"
    if "salt" in n or "sal" in n or "halit" in n:
        return "sal"
    return "areia"


def earth_from_formations(formations: list[dict], n: int, seed: int = 42) -> Dict:
    """Build a 1-D elastic earth (Vp, Vs, ρ, impedance, facies) FROM a loaded
    formation table via transparent rock physics — so the Phoenix inversion is
    faithful to the spreadsheet, not a random synthetic model.

    Per layer: facies from lithology → matrix Vp/Vs/ρ (FACIES_PROPS). Porosity
    lowers Vp/Vs (consolidation trend) and ρ (fluid-filled pore space); the pore
    fluid density comes from the oil/water/gas saturations; free gas adds a small
    Vp drop (Gassmann-lite) that gives the AVO response real meaning. Each layer
    fills a depth-proportional sample band, so sequence and thickness are honoured.
    """
    layers = [l for l in (formations or []) if l.get("depth_end", 0) > l.get("depth_start", 0)]
    if not layers:
        return layered_earth(n, seed=seed)
    layers = sorted(layers, key=lambda l: l["depth_start"])
    top = layers[0]["depth_start"]
    bot = layers[-1]["depth_end"]
    span = max(bot - top, 1.0)
    rng = np.random.default_rng(seed)

    Vp = np.zeros(n); Vs = np.zeros(n); rho = np.zeros(n)
    facies = np.empty(n, dtype=object)

    RHO_BRINE, RHO_OIL, RHO_GAS = 1.03, 0.80, 0.25  # g/cc

    def band(depth):  # sample index for a depth
        return int(round((depth - top) / span * (n - 1)))

    for l in layers:
        f = _facies_of(l.get("formation_name", ""))
        p = FACIES_PROPS[f]
        phi = float(l.get("porosity", 0.0))
        so = float(l.get("oil_saturation", 0.0))
        sw = float(l.get("water_saturation", 0.0))
        sg = float(l.get("gas_saturation", 0.0))
        stot = so + sw + sg
        if stot > 0:
            so, sw, sg = so / stot, sw / stot, sg / stot
        rho_fluid = sw * RHO_BRINE + so * RHO_OIL + sg * RHO_GAS

        # rock physics: porosity softens the frame, gas drops Vp a little
        vp = p["Vp"] * (1.0 - 0.9 * phi) * (1.0 - 0.12 * sg)
        vs = p["Vs"] * (1.0 - 0.8 * phi)            # gas barely affects Vs
        rho_matrix = p["rho"]
        rk = rho_matrix * (1.0 - phi) + rho_fluid * phi

        lo, hi = band(l["depth_start"]), max(band(l["depth_end"]), band(l["depth_start"]) + 1)
        lo = max(0, min(lo, n - 1)); hi = max(lo + 1, min(hi, n))
        seg = hi - lo
        trend = rng.normal(0, 0.008) * np.linspace(0, 1, seg)
        Vp[lo:hi] = vp * (1 + 0.004 * rng.standard_normal(seg) + trend)
        Vs[lo:hi] = vs * (1 + 0.005 * rng.standard_normal(seg) + trend)
        rho[lo:hi] = rk * (1 + 0.002 * rng.standard_normal(seg))
        facies[lo:hi] = f

    # fill any untouched samples (rounding gaps) by forward-fill
    for i in range(n):
        if Vp[i] == 0:
            j = i - 1 if i > 0 else i + 1
            Vp[i], Vs[i], rho[i], facies[i] = Vp[j], Vs[j], rho[j], facies[j]

    return {"Vp": Vp, "Vs": Vs, "rho": rho, "impedance": Vp * rho, "facies": facies}


def low_frequency_from_truth(prop: np.ndarray, sigma: float = 25.0) -> np.ndarray:
    """
    Modelo de baixa frequência "de poço": versão fortemente suavizada da
    propriedade verdadeira (equivale a interpolar o log do poço no grid).
    """
    from scipy.ndimage import gaussian_filter1d

    return np.exp(gaussian_filter1d(np.log(prop), sigma=sigma))


def acoustic_seismogram(impedance: np.ndarray, wavelet: np.ndarray,
                        noise: float = 0.05, seed: int = 7) -> np.ndarray:
    """d = G ln(Z) + ruído, com G = W·½D (mesma física da inversão)."""
    rng = np.random.default_rng(seed)
    n = len(impedance)
    G = acoustic_forward_operator(wavelet, n)
    clean = G @ np.log(impedance)
    scale = np.std(clean) or 1.0
    return clean + noise * scale * rng.standard_normal(n)


def elastic_seismograms(Vp: np.ndarray, Vs: np.ndarray, rho: np.ndarray,
                        wavelet: np.ndarray, angles: list[float],
                        noise: float = 0.05, seed: int = 7) -> list[np.ndarray]:
    """Gathers de ângulo consistentes com o operador AVO da inversão."""
    rng = np.random.default_rng(seed)
    n = len(Vp)
    G = elastic_forward_operator(wavelet, np.radians(angles), n)
    m = np.concatenate([np.log(Vp), np.log(Vs), np.log(rho)])
    d = G @ m
    scale = np.std(d) or 1.0
    d = d + noise * scale * rng.standard_normal(len(d))
    return [d[i * n:(i + 1) * n] for i in range(len(angles))]
