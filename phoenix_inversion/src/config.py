"""
Configuração do PHOENIX INVERSION ENGINE.

Inversão sísmica Bayesiana linearizada (Buland & Omre, 2003) com aceleração
opcional por GPU (CUDA em NVIDIA®, MPS em Apple Silicon). Sem torch instalado
o sistema roda integralmente em NumPy.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Dict, List

import numpy as np

try:  # aceleração opcional
    import torch
    _HAS_TORCH = True
except ImportError:  # pragma: no cover
    torch = None
    _HAS_TORCH = False


def detect_device(use_gpu: bool) -> str:
    """Escolhe o melhor dispositivo disponível: cuda > mps > cpu."""
    if use_gpu and _HAS_TORCH:
        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    return "cpu"


@dataclass
class PhoenixInversionConfig:
    """Configuração do sistema de inversão Bayesiana"""

    # Dados sísmicos
    n_traces: int = 100
    n_samples: int = 500
    dt: float = 0.004  # 4 ms
    time_range: List[float] = field(default_factory=lambda: [0.0, 2.0])  # s

    # Wavelet
    wavelet_type: str = "ricker"  # ricker, ormsby, bandpass, custom
    wavelet_freq: float = 25.0  # Hz
    wavelet_length: int = 101
    wavelet_phase: float = 0.0  # graus

    # Modelagem de baixa frequência
    lf_method: str = "proportional"  # proportional, parallel, gaussian
    lf_smoothing: int = 10  # amostras
    lf_vertical_scale: float = 100.0  # metros

    # Priori Bayesiana
    sigma_e: float = 0.1  # nível de ruído relativo ao RMS dos dados
    sigma_m_acoustic: float = 0.3  # desvio de ln(impedância)
    sigma_m_Vp: float = 0.15
    sigma_m_Vs: float = 0.15
    sigma_m_rho: float = 0.10
    correlation_length: float = 10.0  # amostras

    # AVO
    angles: List[float] = field(default_factory=lambda: [0.0, 15.0, 30.0])

    # Fácies
    n_facies: int = 4
    facies_names: List[str] = field(
        default_factory=lambda: ["areia", "argila", "calcario", "sal"]
    )

    # GPU
    use_gpu: bool = True

    # QC
    qc_wells: List[str] = field(default_factory=list)
    qc_threshold: float = 0.8  # correlação mínima aceitável

    # Saída
    output_format: str = "numpy"  # segy, numpy, json
    output_dir: str = "./output"

    def __post_init__(self):
        self.device = detect_device(self.use_gpu)
        self.has_torch = _HAS_TORCH
        self.angles_rad = np.radians(self.angles)
        self.n_angles = len(self.angles)
        self.n_time = int((self.time_range[1] - self.time_range[0]) / self.dt)
        self.n_params_elastic = 3  # Vp, Vs, rho

    # ---- serialização ----------------------------------------------------
    def to_dict(self) -> Dict:
        d = asdict(self)
        d["device"] = self.device
        d["has_torch"] = self.has_torch
        return d

    def save(self, filename: str):
        with open(filename, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load(cls, filename: str) -> "PhoenixInversionConfig":
        with open(filename) as f:
            data = json.load(f)
        fields = cls.__dataclass_fields__.keys()
        return cls(**{k: v for k, v in data.items() if k in fields})
