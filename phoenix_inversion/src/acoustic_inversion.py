"""
Inversão acústica Bayesiana linearizada (Buland & Omre, 2003).

μ_post = μ_m + Σ_m Gᵀ (G Σ_m Gᵀ + Σ_e)⁻¹ (d − G μ_m)
Σ_post = Σ_m − Σ_m Gᵀ (G Σ_m Gᵀ + Σ_e)⁻¹ G Σ_m
"""
from __future__ import annotations

import time
from typing import Dict

import numpy as np

from .linalg_backend import solve_spd
from .operators import acoustic_forward_operator, exponential_covariance


class PhoenixAcousticInversion:
    """Inversão acústica Bayesiana — estima ln(impedância) e sua incerteza."""

    def __init__(self, config):
        self.config = config
        self.prior_mean: np.ndarray | None = None
        self.prior_cov: np.ndarray | None = None
        self.lf_model: np.ndarray | None = None

    # ---- priori ------------------------------------------------------------
    def set_prior(self, low_freq_model: np.ndarray) -> None:
        n = len(low_freq_model)
        self.prior_mean = np.log(np.asarray(low_freq_model, dtype=float))
        self.prior_cov = exponential_covariance(
            n, self.config.sigma_m_acoustic, self.config.correlation_length
        )
        self.lf_model = np.asarray(low_freq_model, dtype=float)

    # ---- inversão de um traço -----------------------------------------------
    def invert(self, seismic_data: np.ndarray, wavelet: np.ndarray,
               low_freq_model: np.ndarray) -> Dict:
        t0 = time.time()
        d = np.asarray(seismic_data, dtype=float)
        n = len(d)

        self.set_prior(low_freq_model)
        G = acoustic_forward_operator(wavelet, n)

        Sigma_m = self.prior_cov
        # sigma_e é fração do RMS dos dados (nível de ruído relativo)
        sigma_e = self.config.sigma_e * max(float(np.std(d)), 1e-12)

        G_Sigma_m = G @ Sigma_m                       # (n×n)
        S = G_Sigma_m @ G.T + sigma_e ** 2 * np.eye(n)

        residual = d - G @ self.prior_mean
        # K = Σ_m Gᵀ S⁻¹  →  resolve S X = [residual | G Σ_m] de uma vez
        rhs = np.column_stack([residual, G_Sigma_m])
        X = solve_spd(S, rhs, self.config.device)
        mu_post = self.prior_mean + G_Sigma_m.T @ X[:, 0]
        Sigma_post = Sigma_m - G_Sigma_m.T @ X[:, 1:]

        impedance = np.exp(mu_post)
        p_std = np.sqrt(np.clip(np.diag(Sigma_post), 0, None))
        impedance_p10 = np.exp(mu_post - 1.2816 * p_std)
        impedance_p90 = np.exp(mu_post + 1.2816 * p_std)

        reflectivity = np.zeros(n)
        reflectivity[1:] = (impedance[1:] - impedance[:-1]) / (impedance[1:] + impedance[:-1])
        synthetic = G @ mu_post

        return {
            "impedance": impedance,
            "impedance_p10": impedance_p10,
            "impedance_p90": impedance_p90,
            "reflectivity": reflectivity,
            "synthetic": synthetic,
            "mu_post": mu_post,
            "posterior_std": p_std,
            "quality": {
                "time": time.time() - t0,
                "device": self.config.device,
                "gpu_used": self.config.device in ("cuda", "mps"),
                "n_samples": n,
                "sigma_e": sigma_e,
                "sigma_m": self.config.sigma_m_acoustic,
                "correlation_length": self.config.correlation_length,
                "residual_rms": float(np.sqrt(np.mean((d - synthetic) ** 2))),
            },
        }

    # ---- inversão de seção ----------------------------------------------------
    def invert_section(self, seismic_section: np.ndarray, wavelet: np.ndarray,
                       low_freq_model: np.ndarray) -> Dict:
        seismic_section = np.atleast_2d(seismic_section)
        low_freq_model = np.atleast_2d(low_freq_model)
        results = [
            self.invert(seismic_section[i], wavelet, low_freq_model[i])
            for i in range(seismic_section.shape[0])
        ]
        return {
            "impedance": np.array([r["impedance"] for r in results]),
            "reflectivity": np.array([r["reflectivity"] for r in results]),
            "synthetic": np.array([r["synthetic"] for r in results]),
            "individual_results": results,
            "quality": {
                "n_traces": len(results),
                "n_samples": len(results[0]["impedance"]),
                "avg_time": float(np.mean([r["quality"]["time"] for r in results])),
            },
        }

    # ---- QC ---------------------------------------------------------------------
    def compare_with_well(self, inversion_result: np.ndarray, well_log: np.ndarray) -> Dict:
        n, m = len(inversion_result), len(well_log)
        well = (np.interp(np.linspace(0, 1, n), np.linspace(0, 1, m), well_log)
                if n != m else np.asarray(well_log, dtype=float))
        corr = float(np.corrcoef(inversion_result, well)[0, 1])
        rmse = float(np.sqrt(np.mean((inversion_result - well) ** 2)))
        rng = float(np.ptp(well)) or 1.0
        return {
            "correlation": corr,
            "rmse": rmse,
            "nrmse": rmse / rng,
            "well_interp": well,
            "inversion_interp": inversion_result,
        }
