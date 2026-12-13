"""Puts the backend on the import path: the gesture reader lives in app.perception, as the one copy."""
import sys
from pathlib import Path

BACKEND = str(Path(__file__).resolve().parents[2] / "backend")
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)
