"""The perception process: camera, face, mood and identity, in a process of its own.

A native crash in MediaPipe or ONNX ends only this process; the worker restarts it.
Frames never leave this process except as one JPEG when the owner asks for it.
Everything else crosses to the worker as small events.

The mood logic is Mood Music's, ported from its Qt vision worker without the Qt.
"""
from __future__ import annotations

import logging
import queue
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import identity as identity_logic
from .gestures import Reader as GestureReader
from .gestures import Settings as GestureSettings
from .hand_shapes import Hand, largest

log = logging.getLogger(__name__)

STATE_EVERY_S = 0.5          # decide the face state twice a second, not every frame
IDENTITY_EVERY_S = 20.0      # check who it is when a face appears, then this often
MAX_ERRORS = 20
SAVE_EVERY_S = 300.0
BODY_EVERY_S = 1.0           # the health summary, once a second
POSE_EVERY_S = 0.5           # the body pose, twice a second
EYES_CLOSED = 0.3            # Mood Music's PERCLOS line
HEAD_DOWN_KEEP_S = 5.0       # a face lost after this long with eyes closed is a head on the desk
HEAD_DOWN_MAX_S = 120.0
PULSE_FPS = 30.0
PULSE_MOVE = 0.35            # share of the face width the face may drift before a frame is left out
PULSE_STRAYS = 15            # this many off-centre frames in a row (half a second) means you really moved
PULSE_MOVES = 3              # re-centre after a move; stop only after this many
LIVE_FPS = 15.0              # the live heart rate needs more frames than the mood logic
LIVE_WINDOW_S = 20.0
LIVE_MIN_S = 15.0            # the first estimate waits for this much steady video
LIVE_EVERY_S = 2.0
GESTURE_FPS = 20.0           # while a hand is up, only the hand tracker runs this fast
HAND_KEEP_S = 3.0            # ...and for this long after it goes


@dataclass
class Parts:
    """What the loop is built from. Tests pass fakes; the real ones load models."""
    camera: Callable[[int], Any]
    tracker: Callable[[str | None], Any]
    emotion: Callable[[str | None], Any]
    identity: Callable[[dict], Any] | None
    stage: Callable[[dict], Any]
    quality: Callable[[Any, Any], Any]
    encode: Callable[[Any], bytes]
    pose: Callable[[str | None], Any] | None = None
    stream: Callable[[str], Any] | None = None   # a network camera, by its rtsp:// address
    brighten: Callable[[Any], tuple] | None = None   # lifts a dim picture for the face models; see light.py
    blind: Callable[[Any], bool] | None = None        # a covered lens; see light.py
    hands: Callable[[str | None], Any] | None = None


# ---------------------------------------------------------------- the real parts

MOTION_EVERY_S = 1.0
SIGHT_HOLD_S = 1.0   # a covered or uncovered lens must hold this long before it is reported


class MotionMeter:
    """How much the picture changed since the last look, and where: cheap enough to run on every camera."""

    def __init__(self) -> None:
        self._previous = None

    def update(self, frame) -> tuple[float, float | None] | None:
        import cv2
        import numpy as np

        small = cv2.cvtColor(cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
        previous, self._previous = self._previous, small
        if previous is None:
            return None
        changed = np.abs(small - previous) > 25
        level = float(changed.mean())
        if level < 0.002:
            return 0.0, None
        columns = np.nonzero(changed)[1]
        return round(level, 4), round(float(columns.mean()) / 160.0, 3)


class StreamSource:
    """A network camera. A background reader keeps only the newest frame, so the detectors never fall behind.

    Its address holds the Camera Account password, so it is never logged or shown: describe() redacts it.
    """

    def __init__(self, url: str, capture_factory=None, retry_s: float = 5.0):
        import threading

        self._url = url
        self._factory = capture_factory or self._open
        self._retry_s = retry_s
        self._frame = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.status = "reconnecting"
        self._thread = threading.Thread(target=self._run, name="stream-reader", daemon=True)
        self._thread.start()

    @staticmethod
    def _open(url: str):
        import cv2

        capture = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return capture

    def describe(self) -> str:
        from ..room.tapo import redact

        return redact(self._url)

    def _run(self) -> None:
        while not self._stop.is_set():
            capture = None
            try:
                capture = self._factory(self._url)
                if not capture.isOpened():
                    self.status = "unavailable"
                else:
                    self.status = "ok"
                    failures = 0
                    while not self._stop.is_set():
                        ok, frame = capture.read()
                        if not ok or frame is None:
                            failures += 1
                            if failures >= 25:
                                break
                            self._stop.wait(0.02)
                            continue
                        failures = 0
                        with self._lock:
                            self._frame = frame
                    self.status = "reconnecting"
            except Exception as exc:
                from ..room.tapo import redact

                log.warning("The network camera failed: %s", redact(str(exc)))
                self.status = "unavailable"
            finally:
                if capture is not None:
                    try:
                        capture.release()
                    except Exception:
                        pass
            self._stop.wait(self._retry_s)

    def read(self):
        with self._lock:
            frame, self._frame = self._frame, None
        return frame

    def release(self) -> None:
        self._stop.set()


POSE_POINTS = {"nose": 0, "l_shoulder": 11, "r_shoulder": 12, "l_hip": 23, "r_hip": 24}


class PoseTracker:
    """MediaPipe Pose Landmarker (lite), video mode. Returns the few points the health checks use."""

    def __init__(self, model_path: str | None):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        if not model_path or not Path(model_path).is_file():
            raise FileNotFoundError("The pose model is missing")
        self._mp = mp
        options = vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)), running_mode=vision.RunningMode.VIDEO, num_poses=1,
        )
        self._landmarker = vision.PoseLandmarker.create_from_options(options)
        self._last_ts = -1

    def process(self, frame, timestamp_ms: int) -> dict:
        import cv2
        import numpy as np

        ts = max(int(timestamp_ms), self._last_ts + 1)
        self._last_ts = ts
        rgb = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        result = self._landmarker.detect_for_video(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb), ts)
        if not result.pose_landmarks:
            return {"visible": False, "points": {}}
        marks = result.pose_landmarks[0]
        return {"visible": True, "points": {
            name: [round(marks[index].x, 4), round(marks[index].y, 4), round(float(marks[index].visibility or 0.0), 3)]
            for name, index in POSE_POINTS.items()
        }}

    def close(self) -> None:
        self._landmarker.close()


