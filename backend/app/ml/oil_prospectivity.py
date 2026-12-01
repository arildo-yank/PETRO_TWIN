"""Deterministic 3-D oil prospectivity model conditioned by the active field data.

This is a screening engine, not a reserves estimator.  It turns the project's
formation table into a spatial property ensemble, evaluates petroleum-system
factors cell by cell, and ranks separated candidate well locations.
"""
from __future__ import annotations

import math
from typing import Iterable

import numpy as np

from . import campos_geo


WEIGHTS = {
    "reservoir": 0.20,
    "hydrocarbon": 0.23,
    "rock_quality": 0.18,
    "trap": 0.16,
    "seal": 0.10,
    "charge": 0.08,
    "data_confidence": 0.05,
}


def _clip(a):
    return np.clip(a, 0.001, 1.0)


def _facies_probability(name: str) -> float:
    name = name.lower()
    if "sand" in name:
        return 0.94
    if "carbonate" in name or "lime" in name:
        return 0.82
    if "shale" in name or "clay" in name:
        return 0.10
    if "salt" in name:
        return 0.02
    return 0.45


def _seal_probability(layers: list[dict], index: int) -> float:
    """Seal support from low-permeability units above/adjacent to a target."""
    scores = []
    for j in range(max(0, index - 2), index + 1):
        layer = layers[j]
        name = str(layer.get("formation_name", "")).lower()
        lith = 1.0 if ("salt" in name or "shale" in name) else 0.25
        perm = float(layer.get("permeability", 1.0))
        tight = 1.0 / (1.0 + math.sqrt(max(perm, 0.0)) / 3.0)
        thick = min(float(layer.get("thickness", 0.0)) / 250.0, 1.0)
        scores.append((0.55 * lith + 0.45 * tight) * (0.45 + 0.55 * thick))
    return max(scores, default=0.2)


