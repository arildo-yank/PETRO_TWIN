"""
Operadores lineares do problema direto (Buland & Omre, 2003).

d = W · R · m + e, onde m é o log das propriedades, R o operador de
refletividade (diferenças) e W a matriz de convolução da wavelet.
"""
from __future__ import annotations

import numpy as np


def convolution_matrix(wavelet: np.ndarray, n: int) -> np.ndarray:
    """Matriz de convolução W (n×n) com a wavelet centrada."""
    W = np.zeros((n, n))
    L = len(wavelet)
    half = L // 2
    for j in range(n):
        lo, hi = max(0, j - half), min(n, j - half + L)
        W[lo:hi, j] = wavelet[lo - (j - half): hi - (j - half)]
    return W


def difference_matrix(n: int) -> np.ndarray:
    """Operador de diferenças D (n×n): (Dm)_i = m_i − m_{i−1}, primeira linha nula."""
    D = np.zeros((n, n))
    idx = np.arange(1, n)
    D[idx, idx] = 1.0
    D[idx, idx - 1] = -1.0
    return D


def exponential_covariance(n: int, sigma: float, corr_length: float) -> np.ndarray:
    """Σ_ij = σ² · exp(−|i−j| / L)"""
    pos = np.arange(n, dtype=float)
    dist = np.abs(pos[:, None] - pos[None, :])
    return sigma ** 2 * np.exp(-dist / max(corr_length, 1e-6))


def acoustic_forward_operator(wavelet: np.ndarray, n: int) -> np.ndarray:
    """G = W · (½ D): sísmica a partir de ln(impedância)."""
    return convolution_matrix(wavelet, n) @ (0.5 * difference_matrix(n))


def aki_richards_coeffs(theta_rad: float, vs_vp: float = 0.5) -> tuple[float, float, float]:
    """Coeficientes de Aki-Richards para (Δln Vp, Δln Vs, Δln ρ)."""
    sin2 = np.sin(theta_rad) ** 2
    tan2 = np.tan(theta_rad) ** 2
    c1 = 0.5 * (1 + tan2)
    c2 = -4.0 * vs_vp ** 2 * sin2
    c3 = 0.5 * (1 - 4.0 * vs_vp ** 2 * sin2)
    return c1, c2, c3


def elastic_forward_operator(wavelet: np.ndarray, angles_rad: np.ndarray,
                             n: int, vs_vp: float = 0.5) -> np.ndarray:
    """
    G ((n_ang·n) × 3n): empilha, por ângulo, W·(c1 D | c2 D | c3 D) sobre
    m = [ln Vp; ln Vs; ln ρ].
    """
    W = convolution_matrix(wavelet, n)
    D = difference_matrix(n)
    WD = W @ D
    blocks = []
    for theta in angles_rad:
        c1, c2, c3 = aki_richards_coeffs(theta, vs_vp)
        blocks.append(np.hstack([c1 * WD, c2 * WD, c3 * WD]))
    return np.vstack(blocks)
