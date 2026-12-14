"""Test helper: synthetic 21-point hands in the owner's frame, fingers pointing up.

Coordinates are built in hand units (the wrist at 0, 0; the middle finger's knuckle at 0, -1), then placed with the
wrist at (x, y + scale), so a hand's size (wrist to middle knuckle) is exactly `scale`.
"""
from __future__ import annotations

import support  # noqa: F401
from app.perception.hand_shapes import Hand

# Knuckles (MCP) of index, middle, ring, pinky in hand units.
KNUCKLES = ((-0.3, -0.95), (0.0, -1.0), (0.28, -0.93), (0.52, -0.82))
OPEN_THUMB = ((-0.35, -0.25), (-0.6, -0.45), (-0.8, -0.6), (-1.0, -0.75))


def _extended(mx: float, my: float) -> list[tuple[float, float]]:
    return [(mx, my), (mx * 1.1, my - 0.45), (mx * 1.2, my - 0.75), (mx * 1.3, my - 1.0)]


def _folded(mx: float, my: float) -> list[tuple[float, float]]:
    return [(mx, my), (mx, my - 0.35), (mx, my - 0.15), (mx, my + 0.05)]


def _place(units: list[tuple[float, float]], x: float, y: float, scale: float) -> Hand:
    wrist_y = y + scale
    return Hand(tuple((x + u * scale, wrist_y + v * scale) for u, v in units))


def open_hand(x: float, y: float, scale: float) -> Hand:
    units = [(0.0, 0.0), *OPEN_THUMB]
    for mx, my in KNUCKLES:
        units += _extended(mx, my)
    return _place(units, x, y, scale)


def fist(x: float, y: float, scale: float) -> Hand:
    units = [(0.0, 0.0), (-0.35, -0.25), (-0.45, -0.5), (-0.3, -0.65), (-0.15, -0.7)]
    for mx, my in KNUCKLES:
        units += _folded(mx, my)
    return _place(units, x, y, scale)


def bunch(x: float, y: float, scale: float) -> Hand:
    """All five fingertips within 0.1 hand units of one point in front of the palm."""
    tip = (0.0, -1.6)
    offsets = ((-0.05, 0.03), (-0.03, -0.05), (0.0, 0.05), (0.04, -0.03), (0.06, 0.02))
    units = [(0.0, 0.0), (-0.35, -0.25), (-0.5, -0.6), (-0.3, -1.2), (tip[0] + offsets[0][0], tip[1] + offsets[0][1])]
    for (mx, my), (ox, oy) in zip(KNUCKLES, offsets[1:]):
        units += [(mx, my), (mx * 0.8, my - 0.4), (mx * 0.4, my - 0.6), (tip[0] + ox, tip[1] + oy)]
    return _place(units, x, y, scale)


def pinch(x: float, y: float, scale: float) -> Hand:
    """Thumb and index tips together; middle, ring and pinky extended."""
    units = [(0.0, 0.0), (-0.35, -0.25), (-0.55, -0.55), (-0.55, -0.95), (-0.48, -1.32)]
    mx, my = KNUCKLES[0]
    units += [(mx, my), (-0.4, -1.3), (-0.5, -1.45), (-0.5, -1.35)]
    for mx, my in KNUCKLES[1:]:
        units += _extended(mx, my)
    return _place(units, x, y, scale)


def blend(a: Hand, b: Hand, t: float) -> Hand:
    return Hand(tuple((pa[0] + (pb[0] - pa[0]) * t, pa[1] + (pb[1] - pa[1]) * t) for pa, pb in zip(a.points, b.points)))