class HandTracker:
    """MediaPipe Hand Landmarker, video mode. Returns each hand's 21 raw (x, y) points, at most two hands."""

    def __init__(self, model_path: str | None):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        if not model_path or not Path(model_path).is_file():
            raise FileNotFoundError("The hand model is missing")
        self._mp = mp
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)), running_mode=vision.RunningMode.VIDEO, num_hands=2,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        self._last_ts = -1

    def process(self, frame, timestamp_ms: int) -> list[list[tuple[float, float]]]:
        import cv2
        import numpy as np

        ts = max(int(timestamp_ms), self._last_ts + 1)
        self._last_ts = ts
        rgb = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        result = self._landmarker.detect_for_video(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb), ts)
        return [[(float(p.x), float(p.y)) for p in hand] for hand in (result.hand_landmarks or [])]

    def close(self) -> None:
        self._landmarker.close()


class GestureStage:
    """Raw hands in, small event dicts out: each gesture, and whether gestures are armed when that changes."""

    def __init__(self, settings: GestureSettings | None = None):
        self.reader = GestureReader(settings)
        self._hand_at = -1e9
        self._armed = False

    def _wrap(self, events, t: float) -> list[dict]:
        out = [{"kind": "gesture", "gesture": e.kind, "t": e.t, "detail": e.detail} for e in events]
        armed = self.reader.armed(t)
        if armed != self._armed:
            self._armed = armed
            out.append({"kind": "hands", "armed": armed})
        return out

    def feed(self, raw_hands, face: bool, t: float) -> list[dict]:
        hand = largest([Hand.from_raw(points) for points in raw_hands])
        if hand is not None:
            self._hand_at = t
        return self._wrap(self.reader.update(hand, face, t), t)

    def abort(self, t: float) -> list[dict]:
        return self._wrap(self.reader.abort(t), t)

    def active(self, t: float) -> bool:
        return t - self._hand_at <= HAND_KEEP_S or self.reader.state != "idle"


def wait_s(t: float, now: float, loop_every: float, next_full: float) -> float:
    """How long to sleep after a loop turn that began at t: until the next turn, but never past the next full step."""
    return max(0.0, min(t + loop_every, next_full) - now)


def intervals(fps: float, live: bool, gestures_active: bool) -> tuple[float, float]:
    """(seconds between full steps, seconds between loop turns). Only the hand tracker runs at the faster rate."""
    full = 1.0 / (max(fps, LIVE_FPS) if live else fps)
    return full, (min(full, 1.0 / GESTURE_FPS) if gestures_active else full)


# Face mesh points that outline skin with the strongest pulse: the forehead and both cheeks.
FOREHEAD = [10, 109, 67, 103, 104, 69, 108, 151, 337, 299, 333, 332, 297, 338, 9, 107, 66, 336, 296]
LEFT_CHEEK = [117, 118, 119, 100, 126, 142, 203, 206, 207, 187, 123, 50, 101, 36, 205]
RIGHT_CHEEK = [346, 347, 348, 329, 355, 371, 423, 426, 427, 411, 352, 280, 330, 266, 425]


