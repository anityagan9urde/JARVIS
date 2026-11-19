"""Reading a face in a dim room.

At night the webcam's picture is dark and grainy, and the face models miss the face or misread it.
The picture is brightened before the face models see it: the light is lifted with a curve, then
local contrast is evened out across the face. Only the lightness changes, so colours stay true.
The pulse never uses the brightened picture: it reads the camera's own colours, which this would distort.
"""
from __future__ import annotations

from dataclasses import dataclass

DIM_MEAN = 100.0        # a picture darker than this, on average, is brightened
TARGET_MEAN = 125.0     # what the curve aims for
BLOCKED_MEAN = 10.0     # darker than this and flat: the lens is covered
BLOCKED_STD = 10.0
GRAINY_MEAN = 25.0     # darker than this, the grain is smoothed first
DARK_FACE_MEAN = 9.0    # a face darker than this in the camera's own picture is noise, even brightened


@dataclass(frozen=True)
class Light:
    mean: float          # the camera's own picture, 0 to 255
    dim: bool            # whether the picture was brightened


def luma(frame) -> float:
    import numpy as np

    if frame.ndim == 3:
        return float(np.dot(frame[..., :3].reshape(-1, 3).mean(axis=0), (0.114, 0.587, 0.299)))
    return float(frame.mean())


def _curve(mean: float):
    import numpy as np

    # A gamma that lifts the average to the target, but never more than a strong lift, which only shows grain.
    gamma = np.log(TARGET_MEAN / 255.0) / np.log(max(mean, 1.0) / 255.0)
    gamma = float(min(1.0, max(0.33, gamma)))
    return (np.power(np.arange(256) / 255.0, gamma) * 255.0).clip(0, 255).astype("uint8")


_clahe = None


def brighten(frame) -> tuple[object, Light]:
    """The picture for the face models, and how dark the camera's own picture was."""
    import cv2

    global _clahe
    mean = luma(frame)
    if mean >= DIM_MEAN or frame.ndim != 3:
        return frame, Light(mean, False)
    if _clahe is None:
        _clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    lightness, a, b = cv2.split(lab)
    if mean < GRAINY_MEAN:
        lightness = cv2.medianBlur(lightness, 3)   # very dark pictures are mostly grain: smooth it before lifting it
    lightness = _clahe.apply(cv2.LUT(lightness, _curve(mean)))
    return cv2.cvtColor(cv2.merge((lightness, a, b)), cv2.COLOR_LAB2BGR), Light(mean, True)


def judge(assess, raw, seen, observation, light: Light):
    """The picture-quality verdict for the mood model, judged on the brightened picture.

    A covered lens is judged on the camera's own picture, and a face too dark to hold any detail is
    refused even when brightening found it.
    """
    from moodmusic.vision.types import QualityReport

    if light.mean < BLOCKED_MEAN and float(raw.std()) < BLOCKED_STD:
        return QualityReport(False, "Camera looks blocked")
    report = assess(seen, observation)
    if not report.ok or not light.dim or observation.bbox is None:
        return report
    x, y, w, h = observation.bbox
    face = raw[max(0, y):max(0, y + h), max(0, x):max(0, x + w)]
    if face.size and luma(face) < DARK_FACE_MEAN:
        return QualityReport(False, "Too dark even for night reading. A small lamp or a brighter screen helps")
    return report
