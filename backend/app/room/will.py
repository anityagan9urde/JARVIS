"""The head's free will: what it does when nobody asks anything of it.

A few drives rise and fall: boredom grows while nothing happens, curiosity jumps at motion, attention
pulls toward the owner. The strongest picks an idle behaviour. Timing is random so it never feels scripted.

Hard limits, in order:
1. Safety: while an alarm, a fall question or a drowsy flag is open, the head goes to the desk and stays.
2. Quiet hours and the personality switch: no idle movement at all.
3. Glances are short: a look out of the window comes back to the desk within GLANCE_MAX_S.
"""
from __future__ import annotations

import random

GLANCE_MIN_S, GLANCE_MAX_S = 8.0, 20.0
IDLE_MIN_S, IDLE_MAX_S = 90.0, 300.0      # time between idle behaviours
BOREDOM_PER_S = 1 / 240.0
MOTION_LEVEL = 0.03
MOTION_GAP_S = 30.0                        # not every twitch draws a look
NOTE_EVERY_S = 45 * 60.0                   # a window note at most this often


class Will:
    def __init__(self, rng: random.Random | None = None, start: float = 0.0):
        self.rng = rng or random.Random()
        self.now = start
        self.at = "desk"                    # where the head points: a saved view name, or "elsewhere"
        self.boredom = 0.0
        self.curiosity = 0.0
        self.attention = 0.5
        self._next_idle = start + self.rng.uniform(IDLE_MIN_S, IDLE_MAX_S)
        self._return_at: float | None = None
        self._last_motion = -1e9
        self._last_note = -1e9

    def tick(self, now: float, context: dict) -> tuple | None:
        """One step. Returns an action, or None to stay still.

        Actions: ("go", view), ("turn", pan amount from -1 to 1), ("scan",), ("note", view).
        """
        elapsed = max(0.0, now - self.now)
        self.now = now
        self.boredom = min(1.0, self.boredom + elapsed * BOREDOM_PER_S)
        self.curiosity = max(0.0, self.curiosity - elapsed / 60.0)
        self.attention = 0.8 if context.get("owner_at_desk") else 0.3

        if context.get("safety"):
            self._return_at = None
            if self.at != "desk" and "desk" in context.get("views", ()):
                self.at = "desk"
                return ("go", "desk")
            return None
        if not context.get("enabled") or context.get("quiet"):
            return None

        if self._return_at is not None:
            if now >= self._return_at:
                self._return_at = None
                self.at = "desk"
                self._next_idle = now + self.rng.uniform(IDLE_MIN_S, IDLE_MAX_S)
                return ("go", "desk") if "desk" in context.get("views", ()) else None
            if self.at == "window" and now - self._last_note >= NOTE_EVERY_S:
                self._last_note = now
                return ("note", "window")
            return None

        motion = context.get("motion")
        if motion and motion[0] >= MOTION_LEVEL and motion[1] is not None and now - self._last_motion >= MOTION_GAP_S:
            self._last_motion = now
            self.curiosity = 1.0
            self.boredom = 0.0
            self.at = "elsewhere"
            self._return_at = now + self.rng.uniform(GLANCE_MIN_S, GLANCE_MAX_S)
            return ("turn", round((motion[1] - 0.5) * 0.6, 3))

        if now < self._next_idle:
            return None
        self._next_idle = now + self.rng.uniform(IDLE_MIN_S, IDLE_MAX_S)
        if self.boredom < self.attention * 0.25:
            return None   # the owner is the most interesting thing here
        self.boredom = 0.0
        self._return_at = now + self.rng.uniform(GLANCE_MIN_S, GLANCE_MAX_S)
        if "window" in context.get("views", ()) and self.rng.random() < 0.7:
            self.at = "window"
            return ("go", "window")
        self.at = "elsewhere"
        return ("scan",)