def _mesh_skin(frame, landmarks) -> tuple[float, float, float] | None:
    import cv2
    import numpy as np

    height, width = frame.shape[:2]
    points = np.asarray(landmarks)[:, :2] * (width, height)
    mask = np.zeros((height, width), dtype=np.uint8)
    for region in (FOREHEAD, LEFT_CHEEK, RIGHT_CHEEK):
        hull = cv2.convexHull(points[region].astype(np.int32))
        cv2.fillConvexPoly(mask, hull, 255)
    if cv2.countNonZero(mask) < 50:
        return None
    blue, green, red, _ = cv2.mean(frame, mask=mask)
    return red, green, blue


def lock_camera(camera, on: bool) -> bool:
    """Hold exposure and white balance still during a pulse reading, then hand them back.

    Automatic exposure moves skin colour far more than a heartbeat does. Returns False when the camera
    offers no controls.
    """
    import cv2

    capture = getattr(camera, "_cap", None)
    if capture is None or not hasattr(capture, "set"):
        return False
    try:
        if on:
            capture.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
            capture.set(cv2.CAP_PROP_AUTO_WB, 0)
        else:
            capture.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.75)
            capture.set(cv2.CAP_PROP_AUTO_WB, 1)
    except Exception:
        log.warning("The camera would not change its automatic settings", exc_info=True)
        return False
    return True


def skin_colour(frame, bbox, landmarks=None) -> tuple[float, float, float] | None:
    """Mean red, green and blue of the forehead and both cheeks: from the face mesh when there is one, else the face box."""
    if landmarks is not None and len(landmarks) >= 468:
        found = _mesh_skin(frame, landmarks)
        if found is not None:
            return found
    x, y, w, h = bbox
    height, width = frame.shape[:2]
    regions = ((0.30, 0.70, 0.08, 0.25), (0.15, 0.35, 0.45, 0.65), (0.65, 0.85, 0.45, 0.65))
    totals, count = [0.0, 0.0, 0.0], 0
    for left, right, top, bottom in regions:
        x0, x1 = max(0, int(x + left * w)), min(width, int(x + right * w))
        y0, y1 = max(0, int(y + top * h)), min(height, int(y + bottom * h))
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        patch = frame[y0:y1, x0:x1].reshape(-1, 3)
        blue, green, red = patch.mean(axis=0)
        totals[0] += red
        totals[1] += green
        totals[2] += blue
        count += 1
    if not count:
        return None
    return totals[0] / count, totals[1] / count, totals[2] / count

class Identity:
    """Finds the largest face with YuNet and describes it with SFace."""

    def __init__(self, paths: dict):
        import cv2

        self._cv2 = cv2
        self._detector = cv2.FaceDetectorYN.create(str(paths["yunet"]), "", (320, 320), 0.8)
        self._recognizer = cv2.FaceRecognizerSF.create(str(paths["sface"]), "")

    def embed(self, frame) -> list[float] | None:
        height, width = frame.shape[:2]
        self._detector.setInputSize((width, height))
        _, faces = self._detector.detect(frame)
        if faces is None or len(faces) == 0:
            return None
        face = max(faces, key=lambda row: row[2] * row[3])
        aligned = self._recognizer.alignCrop(frame, face)
        return [float(value) for value in self._recognizer.feature(aligned).flatten()]


