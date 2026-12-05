"""The head's body language: a small fixed set of gestures, each a few gentle timed moves.

Every gesture returns the head to where it started: the moves cancel out on paper, and because the
C200's up and down are not symmetrical, the head is then sent back to its exact starting position.
Measured on the owner's C200: tilt travels about four times further than pan for the same command. The motor budget protects the small motors:
at least three seconds between gestures, and at most a dozen moves a minute.
Each step is (pan speed, tilt speed, seconds). A step with no speed is a pause.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable

GAP_S = 3.0
DRIFT = 0.012    # further than this from the start, the head is sent back (the camera's smallest step)
SETTLE_S = 0.8
MAX_MOVES_PER_MINUTE = 12

LIBRARY: dict[str, list[tuple[float, float, float]]] = {
    "no":       [(-0.5, 0.0, 0.3), (0.5, 0.0, 0.6), (-0.5, 0.0, 0.3)],               # shake left and right
    "yes":      [(0.0, 0.3, 0.2), (0.0, -0.3, 0.4), (0.0, 0.3, 0.2)],                # nod up and down
    "excited":  [(0.6, 0.0, 0.15), (-0.6, 0.0, 0.3), (0.6, 0.0, 0.3), (-0.6, 0.0, 0.15)],  # quick small wiggle
    "curious":  [(0.35, 0.25, 0.4), (0.0, 0.0, 0.8), (-0.35, -0.25, 0.4)],           # lean in, hold, come back
    "thinking": [(0.0, 0.25, 0.4), (0.0, 0.0, 0.8), (0.0, -0.25, 0.4)],              # drift upward, hold, back
    "sad":      [(0.0, -0.3, 0.5), (0.0, 0.0, 1.0), (0.0, 0.3, 0.5)],                # droop, hold, lift
    "greeting": [(0.0, 0.3, 0.2), (0.0, -0.3, 0.2)],                                  # a small nod
}
LIBRARY["sleepy"] = LIBRARY["sad"]


class Player:
    def __init__(self, camera, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.camera = camera
        self.clock = clock
        self.sleep = sleep
        self.history: deque = deque()   # when each move started, for the per-minute budget
        self._last_gesture = -1e9
        self._lock = threading.Lock()

    def allowed(self, moves: int) -> bool:
        now = self.clock()
        while self.history and now - self.history[0] >= 60:
            self.history.popleft()
        return now - self._last_gesture >= GAP_S and len(self.history) + moves <= MAX_MOVES_PER_MINUTE

    def play(self, feeling: str) -> bool:
        """Play a gesture. Returns False when the motor budget says not now."""
        steps = LIBRARY.get(feeling)
        if steps is None:
            raise ValueError("No gesture for " + repr(feeling) + ". Known: " + ", ".join(sorted(LIBRARY)))
        moves = sum(1 for pan, tilt, _ in steps if pan or tilt)
        with self._lock:
            if not self.allowed(moves):
                return False
            self._last_gesture = self.clock()
            start = self._where()
            for pan, tilt, seconds in steps:
                if pan or tilt:
                    self.history.append(self.clock())
                    self.camera.move(pan, tilt, seconds)
                else:
                    self.sleep(seconds)
            if start is not None:
                self.sleep(SETTLE_S)   # the head coasts for a moment after a stop
                end = self._where()
                if end is not None and max(abs(end[0] - start[0]), abs(end[1] - start[1])) > DRIFT:
                    self.camera.go_to(start)
            return True

    def _where(self):
        position = getattr(self.camera, "position", None)
        if position is None:
            return None
        try:
            return position()
        except Exception:
            return None

    def move(self, pan: float, tilt: float, seconds: float) -> bool:
        """One move outside a gesture, such as the owner steering or the will turning toward motion."""
        with self._lock:
            now = self.clock()
            while self.history and now - self.history[0] >= 60:
                self.history.popleft()
            if len(self.history) >= MAX_MOVES_PER_MINUTE:
                return False
            self.history.append(now)
            self.camera.move(pan, tilt, min(float(seconds), 1.5))
            return True
