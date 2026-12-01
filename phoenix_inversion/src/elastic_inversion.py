"""
Inversão elástica Bayesiana com AVO (Buland & Omre, 2003).

Modelo direto por ângulo (Aki-Richards linearizado em Δln):
R(θ) = ½(1+tan²θ)·Δln Vp − 4γ²sin²θ·Δln Vs + ½(1−4γ²sin²θ)·Δln ρ
"""
from __future__ import annotations

import time
from typing import Dict, List

import numpy as np

from .linalg_backend import solve_spd
from .operators import elastic_forward_operator, exponential_covariance


class PhoenixElasticInversion:
    """Inversão elástica Bayesiana — estima Vp, Vs e ρ com incerteza."""

    # correlações a priori típicas entre propriedades
    RHO_VP_VS = 0.7
    RHO_VP_RHO = 0.5
    RHO_VS_RHO = 0.4

    def __init__(self, config):
        self.config = config
        self.prior_mean: np.ndarray | None = None
        self.prior_cov: np.ndarray | None = None

    # ---- priori ------------------------------------------------------------
    def build_elastic_prior_covariance(self, n: int) -> np.ndarray:
        c = self.config
        R = exponential_covariance(n, 1.0, c.correlation_length)  # correlação unitária
        s = (c.sigma_m_Vp, c.sigma_m_Vs, c.sigma_m_rho)
        rho = np.array([
            [1.0, self.RHO_VP_VS, self.RHO_VP_RHO],
            [self.RHO_VP_VS, 1.0, self.RHO_VS_RHO],
            [self.RHO_VP_RHO, self.RHO_VS_RHO, 1.0],
        ])
        Sigma = np.zeros((3 * n, 3 * n))
        for a in range(3):
            for b in range(3):
                Sigma[a * n:(a + 1) * n, b * n:(b + 1) * n] = s[a] * s[b] * rho[a, b] * R
        return Sigma

    def set_elastic_prior(self, lf_Vp: np.ndarray, lf_Vs: np.ndarray,
                          lf_rho: np.ndarray) -> None:
        self.prior_mean = np.concatenate([
            np.log(np.asarray(lf_Vp, dtype=float)),
            np.log(np.asarray(lf_Vs, dtype=float)),
            np.log(np.asarray(lf_rho, dtype=float)),
        ])
        self.prior_cov = self.build_elastic_prior_covariance(len(lf_Vp))

    # ---- inversão ------------------------------------------------------------
    def invert_elastic(self, seismic_angles: List[np.ndarray], angles: List[float],
                       lf_Vp: np.ndarray, lf_Vs: np.ndarray, lf_rho: np.ndarray,
                       wavelet: np.ndarray | None = None) -> Dict:
        t0 = time.time()
        n = len(seismic_angles[0])
        n_angles = len(angles)

        if wavelet is None:
            from .wavelet_engine import PhoenixWaveletEngine
            wavelet = PhoenixWaveletEngine(self.config).create_wavelet()

        d = np.concatenate([np.asarray(s, dtype=float) for s in seismic_angles])
        self.set_elastic_prior(lf_Vp, lf_Vs, lf_rho)

        G = elastic_forward_operator(wavelet, np.radians(angles), n)
        Sigma_m = self.prior_cov
        # sigma_e é fração do RMS dos dados (nível de ruído relativo)
        sigma_e = self.config.sigma_e * max(float(np.std(d)), 1e-12)

        G_Sigma_m = G @ Sigma_m                                   # (n_ang·n × 3n)
        S = G_Sigma_m @ G.T + sigma_e ** 2 * np.eye(n * n_angles)

        residual = d - G @ self.prior_mean
        rhs = np.column_stack([residual, G_Sigma_m])
        X = solve_spd(S, rhs, self.config.device)
        mu_post = self.prior_mean + G_Sigma_m.T @ X[:, 0]
        Sigma_post = Sigma_m - G_Sigma_m.T @ X[:, 1:]

        Vp = np.exp(mu_post[:n])
        Vs = np.exp(mu_post[n:2 * n])
        rho = np.exp(mu_post[2 * n:])
        p_std = np.sqrt(np.clip(np.diag(Sigma_post), 0, None))

        synthetic = G @ mu_post

        return {
            "Vp": Vp,
            "Vs": Vs,
            "rho": rho,
            "Vp_std_rel": p_std[:n],
            "Vs_std_rel": p_std[n:2 * n],
            "rho_std_rel": p_std[2 * n:],
            "Vp_Vs_ratio": Vp / Vs,
            "acoustic_impedance": Vp * rho,
            "elastic_impedance": Vs * rho,
            "mu_post": mu_post,
            "synthetic": synthetic,
            "synthetic_angles": [synthetic[i * n:(i + 1) * n] for i in range(n_angles)],
            "quality": {
                "time": time.time() - t0,
                "device": self.config.device,
                "gpu_used": self.config.device in ("cuda", "mps"),
                "n_samples": n,
                "n_angles": n_angles,
                "angles": list(angles),
                "sigma_e": sigma_e,
                "residual_rms": float(np.sqrt(np.mean((d - synthetic) ** 2))),
            },
        }
