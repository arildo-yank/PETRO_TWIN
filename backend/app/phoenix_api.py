"""
REST API for the PHOENIX INVERSION ENGINE — Bayesian seismic inversion
(Buland & Omre, 2003) exposed to the Control Room.

Runs parametrizable synthetic demonstrations; the returned arrays are
plotted in the frontend "Phoenix Inversion" tab.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from fastapi import APIRouter
from pydantic import BaseModel, Field

# phoenix_inversion mora na raiz do projeto (um nível acima de backend/)
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from phoenix_inversion.src import (  # noqa: E402
    PhoenixAcousticInversion,
    PhoenixElasticInversion,
    PhoenixFaciesClassification,
    PhoenixInversionConfig,
    PhoenixWaveletEngine,
    synthetic,
)

router = APIRouter(prefix="/api/phoenix", tags=["phoenix"])


class AcousticReq(BaseModel):
    n_samples: int = Field(400, ge=100, le=1000)
    wavelet_freq: float = Field(25.0, ge=5, le=80)
    wavelet_type: str = "ricker"
    noise: float = Field(0.05, ge=0.0, le=0.5)
    sigma_e: float = Field(0.1, gt=0, le=1)
    sigma_m: float = Field(0.2, gt=0, le=1)
    correlation_length: float = Field(50.0, ge=1, le=200)
    seed: int = 42


class ElasticReq(BaseModel):
    n_samples: int = Field(300, ge=100, le=600)
    wavelet_freq: float = Field(25.0, ge=5, le=80)
    noise: float = Field(0.05, ge=0.0, le=0.5)
    sigma_e: float = Field(0.1, gt=0, le=1)
    angles: list[float] = Field(default_factory=lambda: [0.0, 15.0, 30.0])
    seed: int = 11
    classify_facies: bool = True


def _lst(a) -> list:
    return np.asarray(a, dtype=float).round(4).tolist()


def _build_earth(n: int, seed: int):
    """Build the earth the inversion will invert. If a formation dataset is
    loaded (AI Memory CSV), derive Vp/Vs/ρ from it via rock physics so the
    inversion is FAITHFUL TO THE SPREADSHEET; otherwise fall back to a synthetic
    layered earth. Returns (earth, source_dict)."""
    try:
        from .ml import campos_geo
        forms = campos_geo._active_formations()
        if forms:
            earth = synthetic.earth_from_formations(forms, n, seed=seed)
            src = {
                "earth_source": "loaded_dataset" if campos_geo.has_uploaded() else "campos_default",
                "n_layers": len(forms),
                "dataset": "Uploaded future-well pack" if campos_geo.has_uploaded()
                           else "Campos synthetic future-well pack",
            }
            return earth, src
    except Exception:
        pass
    return synthetic.layered_earth(n, seed=seed), {"earth_source": "synthetic", "n_layers": 12, "dataset": None}


@router.post("/acoustic")
def acoustic_demo(req: AcousticReq):
    config = PhoenixInversionConfig(
        n_samples=req.n_samples, wavelet_freq=req.wavelet_freq,
        wavelet_type=req.wavelet_type, sigma_e=req.sigma_e,
        sigma_m_acoustic=req.sigma_m, correlation_length=req.correlation_length,
    )
    earth, earth_src = _build_earth(config.n_samples, req.seed)
    wavelet = PhoenixWaveletEngine(config).create_wavelet()
    seismic = synthetic.acoustic_seismogram(earth["impedance"], wavelet,
                                            noise=req.noise, seed=req.seed)

    inverter = PhoenixAcousticInversion(config)
    lf = synthetic.low_frequency_from_truth(earth["impedance"])
    result = inverter.invert(seismic, wavelet, lf)
    qc = inverter.compare_with_well(result["impedance"], earth["impedance"])

    t_axis = (np.arange(config.n_samples) * config.dt).round(4).tolist()
    return {
        "t": t_axis,
        "seismic": _lst(seismic),
        "synthetic": _lst(result["synthetic"]),
        "impedance_true": _lst(earth["impedance"]),
        "impedance_inverted": _lst(result["impedance"]),
        "impedance_p10": _lst(result["impedance_p10"]),
        "impedance_p90": _lst(result["impedance_p90"]),
        "low_freq_model": _lst(lf),
        "wavelet": _lst(wavelet),
        "earth_source": earth_src,
        "quality": {**result["quality"], "correlation": qc["correlation"],
                    "rmse": qc["rmse"], "nrmse": qc["nrmse"]},
    }


@router.post("/elastic")
def elastic_demo(req: ElasticReq):
    config = PhoenixInversionConfig(
        n_samples=req.n_samples, wavelet_freq=req.wavelet_freq,
        sigma_e=req.sigma_e, angles=list(req.angles),
    )
    earth, earth_src = _build_earth(config.n_samples, req.seed)
    wavelet = PhoenixWaveletEngine(config).create_wavelet()
    gathers = synthetic.elastic_seismograms(earth["Vp"], earth["Vs"], earth["rho"],
                                            wavelet, config.angles,
                                            noise=req.noise, seed=req.seed)

    inverter = PhoenixElasticInversion(config)
    result = inverter.invert_elastic(
        gathers, config.angles,
        synthetic.low_frequency_from_truth(earth["Vp"]),
        synthetic.low_frequency_from_truth(earth["Vs"]),
        synthetic.low_frequency_from_truth(earth["rho"]),
        wavelet=wavelet,
    )

    corr = {p: float(np.corrcoef(earth[p], result[p])[0, 1]) for p in ("Vp", "Vs", "rho")}

    payload = {
        "t": (np.arange(config.n_samples) * config.dt).round(4).tolist(),
        "angles": list(config.angles),
        "gathers": [_lst(g) for g in gathers],
        "synthetic_angles": [_lst(g) for g in result["synthetic_angles"]],
        "Vp_true": _lst(earth["Vp"]), "Vp": _lst(result["Vp"]),
        "Vs_true": _lst(earth["Vs"]), "Vs": _lst(result["Vs"]),
        "rho_true": _lst(earth["rho"]), "rho": _lst(result["rho"]),
        "Vp_Vs_ratio": _lst(result["Vp_Vs_ratio"]),
        "acoustic_impedance": _lst(result["acoustic_impedance"]),
        "earth_source": earth_src,
        "quality": {**result["quality"], "correlations": corr},
    }

    if req.classify_facies:
        classifier = PhoenixFaciesClassification(config)
        fc = classifier.classify(result["Vp"], result["Vs"], result["rho"])
        accuracy = float(np.mean(np.asarray(fc["facies"]) == earth["facies"]))
        payload["facies"] = {
            "names": fc["facies_names"],
            "predicted_idx": fc["facies_idx"].tolist(),
            "true_idx": [fc["facies_names"].index(f) if f in fc["facies_names"] else -1
                         for f in earth["facies"]],
            "posterior": np.asarray(fc["posterior"]).round(4).tolist(),
            "confidence": _lst(fc["confidence"]),
            "accuracy": accuracy,
        }

    return payload


@router.get("/info")
def phoenix_info():
    config = PhoenixInversionConfig()
    return {
        "engine": "PHOENIX INVERSION ENGINE",
        "version": "1.0.0",
        "method": "Bayesian linearized inversion (Buland & Omre, 2003)",
        "device": config.device,
        "has_torch": config.has_torch,
        "capabilities": [
            "acoustic_inversion", "elastic_inversion_avo",
            "facies_classification", "wavelet_estimation",
            "low_frequency_modeling", "qc_tools",
        ],
    }
