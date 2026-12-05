"""The gesture reader: hand landmarks in, gesture events out. No frames, no models, no Windows.

Call `update(hand, face, t)` once per frame with the followed hand (or None), whether a face is in view, and the
frame's time in seconds. Everything is timed by `t`, never by counting frames, so a slow frame rate changes nothing.
A face is needed to start a gesture, not to carry one on.

Events:
- next, previous: an open hand swiped to the owner's left or right
- volume_up, volume_down: thumb and index pinched, the hand moved up or down, one event per step
- taskview_open: a held open palm, then all fingertips bunched, then the bunch pulled back (shrinks)
- point (pointer way) or step (steps way): the bunch moving while Task View is open
- pick: the hand opened and held open; cancel: the hand gone for lost_s

States: idle, palm, bunched, taskview, volume. Swipes work in idle and palm; they are off from bunched on.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field, fields, replace

from shapes import Hand, centre, is_bunch, is_open, is_pinch, size

EPS = 1e-9


@dataclass(frozen=True)
class Event:
    kind: str
    t: float
    detail: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Settings:
    swipe_travel: float = 0.5       # x travel of an open hand, in hand sizes (wrist to middle knuckle)
    swipe_max_s: float = 0.25       # ...within this time: a short, quick flick
    swipe_flatness: float = 0.5     # |dy| <= this x |dx|
    swipe_cooldown_s: float = 0.8   # after a swipe, before the next
    quiet_after_s: float = 1.0      # swipes ignored this long after a volume or window gesture ends
    volume_step: float = 0.04       # frame heights of vertical movement per step
    volume_max_rate: float = 8.0    # steps per second, at most
    lost_s: float = 0.3             # hand missing this long counts as gone
    face_recent_s: float = 2.0      # a face seen this recently counts (a raised palm can hide it)
    select: str = "pointer"         # "pointer" or "steps"
    palm_hold_s: float = 0.2        # an open palm held this long arms the window gesture
    pull_back: float = 0.9          # Task View opens when the bunch shrinks to this x its size
    pull_back_s: float = 1.0        # ...within this time of bunching
    pick_hold_s: float = 0.15       # an open hand must hold this long to pick
    pick_drop: float = 0.03         # ...without moving down more than this (frame heights): a hand opening
                                    # as it is lowered out of view is a cancel on its way
    nudge: float = 0.08             # steps way: displacement (frame units) for one arrow
    smoothing: float = 0.6          # pointer way: weight of the new position
    reach: float = 0.15             # pointer way: hand travel (frame units) from the start to the screen edge
    jump: float = 0.2               # a centre move larger than this in one frame resets the anchor

    @classmethod
    def with_overrides(cls, pairs: dict[str, str]) -> "Settings":
        base = cls()
        known = {f.name for f in fields(cls)}
        changes = {}
        for name, value in pairs.items():
            if name not in known:
                raise ValueError(f"Unknown setting {name!r}. Known: {', '.join(sorted(known))}")
            changes[name] = type(getattr(base, name))(value)
        if changes.get("select", base.select) not in ("pointer", "steps"):
            raise ValueError("select must be pointer or steps")
        return replace(base, **changes)


class Reader:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings()
        self.state = "idle"
        self._swipe: deque = deque()        # (t, x, y) of an open hand with a face in view
        self._next_swipe = -1e9             # cooldown and quiet time end here
        self._open_since: float | None = None
        self._last_seen = 0.0               # last frame with a hand, for lost_s
        self._last_open = 0.0
        self._last_face = -1e9              # a face miss shorter than lost_s still counts as a face
        self._volume_prev = (0.0, 0.0)
        self._volume_anchor = 0.0
        self._volume_began = 0.0
        self._volume_last = -1e9
        self._bunch_t = 0.0
        self._bunch_size = 0.0
        self._anchor = (0.0, 0.0)
        self._previous = (0.0, 0.0)
        self._smooth = (0.0, 0.0)
        self._open_y = 0.0
        self._dropping = False

    # ------------------------------------------------------------------ frame in, events out

    def update(self, hand: Hand | None, face: bool, t: float) -> list[Event]:
        if face:
            self._last_face = t
        face = t - self._last_face < self.settings.face_recent_s
        if self.state == "volume":
            return self._volume(hand, t)
        if self.state == "bunched":
            return self._bunched(hand, t)
        if self.state == "taskview":
            return self._taskview(hand, t)
        return self._idle(hand, face, t)

    # ------------------------------------------------------------------ idle and palm: swipes, and starts

    def _idle(self, hand: Hand | None, face: bool, t: float) -> list[Event]:
        s = self.settings
        if hand is not None:
            self._last_seen = t
        if self.state == "palm":
            if hand is not None and is_bunch(hand):
                self._start_bunch(hand, t)
                return []
            if (hand is None or not (is_open(hand) or is_pinch(hand))) and t - self._last_open < s.lost_s:
                return []                    # a dropped frame, or the fingers on their way to a bunch
        if hand is None or (not face and self.state != "palm"):   # a held palm no longer needs the face
            self._reset_idle()
            return []
        if is_pinch(hand):
            self._reset_idle()
            self.state = "volume"
            self._volume_anchor = centre(hand)[1]
            self._volume_prev = centre(hand)
            self._volume_began = t
            self._volume_last = -1e9
            return []
        if not is_open(hand):
            self._reset_idle()
            return []
        self._last_open = t
        if self._open_since is None:
            self._open_since = t
        if self.state == "idle" and t - self._open_since >= s.palm_hold_s - EPS:
            self.state = "palm"
        return self._swipe_step(hand, t)

    def _reset_idle(self) -> None:
        self.state = "idle"
        self._open_since = None
        self._swipe.clear()

    def _swipe_step(self, hand: Hand, t: float) -> list[Event]:
        s = self.settings
        x, y = centre(hand)
        if self._swipe and math.dist((x, y), self._swipe[-1][1:]) > s.jump:
            self._swipe.clear()              # another hand, not a movement
        self._swipe.append((t, x, y))
        while self._swipe and t - self._swipe[0][0] > s.swipe_max_s:
            self._swipe.popleft()
        if t < self._next_swipe:
            return []
        for began, x0, y0 in self._swipe:
            dx, dy = x - x0, y - y0
            if abs(dx) >= s.swipe_travel * size(hand) and abs(dy) <= s.swipe_flatness * abs(dx):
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
        here = centre(hand)
        y = here[1]
        jumped = math.dist(here, self._volume_prev) > s.jump
        self._volume_prev = here
        if jumped:                           # another hand, not a movement
            self._volume_anchor = y
            return []
        moved = self._volume_anchor - y            # y grows downward: a rise is positive
        if abs(moved) + EPS < s.volume_step or t - self._volume_last < 1.0 / s.volume_max_rate - EPS:
            return []
        up = moved > 0
        self._volume_anchor -= s.volume_step if up else -s.volume_step
        self._volume_last = t
        return [Event("volume_up" if up else "volume_down", t, {"began": self._volume_began})]

    # ------------------------------------------------------------------ window switch

    def _start_bunch(self, hand: Hand, t: float) -> None:
        self.state = "bunched"
        self._swipe.clear()
        self._bunch_t = t
        self._bunch_size = size(hand)

    def _bunched(self, hand: Hand | None, t: float) -> list[Event]:
        s = self.settings
        if hand is None:
            if t - self._last_seen >= s.lost_s - EPS:
                self._end(t)
            return []
        self._last_seen = t
        if is_open(hand):
            self.state, self._open_since, self._last_open = "palm", t, t
            return []
        if not is_bunch(hand):
            return []
        self._bunch_size = max(self._bunch_size, size(hand)) if t - self._bunch_t <= s.pull_back_s else self._bunch_size
        if t - self._bunch_t <= s.pull_back_s + EPS and size(hand) <= s.pull_back * self._bunch_size:
            self.state = "taskview"
            self._open_since = None
            here = centre(hand)
            self._anchor = self._previous = self._smooth = here
            return [Event("taskview_open", t, {"began": self._bunch_t})]
        return []

    def _taskview(self, hand: Hand | None, t: float) -> list[Event]:
        s = self.settings
        if hand is None:
            self._open_since = None
            if t - self._last_seen >= s.lost_s - EPS:
                self._end(t)
                return [Event("cancel", t, {"began": self._bunch_t})]
            return []
        self._last_seen = t
        if is_open(hand):
            y = centre(hand)[1]
            if self._open_since is None:
                self._open_since, self._open_y, self._dropping = t, y, False
            if y - self._open_y > s.pick_drop:   # y grows downward
                self._dropping = True
            if not self._dropping and t - self._open_since >= s.pick_hold_s - EPS:
                detail = {"began": self._bunch_t}
                if s.select == "pointer":
                    detail.update(zip(("x", "y"), self._screen()))
                self._end(t)
                return [Event("pick", t, detail)]
            return []
        self._open_since = None
        if not is_bunch(hand):
            return []
        here = centre(hand)
        if math.dist(here, self._previous) > s.jump:
            self._anchor = self._previous = self._smooth = here
            return []
        self._previous = here
        if s.select == "pointer":
            a = s.smoothing
            self._smooth = (self._smooth[0] + a * (here[0] - self._smooth[0]), self._smooth[1] + a * (here[1] - self._smooth[1]))
            x, y = self._screen()
            return [Event("point", t, {"x": x, "y": y})]
        dx, dy = here[0] - self._anchor[0], here[1] - self._anchor[1]
        if max(abs(dx), abs(dy)) + EPS < s.nudge:
            return []
        # The anchor moves one nudge along the step's axis, keeping any overshoot, as volume does.
        if abs(dx) >= abs(dy):
            direction = "right" if dx > 0 else "left"
            self._anchor = (self._anchor[0] + math.copysign(s.nudge, dx), here[1])
        else:
            direction = "down" if dy > 0 else "up"
            self._anchor = (here[0], self._anchor[1] + math.copysign(s.nudge, dy))
        return [Event("step", t, {"direction": direction, "began": t})]

    def _screen(self) -> tuple[float, float]:
        """Pointer way: the smoothed bunch around where Task View opened, mapped to the screen (0..1), clamped.

        The pointer starts in the middle; `reach` of hand travel takes it to an edge, so small moves cover the screen.
        """
        r = 2 * self.settings.reach
        return tuple(min(1.0, max(0.0, 0.5 + (v - a) / r)) for v, a in zip(self._smooth, self._anchor))

    # ------------------------------------------------------------------ the end of a volume or window gesture

    def abort(self, t: float) -> list[Event]:
        """Stop whatever is in progress, as when the script stops: an open Task View gets its cancel."""
        was = self.state
        if was in ("idle", "palm"):
            self._reset_idle()
            return []
        self._end(t)
        return [Event("cancel", t, {"began": self._bunch_t})] if was == "taskview" else []

    def _end(self, t: float) -> None:
        self._reset_idle()
        self._next_swipe = max(self._next_swipe, t + self.settings.quiet_after_s)
