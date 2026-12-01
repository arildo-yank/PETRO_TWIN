"""
Demonstração completa do Phoenix Inversion Engine.

Executar da raiz do projeto:
    python -m phoenix_inversion.examples.demo
"""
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


def demo_acoustic_inversion():
    print("=" * 50)
    print("DEMONSTRAÇÃO: INVERSÃO ACÚSTICA BAYESIANA")
    print("=" * 50)

    config = PhoenixInversionConfig(n_samples=500, wavelet_freq=25,
                                    sigma_e=0.1, sigma_m_acoustic=0.2,
                                    correlation_length=50)
    earth = synthetic.layered_earth(config.n_samples)
    wavelet = PhoenixWaveletEngine(config).create_wavelet("ricker")
    seismic = synthetic.acoustic_seismogram(earth["impedance"], wavelet, noise=0.05)

    inverter = PhoenixAcousticInversion(config)
    lf = synthetic.low_frequency_from_truth(earth["impedance"])
    result = inverter.invert(seismic, wavelet, lf)

    corr = np.corrcoef(earth["impedance"], result["impedance"])[0, 1]
    print(f"  Dispositivo: {result['quality']['device']}")
    print(f"  Tempo: {result['quality']['time']:.3f}s")
    print(f"  Correlação com a verdade: {corr:.3f}")
    return result


def demo_elastic_inversion():
    print("\n" + "=" * 50)
    print("DEMONSTRAÇÃO: INVERSÃO ELÁSTICA BAYESIANA (AVO)")
    print("=" * 50)

    config = PhoenixInversionConfig(n_samples=400, angles=[0, 15, 30])
    earth = synthetic.layered_earth(config.n_samples, seed=11)
    wavelet = PhoenixWaveletEngine(config).create_wavelet("ricker")
    gathers = synthetic.elastic_seismograms(earth["Vp"], earth["Vs"], earth["rho"],
                                            wavelet, config.angles, noise=0.05)

    inverter = PhoenixElasticInversion(config)
    result = inverter.invert_elastic(
        gathers, config.angles,
        synthetic.low_frequency_from_truth(earth["Vp"]),
        synthetic.low_frequency_from_truth(earth["Vs"]),
        synthetic.low_frequency_from_truth(earth["rho"]),
        wavelet=wavelet,
    )

    for prop in ("Vp", "Vs", "rho"):
        c = np.corrcoef(earth[prop], result[prop])[0, 1]
        print(f"  Correlação {prop}: {c:.3f}")
    print(f"  Tempo: {result['quality']['time']:.3f}s · dispositivo {result['quality']['device']}")
    return result, earth


def demo_facies_classification(elastic_result=None, earth=None):
    print("\n" + "=" * 50)
    print("DEMONSTRAÇÃO: CLASSIFICAÇÃO BAYESIANA DE FÁCIES")
    print("=" * 50)

    config = PhoenixInversionConfig()
    classifier = PhoenixFaciesClassification(config)

    if elastic_result is None:
        earth = synthetic.layered_earth(500, seed=11)
        Vp, Vs, rho = earth["Vp"], earth["Vs"], earth["rho"]
    else:
        Vp, Vs, rho = elastic_result["Vp"], elastic_result["Vs"], elastic_result["rho"]

    result = classifier.classify(Vp, Vs, rho)
    accuracy = float(np.mean(np.asarray(result["facies"]) == earth["facies"]))
    print(f"  Acurácia vs. modelo verdadeiro: {accuracy * 100:.1f}%")
    print(f"  Confiança média: {result['confidence'].mean():.2f}")
    return result


if __name__ == "__main__":
    demo_acoustic_inversion()
    elastic, earth = demo_elastic_inversion()
    demo_facies_classification(elastic, earth)
    print("\n" + "=" * 50)
    print("DEMONSTRAÇÃO CONCLUÍDA!")
    print("=" * 50)
