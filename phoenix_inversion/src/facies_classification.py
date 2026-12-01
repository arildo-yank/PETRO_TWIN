"""
Classificação Bayesiana de fácies a partir de propriedades elásticas.

P(fácies | Vp, Vs, ρ) ∝ N(x; μ_f, Σ_f) · P(fácies)
"""
from __future__ import annotations

from typing import Dict

import numpy as np
from scipy.stats import multivariate_normal


class PhoenixFaciesClassification:
    """Classificação Bayesiana com PDFs gaussianas multivariadas por fácies."""

    def __init__(self, config):
        self.config = config
        self.facies_names = list(config.facies_names)
        self.n_facies = config.n_facies
        self.facies_models: Dict | None = None

    # ---- treinamento ---------------------------------------------------------
    def learn_from_wells(self, well_data: Dict) -> Dict:
        Vp = np.asarray(well_data.get("Vp", []), dtype=float)
        Vs = np.asarray(well_data.get("Vs", []), dtype=float)
        rho = np.asarray(well_data.get("rho", []), dtype=float)
        facies = np.asarray(well_data.get("facies", []))

        if facies.size == 0:
            self.facies_models = self._get_default_facies_models()
            return self.facies_models

        models: Dict = {}
        defaults = self._get_default_facies_models()
        for name in self.facies_names:
            mask = facies == name
            if mask.sum() >= 4:
                X = np.stack([Vp[mask], Vs[mask], rho[mask]])
                cov = np.cov(X)
                cov += np.eye(3) * 1e-6 * np.trace(cov)  # regularização
                models[name] = {
                    "mean": X.mean(axis=1),
                    "cov": cov,
                    "prior": float(mask.sum()) / len(facies),
                }
            else:
                models[name] = defaults.get(name, list(defaults.values())[0])

        self.facies_models = models
        return models

    @staticmethod
    def _get_default_facies_models() -> Dict:
        return {
            "areia": {"mean": np.array([3000.0, 1800.0, 2.3]),
                      "cov": np.diag([300.0 ** 2, 200.0 ** 2, 0.10 ** 2]), "prior": 0.3},
            "argila": {"mean": np.array([2000.0, 1000.0, 2.1]),
                       "cov": np.diag([400.0 ** 2, 300.0 ** 2, 0.10 ** 2]), "prior": 0.3},
            "calcario": {"mean": np.array([4000.0, 2500.0, 2.7]),
                         "cov": np.diag([500.0 ** 2, 400.0 ** 2, 0.10 ** 2]), "prior": 0.2},
            "sal": {"mean": np.array([4500.0, 2800.0, 2.2]),
                    "cov": np.diag([200.0 ** 2, 150.0 ** 2, 0.05 ** 2]), "prior": 0.2},
        }

    # ---- classificação ---------------------------------------------------------
    def classify(self, Vp: np.ndarray, Vs: np.ndarray, rho: np.ndarray) -> Dict:
        if self.facies_models is None:
            self.facies_models = self._get_default_facies_models()

        X = np.stack([np.asarray(Vp, float), np.asarray(Vs, float),
                      np.asarray(rho, float)], axis=1)
        n_samples = X.shape[0]
        n_facies = len(self.facies_names)

        posterior = np.zeros((n_samples, n_facies))
        for i, name in enumerate(self.facies_names):
            m = self.facies_models[name]
            posterior[:, i] = multivariate_normal.pdf(
                X, mean=m["mean"], cov=m["cov"], allow_singular=True
            ) * m["prior"]

        total = posterior.sum(axis=1, keepdims=True)
        total[total == 0] = 1.0
        posterior /= total

        idx = np.argmax(posterior, axis=1)
        return {
            "facies": [self.facies_names[i] for i in idx],
            "facies_idx": idx,
            "posterior": posterior,
            "confidence": posterior.max(axis=1),
            "facies_names": self.facies_names,
        }

    # ---- visualização ------------------------------------------------------------
    def plot_facies(self, facies_result: Dict, Vp: np.ndarray, Vs: np.ndarray):
        import matplotlib.pyplot as plt

        colors = {"areia": "gold", "argila": "sienna", "calcario": "gray", "sal": "lightblue"}
        fig, axes = plt.subplots(1, 2, figsize=(12, 4))

        facies = np.asarray(facies_result["facies"])
        for name in self.facies_names:
            mask = facies == name
            axes[0].scatter(np.asarray(Vp)[mask], np.asarray(Vs)[mask],
                            c=colors.get(name, "black"), label=name, alpha=0.6, s=12)
        axes[0].set(xlabel="Vp (m/s)", ylabel="Vs (m/s)", title="Crossplot Vp × Vs")
        axes[0].legend()
        axes[0].grid(True)

        im = axes[1].imshow(facies_result["posterior"].T, aspect="auto", cmap="viridis")
        axes[1].set(xlabel="Amostra", ylabel="Fácies", title="Probabilidades Posteriores")
        axes[1].set_yticks(range(len(self.facies_names)), self.facies_names)
        fig.colorbar(im, ax=axes[1])

        fig.tight_layout()
        return fig