def build_volume(nx: int = 34, ny: int = 26, seed: int = 73,
                 layers: Iterable[dict] | None = None) -> dict:
    layers = list(layers or campos_geo._active_formations())
    if not layers:
        raise ValueError("No formation data loaded")
    nx, ny = max(12, min(nx, 60)), max(10, min(ny, 50))
    x_axis = np.linspace(0.0, 16.0, nx)
    y_axis = np.linspace(0.0, 12.0, ny)
    xx, yy = np.meshgrid(x_axis, y_axis)

    # Four smooth geological controls. Seed changes the realization while the
    # same dataset + seed is exactly reproducible.
    rng = np.random.default_rng(seed)
    centers = [(rng.uniform(2, 14), rng.uniform(2, 10), rng.uniform(1.6, 3.6)) for _ in range(4)]
    domes = np.zeros_like(xx)
    for cx, cy, width in centers:
        domes += np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * width ** 2))
    domes = (domes - domes.min()) / max(float(np.ptp(domes)), 1e-9)
    channels = 0.5 + 0.5 * np.sin(xx * 0.72 + np.sin(yy * 0.55) * 1.7)
    texture = 0.5 + 0.25 * np.sin(xx * 1.37 + yy * .61) + 0.25 * np.cos(yy * 1.11 - xx * .29)
    texture = (texture - texture.min()) / max(float(np.ptp(texture)), 1e-9)

    well_xy = np.array([[2.2, 2.0], [5.0, 8.8], [8.2, 5.8], [11.7, 3.2], [14.1, 9.4]])
    distance = np.min(np.sqrt((xx[..., None] - well_xy[:, 0]) ** 2 + (yy[..., None] - well_xy[:, 1]) ** 2), axis=2)
    confidence = 0.48 + 0.50 * np.exp(-distance / 3.2)
    charge_field = 0.55 + 0.40 * np.exp(-((xx - 7.4) ** 2 / 35 + (yy - 6.7) ** 2 / 22))

    cells: list[dict] = []
    grids: list[dict] = []
    for iz, layer in enumerate(layers):
        name = str(layer.get("formation_name", "Unknown"))
        phi0 = float(layer.get("porosity", 0.0))
        k0 = max(float(layer.get("permeability", 0.01)), 0.01)
        so0 = float(layer.get("oil_saturation", 0.0))
        sw0 = float(layer.get("water_saturation", 0.0))
        depth = 0.5 * (float(layer["depth_start"]) + float(layer["depth_end"]))

        reservoir = _clip(_facies_probability(name) * (0.72 + 0.28 * channels))
        porosity = np.clip(phi0 * (0.72 + 0.42 * channels + 0.12 * texture), 0.01, 0.38)
        permeability = np.clip(k0 * np.exp((texture - .5) * 1.5) * (0.7 + 0.6 * channels), 0.001, 2500)
        oil_sat = np.clip(so0 * (0.70 + 0.38 * domes) * (1.06 - 0.18 * sw0), 0, 0.92)
        rock_quality = _clip((porosity / .30) ** .60 * (np.log10(permeability + 1) / np.log10(251)) ** .40)
        trap = _clip(0.12 + 0.88 * domes)
        seal = _clip(np.full_like(xx, _seal_probability(layers, iz)) * (0.87 + 0.13 * texture))
        maturity = float(np.clip(1.0 - abs(depth - 2600.0) / 2600.0, .25, 1.0))
        charge = _clip(charge_field * maturity)
        hydrocarbon = _clip(oil_sat * (0.78 + 0.22 * charge))

        factors = {"reservoir": reservoir, "hydrocarbon": hydrocarbon,
                   "rock_quality": rock_quality, "trap": trap, "seal": seal,
                   "charge": charge, "data_confidence": confidence}
        log_score = sum(weight * np.log(_clip(factors[key])) for key, weight in WEIGHTS.items())
        score = np.exp(log_score) * confidence
        score *= np.where(reservoir < .15, .22, 1.0)
        score = np.clip(score, 0, 1)

        grids.append({"layer": iz, "formation": name, "depth_ft": round(depth, 1),
                      "score": score, "porosity": porosity, "permeability": permeability,
                      "saturation": oil_sat, "confidence": confidence, "factors": factors})
        for iy in range(ny):
            for ix in range(nx):
                cells.append({"x_km": round(float(x_axis[ix]), 3), "y_km": round(float(y_axis[iy]), 3),
                              "depth_ft": round(depth, 1), "layer": iz,
                              "score": round(float(score[iy, ix]) * 100, 2),
                              "porosity": round(float(porosity[iy, ix]) * 100, 2),
                              "permeability_md": round(float(permeability[iy, ix]), 2),
                              "oil_saturation": round(float(oil_sat[iy, ix]) * 100, 2),
                              "confidence": round(float(confidence[iy, ix]) * 100, 2),
                              "formation": name})

    # Greedy non-maximum selection, keeping targets at least 2.2 km apart.
    ranked = sorted(cells, key=lambda c: c["score"], reverse=True)
    candidates = []
    for cell in ranked:
        if cell["score"] < 20:
            break
        if any(math.hypot(cell["x_km"] - c["x_km"], cell["y_km"] - c["y_km"]) < 2.2 for c in candidates):
            continue
        grid = grids[cell["layer"]]
        ix = int(np.argmin(abs(x_axis - cell["x_km"])))
        iy = int(np.argmin(abs(y_axis - cell["y_km"])))
        candidate = dict(cell)
        candidate["id"] = f"P-{len(candidates) + 1:02d}"
        candidate["factors"] = {k: round(float(v[iy, ix]) * 100, 1) for k, v in grid["factors"].items()}
        candidate["risk"] = "LOW" if cell["confidence"] >= 75 else "MEDIUM"
        candidates.append(candidate)
        if len(candidates) == 6:
            break

    return {
        "engine": "YANKCO Oil Prospectivity Engine 3D",
        "mode": "DEMO",
        "version": "1.0.0",
        "dataset": campos_geo.snapshot()["dataset"],
        "grid": {"nx": nx, "ny": ny, "nz": len(layers), "cell_count": len(cells),
                 "extent_km": [16.0, 12.0], "depth_unit": "ft"},
        "cells": cells,
        "candidates": candidates,
        "weights": WEIGHTS,
        "wells": [{"id": f"W-{i+1:02d}", "x_km": float(x), "y_km": float(y)} for i, (x, y) in enumerate(well_xy)],
        "method": "Weighted geometric petroleum-system risking with spatially conditioned petrophysical realization",
        "disclaimer": "DEMO Screening with a synthetic spatial realization; not proof of hydrocarbons or a reserves estimate.",
    }