class MoodStage:
    """Mood Music's face-state logic: signals, rolling features, personal baselines, rules."""

    def __init__(self, config: dict):
        from moodmusic.config import HOLD_SECONDS
        from moodmusic.mood.baselines import load_baselines
        from moodmusic.mood.calibration import load_baseline
        from moodmusic.mood.features import FeatureTracker
        from moodmusic.mood.state_corrections import StateCorrections
        from moodmusic.mood.tracker import StateTracker

        data = {key: Path(value) for key, value in (config.get("data") or {}).items()}
        self._paths = data
        self.baseline = load_baseline(data.get("baseline"))
        self.baselines = load_baselines(data.get("baselines"))
        self.corrections = StateCorrections(data["corrections"]) if "corrections" in data else None
        self.tracker = StateTracker(HOLD_SECONDS.get(config.get("sensitivity", "normal"), HOLD_SECONDS["normal"]))
        self.features = FeatureTracker()
        if self.baselines.screen_center is not None:
            self.features.set_screen_center(*self.baselines.screen_center)
        self._previous = None
        self._next_state = None
        self._last_state = None
        self._next_save = None
        self._calibrator = None
        self._closed_since: float | None = None
        self._face_lost: float | None = None
        self._last_signals = None

    @property
    def calibrating(self) -> bool:
        return self._calibrator is not None

    def start_calibration(self, seconds: float = 20.0) -> None:
        from moodmusic.mood.calibration import Calibrator

        self._calibrator = Calibrator(duration_s=seconds)

    def feed(self, obs, reading, t: float):
        from moodmusic.mood.calibration import apply_baseline
        from moodmusic.mood.rules import decide, score_states
        from moodmusic.mood.states import FaceState
        from moodmusic.vision.signals import extract_signals

        if reading is not None and self.baseline is not None:
            reading = apply_baseline(reading, self.baseline)
        signals = extract_signals(obs, reading, self._previous)
        self._previous = signals if signals.face else None
        self.features.add(signals, t)
        self._track_eyes(signals, t)
        self._last_signals = signals
        if self._next_state is None:
            self._next_state, self._last_state, self._next_save = t + STATE_EVERY_S, t, t + SAVE_EVERY_S
            return None
        if t < self._next_state:
            return None
        self._next_state = t + STATE_EVERY_S
        features = self.features.features(t)
        normal = self.tracker.state.state == FaceState.FOCUSED and self._calibrator is None
        self.baselines.update(features, t - self._last_state, sample=normal)
        self._last_state = t
        if t >= self._next_save:
            self._next_save = t + SAVE_EVERY_S
            self.save()
        if self._calibrator is not None:
            return None
        bias = self.corrections.bias() if self.corrections else {}
        return self.tracker.update(decide(score_states(features, self.baselines, bias), self.tracker.state.state), features, t)

    def _track_eyes(self, signals, t: float) -> None:
        if signals.face:
            self._face_lost = None
            if signals.eye_open < EYES_CLOSED:
                self._closed_since = self._closed_since if self._closed_since is not None else t
            else:
                self._closed_since = None
            return
        self._face_lost = self._face_lost if self._face_lost is not None else t
        closed_before = self._closed_since is not None and self._face_lost - self._closed_since >= HEAD_DOWN_KEEP_S
        if not closed_before or t - self._face_lost > HEAD_DOWN_MAX_S:
            self._closed_since = None

    def body(self, t: float) -> dict:
        """What the health checks need, once a second. Numbers only."""
        features = self.features.features(t)
        signals = self._last_signals
        face = bool(signals is not None and signals.face)
        return {
            "face": face,
            "eyes_closed_s": round(t - self._closed_since, 1) if self._closed_since is not None else 0.0,
            "still_s": round(features.stillness_s, 1),
            "perclos": round(features.perclos_60s, 3),
            "yawns": int(features.yawns_240s),
            "long_closures": int(features.long_closures_90s),
            "blink_rate": round(features.blink_rate_per_min_60s, 1),
            "gaze_on": round(features.gaze_on_ratio_30s, 3),
            "away_hold_s": round(features.gaze_away_hold_s, 1),
            "brow": round(features.brow_down_30s, 3),
            "press": round(features.mouth_press_30s, 3),
            "pitch": round(signals.head_pitch, 1) if face else 0.0,
        }

    def calibrate(self, raw, t: float) -> float:
        """Add one reading to the calibration. Returns progress; 1.0 when finished."""
        from moodmusic.mood.calibration import Calibrator, save_baseline

        calibrator = self._calibrator
        calibrator.add(raw, t)
        if not calibrator.done:
            return calibrator.progress
        try:
            result = calibrator.result()
        except ValueError:
            self._calibrator = Calibrator(duration_s=20.0)
            return 0.0
        self._calibrator = None
        self.baseline = result
        if "baseline" in self._paths:
            save_baseline(result, self._paths["baseline"])
        self.baselines.calibrate_rest(self.features.features(t))
        centre = self.features.gaze_center(t, 20.0)
        self.baselines.screen_center = centre
        self.features.set_screen_center(*centre)
        self.save()
        return 1.0

    def force(self, state, t: float):
        if self.corrections is not None:
            try:
                self.corrections.record(predicted=self.tracker.state.state, actual=state)
            except Exception:
                log.exception("Recording a correction failed")
        return self.tracker.force(state, t)

    def set_hold(self, seconds: float) -> None:
        self.tracker.set_hold(seconds)

    def save(self) -> None:
        from moodmusic.mood.baselines import save_baselines

        try:
            save_baselines(self.baselines, self._paths.get("baselines"))
        except Exception:
            log.exception("Saving signal baselines failed")


def _ensure_emotion_model(path: str | None) -> None:
    """HSEmotion only looks in ~/.hsemotion. Put the pinned model there if it is missing."""
    if not path:
        return
    import shutil

    target = Path.home() / ".hsemotion" / Path(path).name
    if target.is_file() and target.stat().st_size == Path(path).stat().st_size:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    shutil.copyfile(path, temporary)
    temporary.replace(target)


def quiet_session_options():
    """ONNX Runtime on one thread that sleeps between frames.

    By default it starts a thread per core that spins while it waits. Next to MediaPipe's own
    threads that spinning cost about 11% of the whole processor; one quiet thread costs under 1%.
    """
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    options.add_session_config_entry("session.inter_op.allow_spinning", "0")
    return options


