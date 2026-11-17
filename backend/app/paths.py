"""Where JARVIS keeps its local data."""
from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    root = os.environ.get("JARVIS_DATA_DIR")
    path = Path(root) if root else Path(os.environ.get("LOCALAPPDATA", Path.home())) / "JARVIS"
    path.mkdir(parents=True, exist_ok=True)
    return path


def subdir(name: str) -> Path:
    path = data_dir() / name
    path.mkdir(parents=True, exist_ok=True)
    return path
