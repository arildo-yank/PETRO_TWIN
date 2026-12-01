"""Testes do Phoenix Inversion Engine — executar com pytest da raiz do projeto."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from phoenix_inversion.src import (
    PhoenixAcousticInversion,
    PhoenixElasticInversion,
    PhoenixFaciesClassification,
    PhoenixInversionConfig,
    PhoenixWaveletEngine,
    synthetic,
)


def _config(**kw):
    return PhoenixInversionConfig(n_samples=kw.pop("n_samples", 300), use_gpu=False, **kw)


def test_ricker_wavelet_normalized():
    config = _config()
    w = PhoenixWaveletEngine(config).create_ricker(25, config.dt, 101)
    assert len(w) == 101
    assert np.isclose(np.max(np.abs(w)), 1.0)
    assert np.argmax(w) == 50  # pico no centro


def test_acoustic_inversion_recovers_impedance():
    config = _config(sigma_e=0.05)
    earth = synthetic.layered_earth(config.n_samples)
    w = PhoenixWaveletEngine(config).create_wavelet("ricker")
    seismic = synthetic.acoustic_seismogram(earth["impedance"], w, noise=0.03)

    result = PhoenixAcousticInversion(config).invert(
        seismic, w, synthetic.low_frequency_from_truth(earth["impedance"])
    )
    corr = np.corrcoef(earth["impedance"], result["impedance"])[0, 1]
    assert corr > 0.85, f"correlação baixa: {corr:.3f}"
    assert np.all(result["impedance_p90"] >= result["impedance_p10"])


def test_elastic_inversion_recovers_properties():
    config = _config(n_samples=250, angles=[0, 15, 30], sigma_e=0.05)
    earth = synthetic.layered_earth(config.n_samples, seed=3)
    w = PhoenixWaveletEngine(config).create_wavelet("ricker")
    gathers = synthetic.elastic_seismograms(
        earth["Vp"], earth["Vs"], earth["rho"], w, config.angles, noise=0.03
    )
    result = PhoenixElasticInversion(config).invert_elastic(
        gathers, config.angles,
        synthetic.low_frequency_from_truth(earth["Vp"]),
        synthetic.low_frequency_from_truth(earth["Vs"]),
        synthetic.low_frequency_from_truth(earth["rho"]),
        wavelet=w,
    )
    assert np.corrcoef(earth["Vp"], result["Vp"])[0, 1] > 0.7
    assert np.corrcoef(earth["Vs"], result["Vs"])[0, 1] > 0.5


def test_facies_classification_accuracy():
    config = _config()
    earth = synthetic.layered_earth(500, seed=5)
    result = PhoenixFaciesClassification(config).classify(
        earth["Vp"], earth["Vs"], earth["rho"]
    )
    accuracy = np.mean(np.asarray(result["facies"]) == earth["facies"])
    assert accuracy > 0.8, f"acurácia baixa: {accuracy:.2f}"
    assert np.allclose(result["posterior"].sum(axis=1), 1.0)


def test_wavelet_estimation_returns_shape():
    config = _config()
    engine = PhoenixWaveletEngine(config)
    earth = synthetic.layered_earth(config.n_samples)
    w = engine.create_wavelet()
    seismic = np.stack([
        synthetic.acoustic_seismogram(earth["impedance"], w, noise=0.05, seed=i)
        for i in range(5)
    ])
    est = engine.estimate_from_seismic(seismic, {"impedance": earth["impedance"]})
    assert len(est["wavelet"]) == config.wavelet_length
    assert est["n_traces_used"] == 5
