"""The gesture reader: hand landmarks in, gesture events out. No frames, no models, no Windows.

Call `update(hand, face, t)` once per frame with the followed hand (or None), whether a face is in view, and the
frame's time in seconds. Everything is timed by `t`, never by counting frames, so a slow frame rate changes nothing.
A face is needed to start a gesture, not to carry one on.

Events: next, previous (song swipes); volume_up, volume_down (pinch and slide).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, fields, replace

from shapes import Hand, centre, is_pinch, is_open

EPS = 1e-9


@dataclass(frozen=True)
class Event:
    kind: str
    t: float
    detail: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Settings:
    swipe_travel: float = 0.35      # x travel (frame widths) of an open hand
    swipe_max_s: float = 0.45       # ...within this time
    swipe_flatness: float = 0.5     # |dy| <= this x |dx|
    swipe_cooldown_s: float = 0.8   # after a swipe, before the next
    quiet_after_s: float = 1.0      # swipes ignored this long after a volume or window gesture ends
    volume_step: float = 0.04       # frame heights of vertical movement per step
    volume_max_rate: float = 8.0    # steps per second, at most
    lost_s: float = 0.3             # hand missing this long counts as gone

    @classmethod
    def with_overrides(cls, pairs: dict[str, str]) -> "Settings":
        base = cls()
        known = {f.name for f in fields(cls)}
        changes = {}
        for name, value in pairs.items():
            if name not in known:
                raise ValueError(f"Unknown setting {name!r}. Known: {', '.join(sorted(known))}")
            changes[name] = type(getattr(base, name))(value)
        return replace(base, **changes)


class Reader:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings()
        self.state = "idle"
        self._swipe: deque = deque()        # (t, x, y) of an open hand with a face in view
        self._next_swipe = -1e9             # cooldown and quiet time end here
        self._volume_anchor = 0.0
        self._volume_began = 0.0
        self._volume_last = -1e9

    # ------------------------------------------------------------------ frame in, events out

    def update(self, hand: Hand | None, face: bool, t: float) -> list[Event]:
        if self.state == "volume":
            return self._volume(hand, t)
        return self._idle(hand, face, t)

    # ------------------------------------------------------------------ idle: swipes, and the start of volume

    def _idle(self, hand: Hand | None, face: bool, t: float) -> list[Event]:
        s = self.settings
        if hand is None or not face:
            self._swipe.clear()
            return []
        if is_pinch(hand):
            self._swipe.clear()
            self.state = "volume"
            self._volume_anchor = centre(hand)[1]
            self._volume_began = t
            self._volume_last = -1e9
            return []
        if not is_open(hand):
            self._swipe.clear()
            return []
        x, y = centre(hand)
        self._swipe.append((t, x, y))
        while self._swipe and t - self._swipe[0][0] > s.swipe_max_s:
            self._swipe.popleft()
        if t < self._next_swipe:
            return []
        for began, x0, y0 in self._swipe:
            dx, dy = x - x0, y - y0
            if abs(dx) >= s.swipe_travel and abs(dy) <= s.swipe_flatness * abs(dx):
                self._swipe.clear()
                self._next_swipe = t + s.swipe_cooldown_s
                # The owner's left is smaller x: a move to the left is the next song.
                return [Event("next" if dx < 0 else "previous", t, {"began": began})]
        return []

    # ------------------------------------------------------------------ volume: pinch and slide

    def _volume(self, hand: Hand | None, t: float) -> list[Event]:
        s = self.settings
        if hand is None or not is_pinch(hand):
            self._end(t)
            return []
        y = centre(hand)[1]
        moved = self._volume_anchor - y            # y grows downward: a rise is positive
        if abs(moved) + EPS < s.volume_step or t - self._volume_last < 1.0 / s.volume_max_rate - EPS:
            return []
        up = moved > 0
        self._volume_anchor -= s.volume_step if up else -s.volume_step
        self._volume_last = t
        return [Event("volume_up" if up else "volume_down", t, {"began": self._volume_began})]

    def _end(self, t: float) -> None:
        self.state = "idle"
        self._swipe.clear()
        self._next_swipe = max(self._next_swipe, t + self.settings.quiet_after_s)
