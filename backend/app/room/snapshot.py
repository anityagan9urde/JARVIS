"""A few pictures from the room camera when it is not being watched: open the stream, take them, close it."""
from __future__ import annotations

import time


def grab(url: str, count: int = 3, gap_s: float = 0.7, timeout_s: float = 10.0, open_capture=None) -> list[bytes]:
    import cv2

    capture = open_capture(url) if open_capture else cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    pictures: list[bytes] = []
    try:
        if not capture.isOpened():
            return []
        deadline = time.monotonic() + timeout_s
        # The first frames of a stream can be stale or half drawn.
        for _ in range(5):
            capture.read()
        next_at = 0.0
        while len(pictures) < count and time.monotonic() < deadline:
            ok, frame = capture.read()
            if not ok or frame is None:
                time.sleep(0.05)
                continue
            if time.monotonic() >= next_at:
                done, data = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                if done:
                    pictures.append(data.tobytes())
                    next_at = time.monotonic() + gap_s
    finally:
        capture.release()
    return pictures
