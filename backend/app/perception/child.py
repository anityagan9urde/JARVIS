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

log = logging.getLogger(__name__)

STATE_EVERY_S = 0.5          # decide the face state twice a second, not every frame
IDENTITY_EVERY_S = 20.0      # check who it is when a face appears, then this often
MAX_ERRORS = 20
SAVE_EVERY_S = 300.0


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


# ---------------------------------------------------------------- the real parts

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


def real_parts() -> Parts:
    import cv2
    from moodmusic.vision.camera import CameraSource
    from moodmusic.vision.emotion import HSEmotionModel
    from moodmusic.vision.face import FaceTracker
    from moodmusic.vision.quality import assess_quality

    def emotion(path):
        _ensure_emotion_model(path)
        return HSEmotionModel()

    def encode(frame) -> bytes:
        ok, data = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        return data.tobytes() if ok else b""

    return Parts(
        camera=CameraSource, tracker=lambda path: FaceTracker(path), emotion=emotion,
        identity=Identity, stage=MoodStage, quality=assess_quality, encode=encode,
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

    camera = tracker = emotion = identity = None
    identity_failed = False
    stage = parts.stage(config)
    paused = False
    last = {"status": None, "face": None, "quality": None}
    last_frame = None
    next_identity = 0.0
    enrolling: dict | None = None
    errors = 0
    retry_at = 0.0

    def release():
        nonlocal camera
        if camera is not None:
            try:
                camera.release()
            except Exception:
                log.exception("Releasing the camera failed")
        camera = None

    def status(value: str):
        if value != last["status"]:
            last["status"] = value
            emit({"kind": "status", "camera": value})

    emit({"kind": "started"})
    try:
        while True:
            t = clock()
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
                elif name == "calibrate":
                    stage.start_calibration()
                    emit({"kind": "calibration", "progress": 0.0})
                elif name == "force":
                    from moodmusic.mood.states import FaceState

                    mood = stage.force(FaceState(argument), t)
                    emit({"kind": "mood", "mood": mood, "view": _mood_view(mood, t)})
                elif name == "hold":
                    stage.set_hold(float(argument))
            if stop:
                break
            if paused:
                sleep(0.1)
                continue

            # Build what is missing, retrying a busy camera or a failed model.
            if camera is None or tracker is None or emotion is None:
                if t < retry_at:
                    sleep(0.1)
                    continue
                try:
                    if camera is None:
                        camera = parts.camera(int(config.get("camera_index", 0)))
                    if tracker is None:
                        tracker = parts.tracker(models.get("face_landmarker"))
                    if emotion is None:
                        emotion = parts.emotion(models.get("emotion"))
                except Exception as exc:
                    log.warning("Perception setup failed: %s", exc)
                    status("unavailable" if camera is None else "model_failed")
                    retry_at = t + retry_s
                    continue
                if identity is None and parts.identity is not None and not identity_failed:
                    # Recognising the owner is a bonus: without it, every face counts as the owner.
                    try:
                        identity = parts.identity(models)
                    except Exception as exc:
                        log.warning("Face recognition is unavailable: %s", exc)
                        identity_failed = True

            try:
                frame = camera.read()
                status(getattr(camera, "status", "ok"))
                if frame is None:
                    sleep(0.1)
                    continue
                last_frame = frame
                observation = tracker.process(frame, int(t * 1000))
                face = observation.face_count > 0
                if face != last["face"]:
                    last["face"] = face
                    emit({"kind": "presence", "face": face, "faces": observation.face_count})
                if face and observation.bbox is not None and observation.image_size:
                    x, y, w, h = observation.bbox
                    width, height = observation.image_size
                    emit({"kind": "look", "x": round((x + w / 2) / width, 4), "y": round((y + h / 2) / height, 4)})

                if identity is not None and (face or enrolling):
                    if enrolling is not None:
                        sample = identity.embed(frame) if face else None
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
                        sample = identity.embed(frame)
                        if sample:
                            matched, score = identity_logic.match(sample, owner)
                            emit({"kind": "identity", "owner": matched, "score": score})
                            next_identity = t + IDENTITY_EVERY_S
                elif enrolling is not None and t >= enrolling["until"]:
                    emit({"kind": "enrolled", "ok": False, "detail": "Face recognition is not available, so I could not learn your face."})
                    enrolling = None
                if not face:
                    next_identity = 0.0  # check again as soon as a face returns

                quality = parts.quality(frame, observation)
                if quality != last["quality"]:
                    last["quality"] = quality
                    emit({"kind": "quality", "ok": quality.ok, "issue": quality.issue})
                if not quality.ok or observation.bbox is None:
                    mood = stage.feed(FaceObservation(0), None, t)
                else:
                    raw = emotion.predict(crop_face(frame, observation.bbox))
                    if getattr(stage, "calibrating", False):
                        emit({"kind": "calibration", "progress": stage.calibrate(raw, t)})
                    mood = stage.feed(observation, raw, t)
                if mood is not None:
                    emit({"kind": "mood", "mood": mood, "view": _mood_view(mood, t)})
                errors = 0
            except Exception:
                errors += 1
                log.exception("Perception step failed")
                if errors >= MAX_ERRORS:
                    status("error")
                    release()
                    errors = 0
                    retry_at = t + retry_s

            remaining = 1.0 / fps - (clock() - t)
            if remaining > 0:
                sleep(remaining)
    finally:
        release()
        for closer in (getattr(tracker, "close", None), getattr(stage, "save", None)):
            if closer is not None:
                try:
                    closer()
                except Exception:
                    log.exception("Perception cleanup failed")
        emit({"kind": "stopped"})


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