def _quiet_emotion(model):
    """Rebuild the emotion model's session with quiet options. Keeps the original if that fails."""
    try:
        import onnxruntime as ort

        recognizer = model._rec
        path = recognizer.ort_session._model_path
        recognizer.ort_session = ort.InferenceSession(path, sess_options=quiet_session_options(), providers=["CPUExecutionProvider"])
    except Exception:
        log.warning("Could not quieten the emotion model's threads", exc_info=True)
    return model


def real_parts() -> Parts:
    import cv2
    from moodmusic.vision.camera import CameraSource
    from moodmusic.vision.emotion import HSEmotionModel
    from moodmusic.vision.face import FaceTracker
    from moodmusic.vision.quality import assess_quality

    from . import light

    def emotion(path):
        _ensure_emotion_model(path)
        return _quiet_emotion(HSEmotionModel())

    def encode(frame) -> bytes:
        ok, data = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        return data.tobytes() if ok else b""

    return Parts(
        camera=CameraSource, tracker=lambda path: FaceTracker(path), emotion=emotion,
        identity=Identity, stage=MoodStage, quality=assess_quality, encode=encode, pose=PoseTracker, stream=StreamSource,
        brighten=light.brighten, blind=light.blind, hands=HandTracker,
    )


# ---------------------------------------------------------------- the loop

def _mood_view(mood, t: float) -> dict:
    return {
        "state": mood.state.value, "label": mood.state.label, "reason": mood.reason,
        "held_s": max(0.0, round(t - mood.since, 1)) if mood.since else 0.0, "valence": round(mood.valence, 3), "arousal": round(mood.arousal, 3),
    }


