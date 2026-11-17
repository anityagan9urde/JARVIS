import math
from collections import deque
from statistics import median

from ..base import Check as Base, Signal, Sustained

DROP = 0.85       # neck shorter than this share of the learned upright value
TILT_DEG = 8.0
HOLD_S = 120.0
VISIBLE = 0.5


def measure(points: dict) -> tuple[float, float] | None:
    """(neck ratio, shoulder tilt in degrees). The ratio is the nose's height above the shoulders over shoulder width."""
    try:
        nose, left, right = points["nose"], points["l_shoulder"], points["r_shoulder"]
    except (KeyError, TypeError):
        return None
    if min(nose[2], left[2], right[2]) < VISIBLE:
        return None
    width = abs(right[0] - left[0])
    if width < 0.05:
        return None
    ratio = ((left[1] + right[1]) / 2 - nose[1]) / width
    tilt = math.degrees(math.atan2(right[1] - left[1], width))
    return ratio, tilt


class Check(Base):
    name = "posture"
    title = "Posture"
    about = "Two minutes of slouching or leaning to one side, against your own upright posture, bring a reminder."
    cooldown_s = 15 * 60

    def __init__(self):
        self.recent: deque = deque(maxlen=60)
        self.baseline: float | None = None
        self.slouch = Sustained(HOLD_S)
        self.share: float | None = None

    def pose(self, pose: dict, now: float) -> list[Signal]:
        found = measure(pose.get("points") or {}) if pose.get("visible") else None
        if found is None:
            return []
        ratio, tilt = found
        self.recent.append((now, ratio))
        if self.baseline is None:
            return []
        self.share = ratio / self.baseline
        slouched = self.share < DROP or abs(tilt) > TILT_DEG
        if self.slouch.update(slouched, now) and self.due(now):
            self.fired(now)
            if abs(tilt) > TILT_DEG and self.share >= DROP:
                return [Signal("nudge", "You've been leaning to one side for a couple of minutes. Level your shoulders.")]
            return [Signal("nudge", "You've been slouching for a couple of minutes. Sit back and lift your head.")]
        return []

    def learn(self, now: float) -> bool:
        """Take the last ten seconds as the owner's upright posture."""
        ratios = [ratio for at, ratio in self.recent if now - at <= 10.0]
        if len(ratios) < 5:
            return False
        self.baseline = float(median(ratios))
        self.slouch.reset()
        return True

    def absent(self, now: float) -> None:
        self.slouch.reset()

    def today(self, now: float) -> dict:
        return {"learned": self.baseline is not None, "upright": None if self.share is None else round(min(self.share, 1.2) * 100)}
