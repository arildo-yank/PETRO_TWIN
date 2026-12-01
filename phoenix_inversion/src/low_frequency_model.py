"""
Modelagem de baixa frequência — interpolação de dados de poço
(proporcional, paralela ou Gaussiana) para condicionar a priori Bayesiana.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
from scipy.ndimage import gaussian_filter, gaussian_filter1d


class LowFrequencyModel:
    """Modelos de baixa frequência a partir de poços e horizontes."""

    def __init__(self, config):
        self.config = config

    # ---- interpolação 3D -----------------------------------------------------
    def interpolate_wells(self, well_data: List[Dict],
                          grid_shape: Tuple[int, int, int],
                          method: str | None = None) -> np.ndarray:
        method = method or self.config.lf_method
        coords = np.array([[w["x"], w["y"], w["z"]] for w in well_data], dtype=float)
        values = np.array([w["value"] for w in well_data], dtype=float)

        if method == "proportional":
            return self._interpolate_proportional(coords, values, grid_shape)
        if method == "parallel":
            model = self._interpolate_proportional(coords, values, grid_shape)
            return gaussian_filter1d(model, sigma=1.0, axis=2)
        if method == "gaussian":
            model = self._interpolate_proportional(coords, values, grid_shape)
            return gaussian_filter(model, sigma=max(self.config.lf_smoothing / 10, 0.5))
        raise ValueError(f"Método desconhecido: {method}")

    @staticmethod
    def _interpolate_proportional(coords: np.ndarray, values: np.ndarray,
                                  grid_shape: Tuple[int, int, int]) -> np.ndarray:
        from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator

        nx, ny, nz = grid_shape
        x = np.linspace(coords[:, 0].min(), coords[:, 0].max(), nx)
        y = np.linspace(coords[:, 1].min(), coords[:, 1].max(), ny)
        z = np.linspace(coords[:, 2].min(), coords[:, 2].max(), nz)
        X, Y, Z = np.meshgrid(x, y, z, indexing="ij")
        pts = np.stack([X.ravel(), Y.ravel(), Z.ravel()], axis=1)

        if len(values) >= 4:
            interp = LinearNDInterpolator(coords, values)
            flat = interp(pts)
            nan = np.isnan(flat)
            if nan.any():
                near = NearestNDInterpolator(coords, values)
                flat[nan] = near(pts[nan])
        else:
            near = NearestNDInterpolator(coords, values)
            flat = near(pts)

        return flat.reshape(nx, ny, nz)

    # ---- modelo 2D para inversão -----------------------------------------------
    def create_low_frequency_model(self, seismic_data: np.ndarray,
                                   well_logs: List[Dict],
                                   horizons: List[np.ndarray] | None = None) -> Dict:
        seismic_data = np.atleast_2d(seismic_data)
        n_traces, n_samples = seismic_data.shape
        z = np.linspace(0, 1, n_samples)

        well_values = []
        for well in well_logs:
            log = np.asarray(well.get("log", np.full(n_samples, 3000.0)), dtype=float)
            if len(log) != n_samples:
                log = np.interp(z, np.linspace(0, 1, len(log)), log)
            well_values.append(log)

        lf = np.mean(well_values, axis=0) if well_values else np.full(n_samples, 3000.0)
        lf = gaussian_filter1d(lf, sigma=max(self.config.lf_smoothing, 1))

        return {
            "model": np.tile(lf, (n_traces, 1)),
            "profile": lf,
            "mean": float(np.mean(lf)),
            "std": float(np.std(lf)),
            "n_wells": len(well_values),
            "n_traces": n_traces,
            "n_samples": n_samples,
        }

    def plot_low_frequency_model(self, lf_model: np.ndarray, title: str = "LF Model"):
        import matplotlib.pyplot as plt

        fig, axes = plt.subplots(1, 2, figsize=(12, 4))
        im = axes[0].imshow(np.atleast_2d(lf_model).T, aspect="auto", cmap="viridis")
        axes[0].set(title=title, xlabel="Traço", ylabel="Tempo")
        fig.colorbar(im, ax=axes[0])

        mean_profile = np.mean(np.atleast_2d(lf_model), axis=0)
        axes[1].plot(mean_profile, np.arange(len(mean_profile)))
        axes[1].set(title="Perfil Médio", xlabel="Valor", ylabel="Tempo")
        axes[1].invert_yaxis()

        fig.tight_layout()
        return fig
