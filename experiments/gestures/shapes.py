"""Hand shapes from MediaPipe's 21 hand landmarks: pure geometry, no frames, no models.

Points are in the owner's frame: x mirrored from the raw webcam picture so the owner's left is smaller x,
y grows downward, both 0..1. Every distance is measured in hand sizes (wrist to middle knuckle), so how far
the hand is from the camera does not matter. At most one of open, bunch and pinch is true for any hand.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

WRIST = 0
THUMB_TIP = 4
INDEX_MCP, INDEX_TIP = 5, 8
MIDDLE_MCP, MIDDLE_TIP = 9, 12
TIPS = (4, 8, 12, 16, 20)
FINGERS = ((6, 8), (10, 12), (14, 16), (18, 20))   # (PIP, tip) of index, middle, ring, pinky

EXTENDED = 1.15        # tip-to-wrist at least this times PIP-to-wrist
THUMB_OUT = 0.5        # open: thumb tip at least this far from the index knuckle
THUMB_APART = 0.4      # open: thumb tip at least this far from the index tip
BUNCH = 0.4            # bunch: every fingertip within this of the fingertips' centre (live near-misses: 0.30-0.37)
PINCH = 0.25           # pinch: thumb tip within this of the index tip

Point = tuple[float, float]


@dataclass(frozen=True)
class Hand:
    points: tuple[Point, ...]

    @staticmethod
    def from_raw(raw: Sequence[Sequence[float]]) -> "Hand":
        return Hand(tuple((1.0 - float(p[0]), float(p[1])) for p in raw))


def _distance(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def size(hand: Hand) -> float:
    return _distance(hand.points[WRIST], hand.points[MIDDLE_MCP])


def centre(hand: Hand) -> Point:
    tips = [hand.points[i] for i in TIPS]
    return sum(p[0] for p in tips) / len(tips), sum(p[1] for p in tips) / len(tips)


def _rel(hand: Hand, a: int, b: int) -> float:
    unit = size(hand) or 1e-9
    return _distance(hand.points[a], hand.points[b]) / unit


def _extended(hand: Hand, pip: int, tip: int) -> bool:
    wrist = hand.points[WRIST]
    return _distance(hand.points[tip], wrist) >= EXTENDED * _distance(hand.points[pip], wrist)


def is_bunch(hand: Hand) -> bool:
    unit = size(hand) or 1e-9
    middle = centre(hand)
    return all(_distance(hand.points[i], middle) / unit <= BUNCH for i in TIPS)


def is_open(hand: Hand) -> bool:
    return (all(_extended(hand, pip, tip) for pip, tip in FINGERS)
            and _rel(hand, THUMB_TIP, INDEX_MCP) >= THUMB_OUT
            and _rel(hand, THUMB_TIP, INDEX_TIP) >= THUMB_APART
            and not is_bunch(hand))


def is_pinch(hand: Hand) -> bool:
    return (_rel(hand, THUMB_TIP, INDEX_TIP) <= PINCH
            and all(_extended(hand, pip, tip) for pip, tip in FINGERS[1:])
            and not is_bunch(hand))


def largest(hands: Sequence[Hand]) -> Hand | None:
    return max(hands, key=size, default=None)
