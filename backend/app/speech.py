from __future__ import annotations

import io
from functools import lru_cache

from .paths import data_dir


@lru_cache(maxsize=1)
def model():
    from faster_whisper import WhisperModel

    return WhisperModel(
        "base.en",
        device="cpu",
        compute_type="int8",
        download_root=str(data_dir() / "models"),
    )


def transcribe(audio: bytes) -> str:
    segments, _ = model().transcribe(io.BytesIO(audio), beam_size=3, vad_filter=True)
    return " ".join(segment.text.strip() for segment in segments).strip()