def run(config: dict, events, commands, parts: Parts | None = None, clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep) -> None:
    from moodmusic.vision.face import crop_face
    from moodmusic.vision.types import FaceObservation

    parts = parts or real_parts()
    emit = events.put
    models = config.get("models") or {}
    retry_s = float(config.get("retry_s", 10.0))
    fps = float(config.get("fps", 8.0))
    owner: list = list(config.get("owner") or [])
    gestures_on = bool(config.get("gestures"))
    hands = None
    hands_failed = False
    gesture_stage = GestureStage()
    next_full = 0.0

    camera = tracker = emotion = identity = pose = None
    identity_failed = pose_failed = False
    next_body = next_pose = 0.0
    pulse: dict | None = None
    live: dict | None = None
    locked = None   # the capture whose exposure is held still for a pulse reading
    room = config.get("profile") == "room"   # a room camera: presence, pose and motion, no mood or identity
    stage = None if room else parts.stage(config)
    motion = MotionMeter() if room else None
    next_motion = 0.0
    paused = False
    last = {"status": None, "face": None, "quality": None}
    sight = {"blind": False, "candidate": False, "since": 0.0}   # a covered lens, held a moment before it counts
    last_frame = None
    next_identity = 0.0
    enrolling: dict | None = None
    errors = 0
    retry_at = 0.0

    def release():
        nonlocal camera, locked
        if camera is not None and locked is not None:
            lock_camera(camera, False)
        locked = None
        if camera is not None:
            try:
                camera.release()
            except Exception:
                log.exception("Releasing the camera failed")
        camera = None

    def emit_all(items):
        for item in items:
            emit(item)

    def status(value: str):
        if value != last["status"]:
            last["status"] = value
            emit({"kind": "status", "camera": value})

    emit({"kind": "started"})
    try:
        while True:
            t = clock()
            full_every, loop_every = intervals(fps, live is not None, gestures_on and hands is not None and gesture_stage.active(t))
            # Commands first: they are how the worker steers this process.
            stop = False
            while True:
                try:
                    command = commands.get_nowait()
                except queue.Empty:
                    break
                name, argument = command[0], (command[1] if len(command) > 1 else None)
                if name == "stop":
                    stop = True
                elif name == "pause":
                    paused = True
                    emit_all(gesture_stage.abort(t))   # never leave Task View open
                    release()
                    last_frame = None
                    status("paused")
                elif name == "resume":
                    paused = False
                    last["status"] = None
                elif name == "fps":
                    fps = max(1.0, min(30.0, float(argument)))
                elif name == "frame":
                    emit({"kind": "frame", "id": argument, "jpeg": parts.encode(last_frame) if last_frame is not None else None})
                elif name == "owner":
                    owner = list(argument or [])
                    next_identity = 0.0
                elif name == "recheck":
                    next_identity = 0.0
                elif name == "enroll":
                    enrolling = {"until": t + float(argument), "samples": []}
                elif name == "calibrate" and stage is not None:
                    stage.start_calibration()
                    emit({"kind": "calibration", "progress": 0.0})
                elif name == "force" and stage is not None:
                    from moodmusic.mood.states import FaceState

                    mood = stage.force(FaceState(argument), t)
                    emit({"kind": "mood", "mood": mood, "view": _mood_view(mood, t)})
                elif name == "hold" and stage is not None:
                    stage.set_hold(float(argument))
                elif name == "live_pulse":
                    live = (live or new_live_pulse()) if argument else None
                elif name == "gestures":
                    gestures_on = bool(argument)
                    if gestures_on:
                        hands_failed = False   # one more try each time they are turned on
                    else:
                        emit_all(gesture_stage.abort(t))
                elif name == "vitals":
                    emit_all(gesture_stage.abort(t))   # the burst stops hand tracking; never leave Task View open
                    pulse = {"until": t + float(argument), "samples": [], "centre": None, "lost": None}
            if stop:
                break
            if paused:
                sleep(0.1)
                continue

            # Build what is missing, retrying a busy camera or a failed model.
            if camera is None or tracker is None or (emotion is None and not room):
                if t < retry_at:
                    sleep(0.1)
                    continue
                try:
                    if camera is None:
                        url = config.get("camera_url")
                        camera = parts.stream(url) if url and parts.stream is not None else parts.camera(int(config.get("camera_index", 0)))
                    if tracker is None:
                        tracker = parts.tracker(models.get("face_landmarker"))
                    if emotion is None and not room:
                        emotion = parts.emotion(models.get("emotion"))
                except Exception as exc:
                    log.warning("Perception setup failed: %s", exc)
                    status("unavailable" if camera is None else "model_failed")
                    retry_at = t + retry_s
                    continue
                if identity is None and parts.identity is not None and not identity_failed and not room:
                    # Recognising the owner is a bonus: without it, every face counts as the owner.
                    try:
                        identity = parts.identity(models)
                    except Exception as exc:
                        log.warning("Face recognition is unavailable: %s", exc)
                        identity_failed = True
                if pose is None and parts.pose is not None and not pose_failed:
                    # Posture and falls are extras too: a missing pose model disables only them.
                    try:
                        pose = parts.pose(models.get("pose"))
                    except Exception as exc:
                        log.warning("Body pose is unavailable: %s", exc)
                        pose_failed = True

            if gestures_on and hands is None and not hands_failed:
                # Gestures are an extra: a missing hand model turns off only them.
                try:
                    if parts.hands is None:
                        raise RuntimeError("Hand tracking is not available")
                    hands = parts.hands(models.get("hand"))
                    emit({"kind": "gestures", "available": True})
                except Exception as exc:
                    log.warning("Hand gestures are unavailable: %s", exc)
                    hands_failed = True
                    emit({"kind": "gestures", "available": False})

            try:
                frame = camera.read()
                status(getattr(camera, "status", "ok"))
                if frame is None:
                    if gestures_on and hands is not None:
                        emit_all(gesture_stage.feed([], last["face"] is True, t))   # no picture is no hand: Task View closes
                    sleep(0.1)
                    continue
                last_frame = frame
                if parts.blind is not None:
                    covered = bool(parts.blind(frame))
                    if covered != sight["candidate"]:
                        sight["candidate"], sight["since"] = covered, t
                    if covered != sight["blind"] and t - sight["since"] >= SIGHT_HOLD_S:
                        sight["blind"] = covered
                        emit({"kind": "sight", "blind": covered})
                wanted = live is not None or pulse is not None
                capture = getattr(camera, "_cap", None)
                if wanted and capture is not None and locked is not capture:
                    lock_camera(camera, True)
                    locked = capture
                elif not wanted and locked is not None:
                    lock_camera(camera, False)
                    locked = None
                if gestures_on and hands is not None and pulse is None:
                    try:
                        emit_all(gesture_stage.feed(hands.process(frame, int(t * 1000)), last["face"] is True, t))
                    except Exception:
                        log.exception("Hand tracking failed; gestures are off until they are turned on again")
                        emit_all(gesture_stage.abort(t))
                        hands, hands_failed = None, True
                        emit({"kind": "gestures", "available": False})
                    if pulse is None and t < next_full:
                        # Between full steps only the hand tracker runs; face, mood and pose keep their own rate.
                        remaining = wait_s(t, clock(), loop_every, next_full)
                        if remaining > 0:
                            sleep(remaining)
                        continue
                next_full = t + full_every
                # The face models see a brightened picture in a dim room; the pulse keeps the camera's own colours.
                seen, lit = parts.brighten(frame) if parts.brighten is not None else (frame, None)
                observation = tracker.process(seen, int(t * 1000))
                face = observation.face_count > 0

                if pulse is not None:
                    # A pulse burst: only the face box and skin colour, as fast as the camera allows.
                    result = _pulse_step(pulse, frame, observation, t)
                    if result is not None:
                        emit(result)
                        pulse = None
                    else:
                        remaining = 1.0 / PULSE_FPS - (clock() - t)
                        if remaining > 0:
                            sleep(remaining)
                        continue

                if face != last["face"]:
                    last["face"] = face
                    emit({"kind": "presence", "face": face, "faces": observation.face_count})
                if face and observation.bbox is not None and observation.image_size:
                    x, y, w, h = observation.bbox
                    width, height = observation.image_size
                    emit({"kind": "look", "x": round((x + w / 2) / width, 4), "y": round((y + h / 2) / height, 4)})

                if identity is not None and (face or enrolling):
                    if enrolling is not None:
                        sample = identity.embed(seen) if face else None
                        if sample:
                            enrolling["samples"].append(sample)
                        if t >= enrolling["until"]:
                            try:
                                kept = identity_logic.condense(enrolling["samples"])
                                emit({"kind": "enrolled", "ok": True, "embeddings": kept})
                                owner = kept
                                next_identity = 0.0
                            except ValueError as exc:
                                emit({"kind": "enrolled", "ok": False, "detail": str(exc)})
                            enrolling = None
                    elif owner and t >= next_identity:
                        sample = identity.embed(seen)
                        if sample:
                            matched, score = identity_logic.match(sample, owner)
                            emit({"kind": "identity", "owner": matched, "score": score})
                            next_identity = t + IDENTITY_EVERY_S
                elif enrolling is not None and t >= enrolling["until"]:
                    emit({"kind": "enrolled", "ok": False, "detail": "Face recognition is not available, so I could not learn your face."})
                    enrolling = None
                if not face:
                    next_identity = 0.0  # check again as soon as a face returns

                if room:
                    # A room camera: presence (above), pose (below) and motion. No mood, no body summary.
                    if t >= next_motion:
                        next_motion = t + MOTION_EVERY_S
                        moved = motion.update(frame)
                        if moved is not None:
                            emit({"kind": "motion", "level": moved[0], "x": moved[1]})
                    if pose is not None and t >= next_pose:
                        next_pose = t + POSE_EVERY_S
                        emit({"kind": "pose", **pose.process(seen, int(t * 1000))})
                    errors = 0
                    remaining = 1.0 / fps - (clock() - t)
                    if remaining > 0:
                        sleep(remaining)
                    continue
                if lit is not None:
                    from .light import judge

                    quality = judge(parts.quality, frame, seen, observation, lit)
                else:
                    quality = parts.quality(frame, observation)
                dim = bool(lit is not None and lit.dim)
                if (quality, dim) != last["quality"]:
                    last["quality"] = (quality, dim)
                    emit({"kind": "quality", "ok": quality.ok, "issue": quality.issue, "dim": dim})
                if live is not None:
                    # The pulse needs only a face and its skin. The picture-quality gate is for the mood model.
                    reading = _live_step(live, frame, observation, t)
                    if reading is not None:
                        emit(reading)
                if not quality.ok or observation.bbox is None:
                    mood = stage.feed(FaceObservation(0), None, t)
                else:
                    raw = emotion.predict(crop_face(seen, observation.bbox))
                    if getattr(stage, "calibrating", False):
                        emit({"kind": "calibration", "progress": stage.calibrate(raw, t)})
                    mood = stage.feed(observation, raw, t)
                if mood is not None:
                    emit({"kind": "mood", "mood": mood, "view": _mood_view(mood, t)})
                body = getattr(stage, "body", None)
                if body is not None and t >= next_body:
                    next_body = t + BODY_EVERY_S
                    # Presence comes from the face detector: too dark to read the eyes is not nobody there.
                    emit({"kind": "body", **body(t), "face": face, "readable": bool(quality.ok)})
                if pose is not None and t >= next_pose:
                    next_pose = t + POSE_EVERY_S
                    emit({"kind": "pose", **pose.process(seen, int(t * 1000))})
                errors = 0
            except Exception:
                errors += 1
                log.exception("Perception step failed")
                if errors >= MAX_ERRORS:
                    emit_all(gesture_stage.abort(t))
                    status("error")
                    release()
                    errors = 0
                    retry_at = t + retry_s

            remaining = wait_s(t, clock(), loop_every, next_full)
            if remaining > 0:
                sleep(remaining)
    finally:
        try:
            emit_all(gesture_stage.abort(clock()))   # never leave Task View open
        except Exception:
            log.exception("Ending the gestures failed")
        release()
        for closer in (getattr(tracker, "close", None), getattr(pose, "close", None), getattr(hands, "close", None),
                       getattr(stage, "save", None)):
            if closer is not None:
                try:
                    closer()
                except Exception:
                    log.exception("Perception cleanup failed")
        emit({"kind": "stopped"})


