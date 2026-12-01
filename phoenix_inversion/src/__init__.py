"""PHOENIX INVERSION ENGINE — inversão sísmica Bayesiana (Buland & Omre, 2003)."""
from .config import PhoenixInversionConfig
from .wavelet_engine import PhoenixWaveletEngine
from .low_frequency_model import LowFrequencyModel
from .acoustic_inversion import PhoenixAcousticInversion
from .elastic_inversion import PhoenixElasticInversion
from .facies_classification import PhoenixFaciesClassification
from .qc_tools import PhoenixQC
from . import synthetic

__all__ = [
    "PhoenixInversionConfig",
    "PhoenixWaveletEngine",
    "LowFrequencyModel",
    "PhoenixAcousticInversion",
    "PhoenixElasticInversion",
    "PhoenixFaciesClassification",
    "PhoenixQC",
    "synthetic",
]

__version__ = "1.0.0"
