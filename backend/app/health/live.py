"""What the owner's body is doing right now, smoothed so it reads calmly, plus recent averages.

The live heart rate comes from the camera (rPPG). Single estimates jump around, so the shown value
is the median of good estimates from the last 20 seconds, and nothing is shown until a few agree.
"""
from __future__ import annotations

from collections import deque
from statistics import median

GOOD_QUALITY = 0.18   # loose: agreement between estimates is the real test
AGREE_BPM = 6.0
RECENT = 5            # agreement is judged over the last few estimates
PULSE_RANGE = (40.0, 180.0)
WINDOW_S = 20.0       # the shown heart rate is the median of this window
MIN_READINGS = 3
HISTORY_S = 180.0     # the sparkline covers three minutes
STANDING_RISE = 0.2   # the upper body this much higher in the frame than when seated
VISIBLE = 0.5


class Heart:
    def __init__(self) -> None:
        self.readings: deque = deque()
        self.qualities: deque = deque()
        self._history: deque = deque()
        self._shown: float | None = None

    def add(self, at: float, bpm: float | None, quality: float) -> bool:
        if bpm is None or quality < GOOD_QUALITY or not PULSE_RANGE[0] <= bpm <= PULSE_RANGE[1]:
            return False
        self.readings.append((at, float(bpm)))
        self.qualities.append((at, float(quality)))
        self._trim(at)
        shown = self.bpm(at)
        if shown is not None:
            self._history.append((at, shown))
        return True

    def _trim(self, now: float) -> None:
        for queue_, keep in ((self.readings, WINDOW_S), (self.qualities, WINDOW_S), (self._history, HISTORY_S)):
            while queue_ and now - queue_[0][0] > keep:
                queue_.popleft()

    def bpm(self, now: float) -> int | None:
        """The rate the last few estimates agree on, or None while they scatter."""
        recent = [value for at, value in self.readings if now - at <= WINDOW_S][-RECENT:]
        if len(recent) < MIN_READINGS:
            self._shown = None
            return None
        if self._shown is not None:
            # Hold the shown rate while a couple of recent estimates still back it; a short blip passes by.
            backing = [value for value in recent if abs(value - self._shown) <= AGREE_BPM]
            if len(backing) >= 2:
                self._shown = float(median(backing))
                return int(round(self._shown))
        middle = median(recent)
        agreeing = [value for value in recent if abs(value - middle) <= AGREE_BPM]
        needed = MIN_READINGS if self._shown is None else 4
        if len(agreeing) < needed:
            return None
        self._shown = float(median(agreeing))
        return int(round(self._shown))

    def quality(self, now: float) -> float:
        recent = [value for at, value in self.qualities if now - at <= WINDOW_S]
        return round(sum(recent) / len(recent), 2) if recent else 0.0

    def history(self, now: float) -> list[tuple[float, int]]:
        self._trim(now)
        return list(self._history)


def _centre(points: dict) -> float | None:
    try:
        left, right = points["l_shoulder"], points["r_shoulder"]
    except (KeyError, TypeError):
        return None
    if min(left[2], right[2]) < VISIBLE:
        return None
    return (left[1] + right[1]) / 2


def body_state(face: bool, pose: dict | None, seated_y: float | None) -> str:
    """Sitting, standing or away, from the desk webcam's point of view."""
    centre = _centre(pose.get("points") or {}) if pose and pose.get("visible") else None
    if centre is None:
        return "sitting" if face else "away"
    if seated_y is not None and centre < seated_y - STANDING_RISE:
        return "standing"
    if face:
        return "sitting"
    return "standing" if seated_y is None or centre < seated_y - STANDING_RISE / 2 else "sitting"


class Recent:
    """Rolling values for averages over the last few minutes."""

    def __init__(self, keep_s: float = 3600.0) -> None:
        self.keep_s = keep_s
        self.values: dict[str, deque] = {}

    def add(self, name: str, at: float, value: float | str | None) -> None:
        if value is None:
            return
        series = self.values.setdefault(name, deque())
        series.append((at, value))
        while series and at - series[0][0] > self.keep_s:
            series.popleft()

    def mean(self, name: str, now: float, seconds: float) -> float | None:
        values = [value for at, value in self.values.get(name, ()) if now - at <= seconds]
        return sum(values) / len(values) if values else None

    def shares(self, name: str, now: float, seconds: float) -> dict[str, int]:
        values = [value for at, value in self.values.get(name, ()) if now - at <= seconds]
        if not values:
            return {}
        counts: dict[str, int] = {}
        for value in values:
            counts[value] = counts.get(value, 0) + 1
        return {key: round(100 * count / len(values)) for key, count in sorted(counts.items(), key=lambda item: -item[1])}


def tension_word(score: float | None) -> str | None:
    if score is None:
        return None
    return "high" if score >= 0.35 else "some" if score >= 0.18 else "low"