def _pulse_step(pulse: dict, frame, observation, t: float) -> dict | None:
    """Add one frame to a pulse burst. Returns the finished vitals event, or None to keep going."""
    from ..health import rppg

    def finish(detail: str = "") -> dict:
        samples = pulse["samples"]
        reading = rppg.consensus(samples) if not detail else None
        span = (samples[-1][0] - samples[0][0]) if len(samples) > 1 else 0.0
        if reading is None and not detail:
            detail = "Not enough steady video to read a pulse. Sit still, facing the camera, in good light."
        return {"kind": "vitals", "bpm": None if reading is None else round(reading.bpm, 1),
                "quality": 0.0 if reading is None else reading.quality, "seconds": round(span, 1),
                "fps": round((len(samples) - 1) / span, 1) if span > 0 else 0.0, "detail": detail}

    if observation.face_count and observation.bbox is not None:
        pulse["lost"] = None
        x, y, w, h = observation.bbox
        centre = (x + w / 2, y + h / 2)
        if pulse["centre"] is None:
            pulse["centre"] = centre
        if max(abs(centre[0] - pulse["centre"][0]), abs(centre[1] - pulse["centre"][1])) > PULSE_MOVE * max(w, 1):
            # An odd frame is left out. Many in a row means you moved. Early on, the anchor itself was the odd one.
            pulse["strays"] = pulse.get("strays", 0) + 1
            if len(pulse["samples"]) < 5:
                pulse["centre"], pulse["strays"] = centre, 0
                pulse["samples"].clear()
            elif pulse["strays"] >= PULSE_STRAYS:
                # A real shift: follow the face and carry on. The agreement check drops the disturbed stretch.
                pulse["moves"] = pulse.get("moves", 0) + 1
                if pulse["moves"] >= PULSE_MOVES:
                    return finish("You moved, so the reading stopped. Keep still for 30 seconds and try again.")
                pulse["centre"], pulse["strays"] = centre, 0
        else:
            pulse["strays"] = 0
            colour = skin_colour(frame, observation.bbox, getattr(observation, "landmarks", None))
            if colour is not None:
                pulse["samples"].append((t, *colour))
    else:
        pulse["lost"] = pulse["lost"] if pulse["lost"] is not None else t
        if t - pulse["lost"] > 3.0:
            return finish("I lost sight of your face, so the reading stopped.")
    if t >= pulse["until"]:
        return finish()
    return None


