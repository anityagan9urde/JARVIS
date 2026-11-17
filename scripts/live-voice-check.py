"""Round trip on the real models: Kokoro speaks, Whisper listens, the words should match.

Usage: .venv312\\Scripts\\python.exe scripts/live-voice-check.py
Set JARVIS_MODELS_DIR to reuse models that are already downloaded.
"""
import os
import re
import sys
import tempfile
import time
from pathlib import Path

temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("JARVIS_DATA_DIR", temp.name)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import ledger, models, speech, tts  # noqa: E402

SENTENCE = "Good evening. The air quality in Mulund is moderate, and you have three tasks left today."


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def main() -> int:
    for name in ("kokoro-v1", "whisper-small-en"):
        started = time.perf_counter()
        models.path(name)
        print(f"{name}: verified in {time.perf_counter() - started:.1f}s")

    started = time.perf_counter()
    audio, rate = tts.synthesize(SENTENCE)
    first = time.perf_counter() - started
    started = time.perf_counter()
    audio, rate = tts.synthesize(SENTENCE)
    seconds_of_audio = (len(audio) - 44) / 2 / rate
    print(f"voice: {seconds_of_audio:.1f}s of audio at {rate} Hz; first call {first:.1f}s, warm call {time.perf_counter() - started:.2f}s")

    before = ledger.sample()["gpu"]
    started = time.perf_counter()
    heard = speech.transcribe(audio)
    first = time.perf_counter() - started
    started = time.perf_counter()
    heard = speech.transcribe(audio)
    after = ledger.sample()["gpu"]
    print(f"hearing: device {speech.info()['device']}; first call {first:.1f}s, warm call {time.perf_counter() - started:.2f}s")
    if before and after:
        print(f"GPU memory: {before['vram_used_mb']} MB before, {after['vram_used_mb']} MB after, of {after['vram_total_mb']} MB")
    print("said: ", SENTENCE)
    print("heard:", heard)

    expected, got = words(SENTENCE), set(words(heard))
    matched = sum(1 for word in expected if word in got) / len(expected)
    print(f"words matched: {matched:.0%}")
    ok = matched >= 0.85
    print("VOICE CHECK PASSED" if ok else "VOICE CHECK FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
