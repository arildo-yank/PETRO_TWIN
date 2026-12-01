"""
Módulo de estimativa e criação de wavelets — Ricker, Ormsby, passa-banda e
estimativa multi-traço/multi-poço com análise de fase e energia.
"""
from __future__ import annotations

from typing import Dict

import numpy as np


class PhoenixWaveletEngine:
    """Engine para gerenciamento de wavelets"""

    def __init__(self, config):
        self.config = config

    # ---- criação -----------------------------------------------------------
    def create_ricker(self, freq: float, dt: float, length: int | None = None) -> np.ndarray:
        """w(t) = (1 - 2π²f²t²) · exp(-π²f²t²)"""
        length = length or self.config.wavelet_length
        t = (np.arange(length) - length // 2) * dt
        w = (1 - 2 * (np.pi * freq * t) ** 2) * np.exp(-((np.pi * freq * t) ** 2))
        return w / np.max(np.abs(w))

    def create_ormsby(self, f1: float, f2: float, f3: float, f4: float,
                      dt: float, length: int | None = None) -> np.ndarray:
        """Wavelet Ormsby trapezoidal (f1 < f2 < f3 < f4)."""
        length = length or self.config.wavelet_length
        t = (np.arange(length) - length // 2) * dt

        def _s(f):  # π f² sinc²(f t)
            return np.pi * f ** 2 * np.sinc(f * t) ** 2

        w = (_s(f4) - _s(f3)) / (f4 - f3) - (_s(f2) - _s(f1)) / (f2 - f1)
        return w / np.max(np.abs(w))

    def create_bandpass(self, freq_low: float, freq_high: float,
                        dt: float, length: int | None = None) -> np.ndarray:
        length = length or self.config.wavelet_length
        t = (np.arange(length) - length // 2) * dt
        fc = 0.5 * (freq_low + freq_high)
        bw = freq_high - freq_low
        w = np.sinc(2 * fc * t) * np.exp(-((bw * t) ** 2))
        return w / np.max(np.abs(w))

    def create_wavelet(self, wavelet_type: str | None = None, **kwargs) -> np.ndarray:
        wavelet_type = wavelet_type or self.config.wavelet_type
        dt, length, freq = self.config.dt, self.config.wavelet_length, self.config.wavelet_freq

        if wavelet_type == "ricker":
            w = self.create_ricker(kwargs.get("freq", freq), dt, length)
        elif wavelet_type == "ormsby":
            w = self.create_ormsby(kwargs.get("f1", 5), kwargs.get("f2", 10),
                                   kwargs.get("f3", 40), kwargs.get("f4", 50), dt, length)
        elif wavelet_type == "bandpass":
            w = self.create_bandpass(kwargs.get("freq_low", 10),
                                     kwargs.get("freq_high", 40), dt, length)
        elif wavelet_type == "custom":
            w = np.asarray(kwargs.get("wavelet", np.zeros(length)), dtype=float)
        else:
            raise ValueError(f"Tipo de wavelet desconhecido: {wavelet_type}")

        phase = self.config.wavelet_phase
        if phase:
            w = self._rotate_phase(w, phase)
        return w

    @staticmethod
    def _rotate_phase(w: np.ndarray, phase_deg: float) -> np.ndarray:
        """Rotação de fase constante via transformada de Hilbert."""
        from scipy.signal import hilbert

        analytic = hilbert(w)
        rad = np.radians(phase_deg)
        out = np.real(analytic) * np.cos(rad) - np.imag(analytic) * np.sin(rad)
        return out / np.max(np.abs(out))

    # ---- estimativa a partir de sísmica + poços -----------------------------
    def estimate_from_seismic(self, seismic_data: np.ndarray, well_logs: Dict) -> Dict:
        """
        Estimativa multi-traço, multi-poço: correlação cruzada entre cada traço
        e o sintético do poço, média das wavelets candidatas ponderada pela
        correlação, seguida de análise de fase e energia.
        """
        seismic_data = np.atleast_2d(seismic_data)
        n_traces = min(len(seismic_data), 20)
        n_samples = seismic_data.shape[1]
        wl = self.config.wavelet_length

        candidates, correlations = [], []
        synthetic = self._create_synthetic_from_well(well_logs, n_samples)

        for i in range(n_traces):
            trace = seismic_data[i]
            cc = np.correlate(trace, synthetic, mode="full")
            lag = int(np.argmax(np.abs(cc))) - (n_samples - 1)

            center = n_samples // 2 + lag
            start, end = max(0, center - wl // 2), min(n_samples, center + wl // 2 + 1)
            w = trace[start:end].astype(float)

            if len(w) < wl:
                pad_l = (wl - len(w)) // 2
                w = np.pad(w, (pad_l, wl - len(w) - pad_l))
            w = w[:wl]

            candidates.append(w)
            correlations.append(float(np.max(np.abs(cc))))

        weights = np.asarray(correlations)
        weights = weights / weights.sum() if weights.sum() > 0 else np.full(len(candidates), 1 / len(candidates))
        avg = sum(w * wt for w, wt in zip(candidates, weights))
        peak = np.max(np.abs(avg))
        if peak > 0:
            avg = avg / peak

        fft = np.fft.rfft(avg)
        dominant = int(np.argmax(np.abs(fft)))
        phase = float(np.degrees(np.angle(fft[dominant])))
        energy = float(np.sum(avg ** 2))

        return {
            "wavelet": avg,
            "phase": phase,
            "energy": energy,
            "candidate_wavelets": candidates,
            "correlations": correlations,
            "n_traces_used": n_traces,
        }

    def _create_synthetic_from_well(self, well_logs: Dict, n_samples: int) -> np.ndarray:
        impedance = np.asarray(well_logs.get("impedance", np.full(n_samples, 3000.0)), dtype=float)
        if len(impedance) != n_samples:
            impedance = np.interp(np.linspace(0, 1, n_samples),
                                  np.linspace(0, 1, len(impedance)), impedance)
        refl = np.zeros(n_samples)
        refl[1:] = (impedance[1:] - impedance[:-1]) / (impedance[1:] + impedance[:-1])
        return np.convolve(refl, self.create_wavelet(), mode="same")

    # ---- visualização --------------------------------------------------------
    def plot_wavelet(self, wavelet: np.ndarray, title: str = "Wavelet"):
        import matplotlib.pyplot as plt

        fig, axes = plt.subplots(1, 2, figsize=(12, 4))
        t = (np.arange(len(wavelet)) - len(wavelet) // 2) * self.config.dt * 1000
        axes[0].plot(t, wavelet, lw=2)
        axes[0].set(xlabel="Tempo (ms)", ylabel="Amplitude", title="Domínio do Tempo")
        axes[0].grid(True)

        freq = np.fft.rfftfreq(len(wavelet), self.config.dt)
        axes[1].plot(freq, np.abs(np.fft.rfft(wavelet)), lw=2)
        axes[1].set(xlabel="Frequência (Hz)", ylabel="Amplitude",
                    title="Domínio da Frequência", xlim=(0, 100))
        axes[1].grid(True)

        fig.suptitle(title)
        fig.tight_layout()
        return fig