def new_live_pulse() -> dict:
    from collections import deque

    return {"samples": deque(), "centre": None, "next": None, "last": None}


def _live_step(live: dict, frame, observation, t: float) -> dict | None:
    """The continuous heart rate: a rolling window of skin colour, estimated every two seconds."""
    from ..health import rppg

    if not observation.face_count or observation.bbox is None:
        return None
    x, y, w, h = observation.bbox
    centre = (x + w / 2, y + h / 2)
    samples = live["samples"]
    if live["centre"] is not None and max(abs(centre[0] - live["centre"][0]), abs(centre[1] - live["centre"][1])) > PULSE_MOVE * max(w, 1):
        samples.clear()  # a real move spoils the window: start it again
        live["centre"], live["next"] = centre, None
        return None
    previous = live["centre"]
    live["centre"] = centre if previous is None else (previous[0] * 0.9 + centre[0] * 0.1, previous[1] * 0.9 + centre[1] * 0.1)
    colour = skin_colour(frame, observation.bbox, getattr(observation, "landmarks", None))
    if colour is None:
        return None
    samples.append((t, *colour))
    while samples and t - samples[0][0] > LIVE_WINDOW_S:
        samples.popleft()
    if t - samples[0][0] < LIVE_MIN_S:
        return None
    if live["next"] is None:
        live["next"] = t
    if t < live["next"]:
        return None
    live["next"] = t + LIVE_EVERY_S
    reading = rppg.estimate(list(samples), live.get("last"))
    if reading is not None and reading.quality >= 0.18:
        live["last"] = reading.bpm
    span = samples[-1][0] - samples[0][0]
    return {"kind": "pulse_live", "bpm": None if reading is None else round(reading.bpm, 1),
            "quality": 0.0 if reading is None else reading.quality, "fps": round((len(samples) - 1) / span, 1) if span else 0.0}


def child_main(config: dict, events, commands) -> None:
    """Entry point of the separate process."""
    import faulthandler
    import sys

    logging.basicConfig(level=logging.INFO, format="perception %(levelname)s %(message)s", stream=sys.stderr)
    faulthandler.enable()
    try:
        import psutil

        # Below normal priority: the owner's own work always comes first.
        psutil.Process().nice(getattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS", 10))
    except Exception:
        pass
    run(config, events, commands)
