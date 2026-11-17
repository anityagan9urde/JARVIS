"""Pulse from face video with the POS method (Wang et al., 2017, "Algorithmic Principles of Remote PPG").

Input is the mean red, green and blue of facial skin per frame. Plain NumPy: no model weights, no GPU.
Experimental. Accuracy drops with movement, dim or flickering light and webcam compression.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

RATE = 30.0                 # resample to this many samples per second
MIN_SECONDS = 15.0
MIN_FPS = 12.0
LOW_HZ, HIGH_HZ = 0.7, 3.0  # 42 to 180 beats per minute
WINDOW_S = 1.6
MIN_QUALITY = 0.35


@dataclass(frozen=True)
class Pulse:
    bpm: float
    quality: float  # share of in-band power near the peak, 0 to 1


def estimate(samples: list[tuple[float, float, float, float]]) -> Pulse | None:
    """samples: (time in seconds, red, green, blue). Returns None when there is too little to go on."""
    if len(samples) < 2:
        return None
    data = np.asarray(sorted(samples), dtype=float)
    times = data[:, 0]
    span = times[-1] - times[0]
    if span < MIN_SECONDS or (len(data) - 1) / span < MIN_FPS:
        return None
    grid = np.arange(times[0], times[-1], 1.0 / RATE)
    rgb = np.stack([np.interp(grid, times, data[:, channel]) for channel in (1, 2, 3)], axis=1)
    if np.any(rgb.mean(axis=0) <= 0):
        return None

    # POS: project the normalised colour onto a plane orthogonal to skin tone, over sliding windows.
    length = int(WINDOW_S * RATE)
    projection = np.array([[0.0, 1.0, -1.0], [-2.0, 1.0, 1.0]])
    signal = np.zeros(len(rgb))
    for start in range(0, len(rgb) - length + 1):
        window = rgb[start:start + length]
        normal = window / window.mean(axis=0)
        s = normal @ projection.T
        spread = s[:, 1].std()
        h = s[:, 0] + (s[:, 0].std() / spread if spread > 1e-9 else 0.0) * s[:, 1]
        signal[start:start + length] += h - h.mean()

    signal = signal - signal.mean()
    if not np.any(signal):
        return None
    padded = len(signal) * 4
    spectrum = np.abs(np.fft.rfft(signal * np.hanning(len(signal)), n=padded)) ** 2
    frequencies = np.fft.rfftfreq(padded, 1.0 / RATE)
    band = (frequencies >= LOW_HZ) & (frequencies <= HIGH_HZ)
    if not np.any(band) or spectrum[band].sum() <= 0:
        return None
    in_band = spectrum[band]
    band_frequencies = frequencies[band]
    peak = int(np.argmax(in_band))
    peak_hz = band_frequencies[peak]
    near = np.abs(band_frequencies - peak_hz) <= 0.1  # the peak and its first neighbours
    harmonic = np.abs(band_frequencies - 2 * peak_hz) <= 0.1
    quality = float((in_band[near].sum() + in_band[harmonic].sum()) / in_band.sum())
    return Pulse(bpm=float(peak_hz * 60.0), quality=round(min(1.0, quality), 3))
