"""Stage one of the fall alert: a fast drop of the upper body, then low and still, or gone from view.

The module runs the later stages: a look by the local model, then asking aloud.
The desk webcam sees little of the room, so this matters most once the Tapo camera arrives.
"""
from collections import deque

from ..base import Check as Base, Signal

DROP = 0.25          # share of the frame height
DROP_WINDOW_S = 1.5
LOW = 0.6            # the body centre below this line counts as low
STILL = 0.08
STILL_S = 10.0
GONE_S = 10.0
VISIBLE = 0.5
REFOCUS_S = 5.0      # after the lens is uncovered, the picture settles before it counts again


def centre(points: dict) -> float | None:
    try:
        left, right = points["l_shoulder"], points["r_shoulder"]
    except (KeyError, TypeError):
        return None
    if min(left[2], right[2]) < VISIBLE:
        return None
    y = (left[1] + right[1]) / 2
    hips = [points[name] for name in ("l_hip", "r_hip") if name in points and points[name][2] >= VISIBLE]
    if len(hips) == 2:
        y = (y + (hips[0][1] + hips[1][1]) / 2) / 2
    return y


class Check(Base):
    name = "fall"
    title = "Fall alert"
    about = "A fast drop followed by lying still. I look again, then ask if you are all right, then sound the alarm."
    cooldown_s = 60.0

    def __init__(self):
        self.history: deque = deque()
        self.dropped_at: float | None = None
        self.low_y: float | None = None
        self.gone_since: float | None = None
        self.last_face: float | None = None
        self.blind = False
        self.seeing_from = 0.0

    def _fire(self, now: float, text: str) -> list[Signal]:
        self.dropped_at = self.low_y = self.gone_since = None
        self.history.clear()
        if not self.due(now):
            return []
        self.fired(now)
        return [Signal("fall", text)]

    def sight(self, blind: bool, now: float) -> None:
        # A covered lens is not a fall. Covering it looks like one: the hand drops across the body,
        # then the body vanishes. So whatever was pending is dropped, and nothing counts while it is covered.
        self.blind = blind
        self.dropped_at = self.low_y = self.gone_since = None
        self.history.clear()
        if not blind:
            self.seeing_from = now + REFOCUS_S

    def pose(self, pose: dict, now: float) -> list[Signal]:
        if self.blind or now < self.seeing_from:
            return []
        y = centre(pose.get("points") or {}) if pose.get("visible") else None
        if y is None:
            if self.dropped_at is None:
                return []
            self.gone_since = self.gone_since if self.gone_since is not None else now
            face_since = self.last_face is not None and self.last_face >= self.gone_since
            if now - self.gone_since >= GONE_S and not face_since:
                return self._fire(now, "Dropped out of view and has not come back.")
            return []
        self.gone_since = None
        while self.history and now - self.history[0][0] > DROP_WINDOW_S:
            self.history.popleft()
        if any(y - earlier >= DROP for _, earlier in self.history):
            self.dropped_at, self.low_y = now, y
        self.history.append((now, y))
        if self.dropped_at is None:
            return []
        if y < LOW:
            self.dropped_at = self.low_y = None  # up again
            return []
        if abs(y - self.low_y) > STILL:
            self.dropped_at, self.low_y = now, y  # still moving: start the still timer again
            return []
        if self.last_face is not None and self.last_face >= self.dropped_at:
            # The face is in view: sitting at the desk, not lying on the floor.
            self.dropped_at = self.low_y = None
            return []
        if now - self.dropped_at >= STILL_S:
            return self._fire(now, "A fast drop, then lying low and still for ten seconds.")
        return []

    def body(self, body: dict, now: float) -> list[Signal]:
        if body.get("face"):
            self.last_face = now
            if self.gone_since is not None:
                self.dropped_at = self.low_y = self.gone_since = None  # back at the desk
        return []
