"""
Camada de álgebra linear: NumPy sempre disponível, torch (CUDA/MPS) quando
instalado. A inversão Bayesiana reduz-se a resolver sistemas densos — é aqui
que a GPU rende os 10–20x citados em Buland & Omre para volumes grandes.
"""
from __future__ import annotations

import numpy as np

try:
    import torch
    _HAS_TORCH = True
except ImportError:  # pragma: no cover
    torch = None
    _HAS_TORCH = False


def solve_spd(S: np.ndarray, B: np.ndarray, device: str = "cpu") -> np.ndarray:
    """
    Resolve S X = B para S simétrica positiva-definida (Cholesky com
    fallback para pseudo-inversa). Usa torch no dispositivo pedido quando
    disponível; caso contrário NumPy.
    """
    if _HAS_TORCH and device in ("cuda", "mps"):
        tS = torch.as_tensor(S, dtype=torch.float32, device=device)
        tB = torch.as_tensor(B, dtype=torch.float32, device=device)
        try:
            L = torch.linalg.cholesky(tS)
            X = torch.cholesky_solve(tB, L)
        except Exception:
            X = torch.linalg.lstsq(tS, tB).solution
        return X.cpu().numpy().astype(np.float64)

    try:
        from scipy.linalg import cho_factor, cho_solve

        c, low = cho_factor(S, check_finite=False)
        return cho_solve((c, low), B, check_finite=False)
    except Exception:
        return np.linalg.lstsq(S, B, rcond=None)[0]
