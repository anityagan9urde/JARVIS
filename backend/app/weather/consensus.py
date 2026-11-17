"""One honest air number from several sources that may disagree.

Readings are grouped by who controls them, so several government stations
count as one voice. The headline is a weighted median of those voices, so one
source far off the rest cannot drag it. A group that departs from the others
is flagged, and the spread is always reported.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median

from . import aqi

WEIGHTS = {"own": 3}
CONTROLLER_WORDS = {"government": "government stations", "model": "the CAMS model", "citizen": "citizen sensors", "own": "your own sensor"}


@dataclass(frozen=True)
class Reading:
    source: str
    label: str
    controller: str
    pm25: float
    at: str
    distance_km: float | None = None
    note: str = ""


def _when(text: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _valid(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _weighted_median(values: list[tuple[float, int]]) -> float:
    expanded = sorted(value for value, weight in values for _ in range(weight))
    return median(expanded)


def combine(readings: list[Reading], now: datetime, stale_after_hours: float = 3) -> dict:
    cutoff = now - timedelta(hours=stale_after_hours)
    used: list[Reading] = []
    stale: list[dict] = []
    for reading in readings:
        moment = _when(reading.at)
        if moment is None or not _valid(reading.pm25):
            continue
        if moment < cutoff:
            stale.append({"source": reading.source, "label": reading.label, "pm25": reading.pm25, "at": reading.at})
        else:
            used.append(reading)

    empty = {"pm25": None, "india_aqi": None, "us_aqi": None, "band": None, "spread": None, "agreement": "none",
             "groups": [], "flags": [], "used": 0, "stale": stale}
    if not used:
        return empty

    groups: dict[str, list[Reading]] = {}
    for reading in used:
        groups.setdefault(reading.controller, []).append(reading)
    summary = []
    for controller, members in sorted(groups.items()):
        summary.append({
            "controller": controller,
            "pm25": round(median(member.pm25 for member in members), 1),
            "sources": [{"source": m.source, "label": m.label, "pm25": round(m.pm25, 1), "distance_km": m.distance_km, "note": m.note} for m in members],
        })

    weighted = [(group["pm25"], WEIGHTS.get(group["controller"], 1)) for group in summary]
    headline = round(_weighted_median(weighted), 1)
    values = [group["pm25"] for group in summary]
    low, high = min(values), max(values)

    flags = []
    if len(summary) > 1:
        for index, group in enumerate(summary):
            others = [item for position, item in enumerate(weighted) if position != index]
            reference = _weighted_median(others)
            gap = group["pm25"] - reference
            if abs(gap) > max(15.0, 0.4 * reference):
                names = ", ".join(source["label"] for source in group["sources"])
                where = "below" if gap < 0 else "above"
                flags.append({
                    "source": group["controller"],
                    "kind": "low" if gap < 0 else "high",
                    "detail": f"{names} reads {group['pm25']:g}, about {abs(gap):.0f} {where} the other sources.",
                })

    if len(summary) == 1:
        agreement = "single"
    else:
        agreement = "agree" if high - low <= max(15.0, 0.3 * headline) else "disagree"

    india = aqi.india_aqi(headline)
    return {
        "pm25": headline,
        "india_aqi": india,
        "us_aqi": aqi.us_aqi(headline),
        "band": aqi.india_band(india),
        "spread": [low, high],
        "agreement": agreement,
        "groups": summary,
        "flags": flags,
        "used": len(used),
        "stale": stale,
    }
