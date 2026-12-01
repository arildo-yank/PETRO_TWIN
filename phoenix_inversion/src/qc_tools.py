"""
Ferramentas de QC — comparação com poços, métricas e relatórios.
"""
from __future__ import annotations

from typing import Dict

import numpy as np


class PhoenixQC:
    """QC quantitativo e visual da inversão."""

    def __init__(self, config):
        self.config = config

    # ---- métricas -------------------------------------------------------------
    @staticmethod
    def metrics(inversion: np.ndarray, reference: np.ndarray) -> Dict:
        n = min(len(inversion), len(reference))
        inv, ref = np.asarray(inversion[:n], float), np.asarray(reference[:n], float)
        corr = float(np.corrcoef(inv, ref)[0, 1])
        rmse = float(np.sqrt(np.mean((inv - ref) ** 2)))
        rng = float(np.ptp(ref)) or 1.0
        return {"correlation": corr, "rmse": rmse, "nrmse": rmse / rng}

    def qc_report(self, inversion_results: Dict, well_logs: Dict) -> Dict:
        report = {"wells": [], "correlations": [], "rmses": [], "nrmse": []}
        for well_name, well_log in well_logs.items():
            inversion = inversion_results.get(well_name)
            if inversion is None:
                continue
            m = self.metrics(inversion, well_log)
            report["wells"].append(well_name)
            report["correlations"].append(m["correlation"])
            report["rmses"].append(m["rmse"])
            report["nrmse"].append(m["nrmse"])

        report["avg_correlation"] = float(np.mean(report["correlations"])) if report["correlations"] else 0.0
        report["avg_rmse"] = float(np.mean(report["rmses"])) if report["rmses"] else 0.0
        report["passed"] = report["avg_correlation"] >= self.config.qc_threshold
        return report

    # ---- visual -----------------------------------------------------------------
    def compare_sections(self, original: np.ndarray, inverted: np.ndarray,
                         title: str = "Comparação"):
        import matplotlib.pyplot as plt

        fig, axes = plt.subplots(1, 3, figsize=(15, 5))
        for ax, data, cmap, name in (
            (axes[0], original, "seismic", "Original"),
            (axes[1], inverted, "viridis", "Invertido"),
            (axes[2], original - inverted, "RdBu", "Diferença"),
        ):
            im = ax.imshow(np.atleast_2d(data).T, aspect="auto", cmap=cmap)
            ax.set(title=name, xlabel="Traço", ylabel="Tempo")
            fig.colorbar(im, ax=ax)
        fig.suptitle(title)
        fig.tight_layout()
        return fig

    def compare_with_well(self, inversion_result: np.ndarray, well_log: np.ndarray,
                          well_name: str = "Poço"):
        import matplotlib.pyplot as plt

        n = min(len(inversion_result), len(well_log))
        inv, well = inversion_result[:n], well_log[:n]
        depth = np.arange(n)

        fig, axes = plt.subplots(1, 2, figsize=(12, 5))
        axes[0].plot(inv, depth, label="Inversão", lw=2)
        axes[0].plot(well, depth, label=well_name, lw=2)
        axes[0].set(xlabel="Valor", ylabel="Tempo", title=f"Comparação com {well_name}")
        axes[0].invert_yaxis()
        axes[0].legend()
        axes[0].grid(True)

        axes[1].scatter(well, inv, alpha=0.5, s=10)
        lo, hi = min(well.min(), inv.min()), max(well.max(), inv.max())
        axes[1].plot([lo, hi], [lo, hi], "r--", alpha=0.5)
        m = self.metrics(inv, well)
        axes[1].set(xlabel=well_name, ylabel="Inversão",
                    title=f"Crossplot · r = {m['correlation']:.3f}")
        axes[1].grid(True)

        fig.tight_layout()
        return fig
