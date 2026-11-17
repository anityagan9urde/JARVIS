"""Is this the owner? Compares face embeddings; never stores or sees a picture.

Embeddings come from OpenCV's SFace model. Its authors recommend a cosine
similarity of 0.363 as the line between the same person and someone else.
"""
from __future__ import annotations

import math

THRESHOLD = 0.363
SIZE = 128


def _unit(vector) -> list[float] | None:
    if not isinstance(vector, (list, tuple)) or len(vector) != SIZE:
        return None
    try:
        values = [float(value) for value in vector]
    except (TypeError, ValueError):
        return None
    length = math.sqrt(sum(value * value for value in values))
    if not math.isfinite(length) or length == 0:
        return None
    return [value / length for value in values]


def cosine(a, b) -> float:
    ua, ub = _unit(a), _unit(b)
    if ua is None or ub is None:
        return 0.0
    return sum(x * y for x, y in zip(ua, ub))


def match(embedding, enrolled: list) -> tuple[bool, float]:
    """The best similarity to any enrolled sample, and whether it clears the threshold."""
    if _unit(embedding) is None or not enrolled:
        return False, 0.0
    score = max((cosine(embedding, sample) for sample in enrolled), default=0.0)
    return score >= THRESHOLD, round(score, 4)


def condense(samples: list, keep: int = 12) -> list[list[float]]:
    """Keep a varied handful of enrolment samples: drop near-duplicates, prefer spread."""
    units = [unit for unit in (_unit(sample) for sample in samples) if unit is not None]
    if len(units) < 3:
        raise ValueError("Not enough clear looks at the face to learn it. Try again in better light.")
    kept: list[list[float]] = [units[0]]
    while len(kept) < keep:
        # Add the sample least like anything kept so far, if it still adds something.
        best, best_score = None, 1.0
        for unit in units:
            closest = max(cosine(unit, other) for other in kept)
            if closest < best_score:
                best, best_score = unit, closest
        if best is None or best_score > 0.97:
            break
        kept.append(best)
    return kept
