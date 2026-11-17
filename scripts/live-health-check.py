"""Run the real perception process and the health module on the real webcam, and report.

Usage: .venv312\\Scripts\\python.exe scripts/live-health-check.py [camera_index]
Checks that body summaries and the body pose arrive, runs one 30 second pulse reading,
and measures the camera process's CPU use. Uses a throwaway database. Frames stay in memory.
"""
import base64
import os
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
from app.health import store  # noqa: E402
from app.health.module import HealthModule  # noqa: E402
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
        store.setup(connection)

    started = time.perf_counter()
    paths = {
        "face_landmarker": str(models.path("face-landmarker") / "face_landmarker.task"),
        "emotion": str(models.path("emotion-enet-b0") / "enet_b0_8_va_mtl.onnx"),
        "yunet": str(models.path("face-identity") / "face_detection_yunet_2023mar.onnx"),
        "sface": str(models.path("face-identity") / "face_recognition_sface_2021dec.onnx"),
        "pose": str(models.path("pose-landmarker") / "pose_landmarker_lite.task"),
    }
    print(f"models ready in {time.perf_counter() - started:.1f}s")

    camera = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    seen = {"kinds": {}, "bodies": [], "poses": [], "vitals": []}
    perception = manager.Perception(connect, config=lambda: {"camera_index": camera, "fps": 8, "models": paths, "data": {}})
    health = HealthModule(connect, measure_pulse=perception.measure_pulse)

    def listen(kind, event):
        seen["kinds"][kind] = seen["kinds"].get(kind, 0) + 1
        if kind == "body":
            seen["bodies"].append(event)
        elif kind == "pose":
            seen["poses"].append(event)
        elif kind == "vitals":
            seen["vitals"].append(event)
        elif kind == "quality" and not event["ok"]:
            seen.setdefault("quality", []).append(event["issue"])

    perception.listeners.append(listen)
    perception.listeners.append(health.on_perception)
    with connect() as connection:
        perception.set_enabled(connection, True)
    perception.start()

    deadline = time.monotonic() + 90
    while time.monotonic() < deadline and perception.snapshot()["camera"] != "ok":
        time.sleep(0.5)
    state = perception.snapshot()
    print("camera:", state["camera"], "pid", state["pid"])
    if state["camera"] != "ok":
        perception.stop()
        print("HEALTH CHECK FAILED: the camera did not start")
        return 1

    child = psutil.Process(state["pid"])
    child.cpu_percent(None)
    for _ in range(20):
        time.sleep(1)
        health.tick()
    cpu = child.cpu_percent(None) / psutil.cpu_count()
    memory = child.memory_info().rss / 2**20
    print(f"steady: {cpu:.2f}% of the whole CPU, {memory:.0f} MB")

    print("pulse: measuring for 30 seconds. Sit still, facing the camera.")
    perception.measure_pulse(30.0)
    child.cpu_percent(None)
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline and not seen["vitals"]:
        time.sleep(0.5)
        health.tick()
    burst_cpu = child.cpu_percent(None) / psutil.cpu_count()
    print(f"during the pulse burst: {burst_cpu:.2f}% of the whole CPU")

    for _ in range(5):
        time.sleep(1)
        health.tick()
    perception.stop()

    faces = sum(1 for body in seen["bodies"] if body["face"])
    visible = [pose for pose in seen["poses"] if pose["visible"]]
    print("events:", dict(sorted(seen["kinds"].items())))
    print(f"body summaries: {len(seen['bodies'])}, with a face: {faces}")
    if seen["bodies"]:
        last = seen["bodies"][-1]
        print("last body:", {key: last[key] for key in ("face", "eyes_closed_s", "still_s", "blink_rate", "perclos", "gaze_on", "pitch")})
    print(f"pose readings: {len(seen['poses'])}, upper body visible: {len(visible)}")
    if visible:
        points = visible[-1]["points"]
        print("last pose:", {name: points[name] for name in ("nose", "l_shoulder", "r_shoulder") if name in points})
    print("picture problems:", sorted(set(seen.get("quality", []))) or "none")
    print("pulse:", seen["vitals"][0] if seen["vitals"] else "no answer")
    view = health.snapshot()
    print("health present:", view["present"], "pulse kept:", view["pulse"], "note:", view["pulse_note"] or "-")

    problems = []
    if seen["kinds"].get("look", 0) > 20 and faces == 0:
        problems.append("the camera saw a face but no body summary did")
    if len(seen["bodies"]) < 15:
        problems.append("too few body summaries")
    if not seen["poses"]:
        problems.append("no pose readings")
    if not seen["vitals"]:
        problems.append("the pulse burst never answered")
    if seen["kinds"].get("mood", 0) == 0:
        problems.append("no moods")
    if problems:
        print("HEALTH CHECK FAILED:", "; ".join(problems))
        return 1
    print("HEALTH CHECK PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
