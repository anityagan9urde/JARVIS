"""Run the real perception process on the real webcam for about a minute and report.

Usage: .venv312\\Scripts\\python.exe scripts/live-perception-check.py [camera_index]
Uses a throwaway database and copies of any Mood Music baselines. Frames stay in memory.
"""
import base64
import os
import shutil
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("JARVIS_DATA_DIR", temp.name)
os.environ.setdefault("JARVIS_VAULT_KEY", base64.b64encode(os.urandom(32)).decode())
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import psutil  # noqa: E402

from app import models, vault  # noqa: E402
from app.perception import manager  # noqa: E402


def main() -> int:
    import sqlite3

    database = Path(temp.name) / "check.sqlite3"

    @contextmanager
    def connect():
        connection = sqlite3.connect(database)
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    with connect() as connection:
        vault.setup(connection)

    started = time.perf_counter()
    paths = {
        "face_landmarker": str(models.path("face-landmarker") / "face_landmarker.task"),
        "emotion": str(models.path("emotion-enet-b0") / "enet_b0_8_va_mtl.onnx"),
        "yunet": str(models.path("face-identity") / "face_detection_yunet_2023mar.onnx"),
        "sface": str(models.path("face-identity") / "face_recognition_sface_2021dec.onnx"),
    }
    print(f"models ready in {time.perf_counter() - started:.1f}s")

    data = {}
    old = Path(os.environ.get("LOCALAPPDATA", "")) / "MoodMusic" / "MoodMusic"
    for key, name in (("baseline", "baseline.json"), ("baselines", "signal_baselines.json")):
        if (old / name).is_file():
            shutil.copyfile(old / name, Path(temp.name) / name)
            data[key] = str(Path(temp.name) / name)
    data["corrections"] = str(Path(temp.name) / "state_corrections.jsonl")
    print("baselines carried over:", sorted(key for key in data if key != "corrections"))

    camera = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    seen = {"kinds": {}, "moods": [], "statuses": [], "identity": []}

    perception = manager.Perception(connect, config=lambda: {"camera_index": camera, "fps": 8, "models": paths, "data": data})

    def listen(kind, event):
        seen["kinds"][kind] = seen["kinds"].get(kind, 0) + 1
        if kind == "mood":
            seen["moods"].append(event["view"]["label"] + ": " + event["view"]["reason"])
        if kind == "status":
            seen["statuses"].append(event["camera"])
        if kind == "identity":
            seen["identity"].append(event["score"])

    perception.listeners.append(listen)
    with connect() as connection:
        perception.set_enabled(connection, True)
    perception.start()

    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and perception.snapshot()["camera"] != "ok":
        time.sleep(0.5)
    state = perception.snapshot()
    print("camera:", state["camera"], "pid", state["pid"])
    if state["camera"] != "ok":
        perception.stop()
        print("PERCEPTION CHECK FAILED: the camera did not start")
        return 1

    child = psutil.Process(state["pid"])
    child.cpu_percent(None)
    time.sleep(30)
    cpu = child.cpu_percent(None) / psutil.cpu_count()
    memory = child.memory_info().rss / 1024 / 1024
    state = perception.snapshot()
    print(f"perception process: {cpu:.2f}% of the whole CPU, {memory:.0f} MB of memory")
    print("face:", state["face"], "look:", state["look"], "quality:", state["quality"])
    print("mood now:", state["mood"])
    print("events:", seen["kinds"])
    print("first moods:", seen["moods"][:3])

    jpeg = perception.frame()
    print("one frame on request:", len(jpeg or b""), "bytes, in memory only")

    if state["face"]:
        result = perception.enroll(seconds=6)
        print("enrolment:", result)
        time.sleep(3)
        print("identity checks:", seen["identity"][-3:], "owner:", perception.snapshot()["owner"])

    perception.pause()
    time.sleep(1.5)
    print("after pause, camera:", perception.snapshot()["camera"])
    perception.stop()
    print("after stop, process alive:", child.is_running() and child.status() != psutil.STATUS_ZOMBIE)
    ok = cpu < 5 and seen["kinds"].get("mood", 0) > 0 and jpeg
    print("PERCEPTION CHECK PASSED" if ok else "PERCEPTION CHECK FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
