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
BLIND_MEAN = 45.0       # a covered lens is darker than this...
BLIND_EDGES = 30.0      # ...and even its sharpest edges are soft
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


def blind(frame) -> bool:
    """Whether the camera sees nothing at all: a covered lens, or a camera facing a wall in the dark.

    Measured on the owner's webcam: in a real room the sharpest 1% of edges scored 34 or more even near
    darkness (average brightness 8), while a lens cover scored 26 or less. A cover leaking a hard line of
    light is not caught here; the investigation that follows a possible fall is the backstop for that.
    """
    import cv2
    import numpy as np

    if frame is None or getattr(frame, "ndim", 0) < 2:
        return False
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    small = cv2.resize(gray, (160, 120), interpolation=cv2.INTER_AREA).astype(np.float32)
    if float(small.mean()) >= BLIND_MEAN:
        return False
    return float(np.percentile(np.abs(cv2.Laplacian(small, cv2.CV_32F, ksize=3)), 99)) < BLIND_EDGES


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
