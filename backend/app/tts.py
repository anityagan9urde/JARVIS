"""JARVIS's voice: local text-to-speech with Kokoro, on the CPU."""
from __future__ import annotations

import io
import re
import threading
import wave

from . import models

MODEL = "kokoro-v1"
DEFAULT_VOICE = "bm_george"
MAX_CHARS = 2000
VOICE = re.compile(r"^[a-z]{2}_[a-z]{2,20}$")
_lock = threading.Lock()
_cached = None


class Unavailable(Exception):
    pass


def reset() -> None:
    global _cached
    _cached = None


def _engine():
    global _cached
    with _lock:
        if _cached is None:
            from kokoro_onnx import Kokoro

            folder = models.path(MODEL)
            _cached = Kokoro(str(folder / "kokoro-v1.0.onnx"), str(folder / "voices-v1.0.bin"))
        return _cached


def _trim(text: str) -> str:
    clean = " ".join(text.split())
    if len(clean) <= MAX_CHARS:
        return clean
    cut = clean[:MAX_CHARS]
    stop = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    if stop > MAX_CHARS // 2:
        return cut[:stop + 1]
    return cut[:cut.rfind(" ")] if " " in cut else cut


def _voice(engine, wanted: str | None) -> str:
    if not wanted or not VOICE.match(wanted):
        return DEFAULT_VOICE
    known = getattr(engine, "get_voices", None)
    if known is not None:
        try:
            if wanted not in known():
                return DEFAULT_VOICE
        except Exception:
            return DEFAULT_VOICE
    return wanted


def synthesize(text: str, voice: str | None = DEFAULT_VOICE) -> tuple[bytes, int]:
    """Return WAV bytes and the sample rate for the spoken text."""
    spoken = _trim(text)
    if not spoken:
        raise ValueError("Nothing to say")
    try:
        engine = _engine()
        chosen = _voice(engine, voice)
        samples, rate = engine.create(spoken, voice=chosen, speed=1.0, lang="en-gb" if chosen[:1] == "b" else "en-us")
    except Unavailable:
        raise
    except Exception as exc:
        raise Unavailable(f"The voice is unavailable: {exc}") from exc
    import numpy

    pcm = (numpy.clip(numpy.asarray(samples, dtype=numpy.float32), -1.0, 1.0) * 32767).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(int(rate))
        output.writeframes(pcm.tobytes())
    return buffer.getvalue(), int(rate)
