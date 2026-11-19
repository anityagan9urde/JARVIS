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
TRACK_BPM = 12.0       # a candidate this close to the last good rate is preferred...
TRACK_SHARE = 0.6      # ...if it is at least this strong next to the best one
AGREE_BPM = 6.0


@dataclass(frozen=True)
class Pulse:
    bpm: float
    quality: float  # share of in-band power near the peak, 0 to 1


def estimate(samples: list[tuple[float, float, float, float]], previous: float | None = None) -> Pulse | None:
    """samples: (time in seconds, red, green, blue). Returns None when there is too little to go on.

    A heartbeat leaves a second harmonic, so each candidate is scored by its own power plus its double's,
    capped so a slower rhythm cannot win just by sitting under the real one. With `previous`, a candidate
    near the last good rate is kept unless something much stronger appears.
    """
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
    padded = max(len(signal) * 4, 4096)
    spectrum = np.abs(np.fft.rfft(signal * np.hanning(len(signal)), n=padded)) ** 2
    frequencies = np.fft.rfftfreq(padded, 1.0 / RATE)
    band = (frequencies >= LOW_HZ) & (frequencies <= HIGH_HZ)
    total = spectrum[band].sum()
    if not np.any(band) or total <= 0:
        return None

    def power(hz: float) -> float:
        return float(spectrum[np.abs(frequencies - hz) <= 0.1].sum())

    peaks = [index for index in np.where(band)[0]
             if 0 < index < len(spectrum) - 1 and spectrum[index] >= spectrum[index - 1] and spectrum[index] >= spectrum[index + 1]]
    if not peaks:
        return None
    scored = []
    for index in peaks:
        hz = float(frequencies[index])
        own = power(hz)
        scored.append((own + min(power(2 * hz), own), hz))
    scored.sort(reverse=True)
    best_score, best_hz = scored[0]
    if previous is not None:
        close = [(score, hz) for score, hz in scored if abs(hz * 60 - previous) <= TRACK_BPM and score >= TRACK_SHARE * best_score]
        if close:
            best_score, best_hz = close[0]
    quality = min(1.0, best_score / total)
    return Pulse(bpm=float(best_hz * 60.0), quality=round(quality, 3))


def consensus(samples: list[tuple[float, float, float, float]], window_s: float = MIN_SECONDS + 2.0, step_s: float = 2.0) -> Pulse | None:
    """A close reading: estimates over sliding windows, kept only if most of them agree.

    The quality is the share of windows that agree with the answer, so a scattered reading scores low.
    """
    if len(samples) < 2:
        return None
    ordered = sorted(samples)
    start, end = ordered[0][0], ordered[-1][0]
    estimates = []
    previous = None
    moment = start
    while moment + window_s <= end + 1e-6:
        part = [sample for sample in ordered if moment <= sample[0] < moment + window_s]
        reading = estimate(part, previous)
        if reading is not None:
            estimates.append(reading.bpm)
            previous = reading.bpm
        moment += step_s
    if len(estimates) < 3:
        return None
    middle = float(np.median(estimates))
    agreeing = [bpm for bpm in estimates if abs(bpm - middle) <= AGREE_BPM]
    return Pulse(bpm=float(np.median(agreeing)), quality=round(len(agreeing) / len(estimates), 3))
