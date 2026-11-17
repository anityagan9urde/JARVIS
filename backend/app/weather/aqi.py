"""Air quality scales and corrections. Pure arithmetic, no network.

Everything is compared as PM2.5 in micrograms per cubic metre. Index values
are for display only, because each country's index is a different curve.
"""
from __future__ import annotations

import math

# (concentration low, concentration high, index low, index high)
INDIA = [(0, 30, 0, 50), (31, 60, 51, 100), (61, 90, 101, 200), (91, 120, 201, 300), (121, 250, 301, 400), (251, 380, 401, 500)]
US = {
    # EPA revised the PM2.5 scale in 2024.
    2024: [(0.0, 9.0, 0, 50), (9.1, 35.4, 51, 100), (35.5, 55.4, 101, 150), (55.5, 125.4, 151, 200), (125.5, 225.4, 201, 300), (225.5, 325.4, 301, 500)],
    # The earlier scale, still used by many services.
    2012: [(0.0, 12.0, 0, 50), (12.1, 35.4, 51, 100), (35.5, 55.4, 101, 150), (55.5, 150.4, 151, 200), (150.5, 250.4, 201, 300), (250.5, 500.4, 301, 500)],
}
BANDS = [(50, "good"), (100, "satisfactory"), (200, "moderate"), (300, "poor"), (400, "very poor"), (500, "severe")]


def _number(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"Not a valid reading: {value!r}")
    return float(value)


def _round(value: float) -> int:
    return int(math.floor(value + 0.5))


def _index(concentration: float, table) -> int:
    for low, high, index_low, index_high in table:
        if concentration <= high:
            fraction = max(0.0, concentration - low) / (high - low)
            return _round(index_low + fraction * (index_high - index_low))
    return table[-1][3]


def india_aqi(pm25) -> int:
    """India's national AQI for PM2.5 (CPCB)."""
    return _index(_number(pm25), INDIA)


def us_aqi(pm25, version: int = 2024) -> int:
    """US EPA AQI for PM2.5. EPA truncates the concentration to one decimal first."""
    return _index(math.floor(_number(pm25) * 10) / 10, US[version])


def pm25_from_us_aqi(value, version: int = 2024) -> float:
    """Turn a US AQI value back into a PM2.5 concentration."""
    index = min(_number(value), 500.0)
    for low, high, index_low, index_high in US[version]:
        if index <= index_high:
            fraction = max(0.0, index - index_low) / (index_high - index_low)
            return round(low + fraction * (high - low), 1)
    return US[version][-1][1]


def india_band(value) -> str:
    index = _number(value)
    for ceiling, name in BANDS:
        if index <= ceiling:
            return name
    return BANDS[-1][1]


def dry_pm25(pm25, humidity_percent, kappa: float = 0.62) -> float:
    """Correct a low-cost optical sensor for water the particles have absorbed.

    Optical sensors over-read in humid air because particles swell. This uses the
    hygroscopic growth correction from Crilley et al. (2018), with humidity capped at 95%.
    """
    value = _number(pm25)
    if humidity_percent is None:
        return value
    humidity = min(max(float(humidity_percent), 0.0), 95.0) / 100
    if humidity <= 0:
        return value
    return value / (1 + (kappa / 1.65) / (1 / humidity - 1))
