"""Hearing: local speech-to-text, on the GPU when it can be, on the CPU when it cannot."""
from __future__ import annotations

import io
import logging
import os
import sysconfig
import threading
from pathlib import Path

from . import models

MODEL = "whisper-small-en"
_lock = threading.Lock()
_state: dict = {"model": None, "device": None}
_dll_handles: list = []


def reset() -> None:
    _state.update(model=None, device=None)


def _whisper_class():
    from faster_whisper import WhisperModel

    return WhisperModel


def _add_cuda_dirs() -> None:
    """Let the speech engine find the CUDA libraries that pip installed."""
    if _dll_handles or os.name != "nt":
        return
    root = Path(sysconfig.get_paths()["purelib"]) / "nvidia"
    for folder in sorted(root.glob("*/bin")) if root.is_dir() else []:
        try:
            _dll_handles.append(os.add_dll_directory(str(folder)))
            os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")
        except OSError:
            continue


def _attempts() -> list[tuple[str, str]]:
    if os.environ.get("JARVIS_STT_DEVICE", "auto").lower() == "cpu":
        return [("cpu", "int8")]
    return [("cuda", "float16"), ("cpu", "int8")]


def load(only_cpu: bool = False):
    with _lock:
        if _state["model"] is not None and not (only_cpu and _state["device"] != "cpu"):
            return _state["model"]
        folder = models.path(MODEL)
        cls = _whisper_class()
        last: Exception | None = None
        for device, compute in ([("cpu", "int8")] if only_cpu else _attempts()):
            try:
                if device == "cuda":
                    _add_cuda_dirs()
                _state.update(model=cls(str(folder), device=device, compute_type=compute), device=device)
                return _state["model"]
            except Exception as exc:  # a missing GPU library must not stop transcription
                last = exc
                logging.warning("Speech model could not start on %s: %s", device, exc)
        raise RuntimeError(f"The speech model could not start: {last}")


def info() -> dict:
    return {"device": _state["device"], "model": MODEL, "loaded": _state["model"] is not None}


def _run(model, audio: bytes) -> str:
    segments, _ = model.transcribe(io.BytesIO(audio), beam_size=3, vad_filter=True)
    return " ".join(segment.text.strip() for segment in segments).strip()


def transcribe(audio: bytes) -> str:
    model = load()
    try:
        return _run(model, audio)
    except RuntimeError as exc:
        if _state["device"] != "cuda":
            raise
        # Some GPU library problems only show up on first use. Fall back once.
        logging.warning("GPU transcription failed, retrying on CPU: %s", exc)
        return _run(load(only_cpu=True), audio)
