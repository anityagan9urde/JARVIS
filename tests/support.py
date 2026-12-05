"""Shared test setup: one data directory and one worker app per test process."""
import atexit
import base64
import importlib
import os
import sys
import tempfile
from pathlib import Path

_temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
atexit.register(_temp.cleanup)

TOKEN = "test-token"
HEADERS = {"X-Jarvis-Token": TOKEN}
ROOT = Path(__file__).resolve().parents[1]

os.environ["JARVIS_DATA_DIR"] = _temp.name
os.environ["JARVIS_AUTH_TOKEN"] = TOKEN
os.environ["JARVIS_VAULT_KEY"] = base64.b64encode(bytes(range(32))).decode()
os.environ.pop("OLLAMA_HOST", None)
os.environ["JARVIS_BACKGROUND_FETCH"] = "0"  # tests never reach the network
os.environ["JARVIS_OLD_MOOD_MUSIC"] = os.path.join(_temp.name, "no-old-mood-music")  # never the owner's real Spotify app
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

_client = None


def worker():
    return importlib.import_module("app.main")


def client():
    global _client
    if _client is None:
        from fastapi.testclient import TestClient

        _client = TestClient(worker().app)
        _client.__enter__()
        atexit.register(lambda: _client.__exit__(None, None, None))
    return _client


def temp_path(name: str) -> Path:
    return Path(_temp.name) / name
