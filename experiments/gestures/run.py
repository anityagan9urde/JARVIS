"""Try the hand gestures on the webcam, and measure them.

Turn off watching in JARVIS first: only one program can hold the webcam. Run with JARVIS's Python:

    .venv312\\Scripts\\python.exe experiments\\gestures\\run.py practice [--only swipe|volume|window] [--select pointer|steps] [--camera N]
                                                                [--set name=value ...] [--record FILE]
    .venv312\\Scripts\\python.exe experiments\\gestures\\run.py watch --minutes N [--camera N]
                                                                [--set name=value ...] [--record FILE]

live      the gestures simply work, with real actions, until you press q. For using it, or showing it.
practice  asks for each gesture in turn, does the real action (song, volume, Task View), and scores it.
watch     you use the PC normally (talk, type, drink, take a call); every gesture it reads is an accident.
          Nothing is sent to Windows in this mode.

The gestures:
  window switch  raise an open palm, bunch all five fingertips, pull the bunch back: Task View opens.
                 Move the bunch to select. Open your hand to pick; drop your hand out of view to cancel.
  songs          swipe an open hand to your LEFT for the next song, to your RIGHT for the previous one.
  volume         pinch thumb and index (other fingers open), move up or down; open the hand to stop.

--set changes a threshold for this run, e.g. --set swipe_travel=1.0 --set pull_back=0.9 (see reader.Settings).
Without --camera, the first camera whose picture is actually changing is used (a virtual camera's
placeholder image, such as Elgato's, is skipped).
--record writes the hand landmarks of every frame (never pixels) as JSON lines, for later tests.
Results are saved in experiments/gestures/results/. Press q in the preview to stop early.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict, replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import backend_path  # noqa: E402,F401
from app.perception.gesture_actions import Actions, WinKeys  # noqa: E402
from app.perception.gestures import Reader, Settings  # noqa: E402
from app.perception.hand_shapes import Hand, is_bunch, is_open, is_pinch, largest  # noqa: E402
from trials import Logged, practice_trials, report, score_trial, summarise  # noqa: E402

FACE_EVERY_S = 0.25
MAX_READ_FAILURES = 60   # about two seconds of failed camera reads in a row, and the run stops
BREAK_S = 2.0
WINDOW = "JARVIS gestures"
# MediaPipe's hand skeleton, for drawing.
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
         (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Try the hand gestures on the webcam, and measure them.",
                                     formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    parser.add_argument("mode", choices=("live", "practice", "watch"))
    parser.add_argument("--select", choices=("pointer", "steps"), default=None, help="how the bunch moves the selection")
    parser.add_argument("--minutes", type=float, default=None, help="watch mode: how long")
    parser.add_argument("--only", choices=("swipe", "volume", "window"), default=None,
                        help="practice: only this gesture")
    parser.add_argument("--camera", type=int, default=None, help="camera index (default: the first live one)")
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    parser.add_argument("--record", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.mode == "watch" and not args.minutes:
        parser.error("watch needs --minutes")
    pairs = {}
    for item in args.set:
        if "=" not in item:
            parser.error(f"--set wants name=value, not {item!r}")
        name, value = item.split("=", 1)
        pairs[name.strip()] = value.strip()
    try:
        args.settings = Settings.with_overrides(pairs)
    except ValueError as exc:
        parser.error(str(exc))
    if args.select:
        args.settings = replace(args.settings, select=args.select)
    return args


def model_file(name: str, file: str) -> str:
    os.environ.setdefault("JARVIS_DATA_DIR", str(Path(os.environ["APPDATA"]) / "jarvis" / "data"))
    from app import models

    return str(models.path(name) / file)


def live_camera(cv2, tries: int = 5) -> int | None:
    """The first camera index whose picture changes from frame to frame. A virtual camera's placeholder does not."""
    import numpy as np

    for index in range(tries):
        capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        try:
            if not capture.isOpened():
                continue
            frames = []
            for _ in range(10):
                ok, frame = capture.read()
                if ok:
                    frames.append(cv2.cvtColor(cv2.resize(frame, (160, 120)), cv2.COLOR_BGR2GRAY).astype(np.float32))
                time.sleep(0.05)
            if len(frames) > 1 and max(float(np.abs(a - b).mean()) for a, b in zip(frames, frames[1:])) > 0.5:
                return index
        finally:
            capture.release()
    return None


class Seeing:
    """The webcam and the two MediaPipe models. Frames stay in here."""

    def __init__(self, camera: int | None):
        import cv2
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self.cv2, self.mp = cv2, mp
        if camera is None:
            camera = live_camera(cv2)
            if camera is None:
                raise RuntimeError("No camera is sending a live picture. Turn off watching in JARVIS and try again.")
        print(f"Using camera {camera}")
        self.capture = cv2.VideoCapture(camera, cv2.CAP_DSHOW)
        if not self.capture.isOpened() or not self.capture.read()[0]:
            raise RuntimeError("The webcam is busy or missing. Turn off watching in JARVIS and try again.")
        self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self.capture.set(cv2.CAP_PROP_FPS, 30)
        video = vision.RunningMode.VIDEO
        self.hands = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=model_file("hand-landmarker", "hand_landmarker.task")),
            running_mode=video, num_hands=2))
        self.faces = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=model_file("face-landmarker", "face_landmarker.task")),
            running_mode=video, num_faces=1))
        self.face = False
        self._next_face = 0.0
        self._last_ms = -1
        self._started = time.monotonic()

    def read(self):
        """One frame: (frame, capture time, raw hands as lists of (x, y), face in view)."""
        ok, frame = self.capture.read()
        t = time.monotonic()
        if not ok:
            return None, t, [], self.face
        ms = max(int((t - self._started) * 1000), self._last_ms + 1)
        self._last_ms = ms
        rgb = self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2RGB)
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        found = self.hands.detect_for_video(image, ms)
        raw = [[(p.x, p.y) for p in marks] for marks in (found.hand_landmarks or [])]
        if t >= self._next_face:
            self._next_face = t + FACE_EVERY_S
            self.face = bool(self.faces.detect_for_video(image, ms).face_landmarks)
        return frame, t, raw, self.face

    def close(self) -> None:
        self.hands.close()
        self.faces.close()
        self.capture.release()


def shape_name(hand: Hand | None) -> str:
    if hand is None:
        return "-"
    return "open" if is_open(hand) else "bunch" if is_bunch(hand) else "pinch" if is_pinch(hand) else "-"


def draw(cv2, frame, raw_hands, followed_raw, lines: list[str], prompt: str | None):
    view = cv2.flip(frame, 1)   # mirrored, so the preview moves the way the owner does
    h, w = view.shape[:2]
    for raw in raw_hands:
        colour = (80, 220, 120) if raw is followed_raw else (120, 120, 120)
        points = [(int((1 - x) * w), int(y * h)) for x, y in raw]
        for a, b in BONES:
            cv2.line(view, points[a], points[b], colour, 2)
        for p in points:
            cv2.circle(view, p, 3, colour, -1)
    for i, line in enumerate(lines):
        cv2.putText(view, line, (10, 24 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    if prompt:
        cv2.rectangle(view, (0, h - 50), (w, h), (40, 40, 40), -1)
        cv2.putText(view, prompt, (10, h - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (80, 220, 255), 2)
    cv2.imshow(WINDOW, view)
    return cv2.waitKey(1) & 0xFF


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    try:
        seeing = Seeing(args.camera)
    except RuntimeError as exc:
        print(exc)
        return 1
    cv2 = seeing.cv2
    settings = args.settings
    reader = Reader(settings)
    actions = Actions(WinKeys(), dry=args.mode == "watch")
    record = args.record.open("w", encoding="utf-8") if args.record else None

    logged: list[Logged] = []
    recent: list[str] = []
    scores: list[dict] = []
    trials = practice_trials(only=args.only) if args.mode == "practice" else []
    trial_index, trial_start, resting_until = 0, None, time.monotonic() + BREAK_S
    began = time.monotonic()
    ends = began + args.minutes * 60 if args.mode == "watch" else None
    frames, fps, fps_t = 0, 0.0, began
    failures = 0

    def act(events, t):
        nonlocal recent
        for event in events:
            said = actions.handle(event)
            logged.append(Logged(event, frame_t=t, sent_t=time.monotonic()))
            if said:
                recent = (recent + [f"{event.kind}: {said}"])[-5:]

    try:
        while True:
            frame, t, raw_hands, face = seeing.read()
            if frame is None:
                # No picture: the hand counts as gone, so an open Task View still gets its cancel.
                act(reader.update(None, face, t), t)
                failures += 1
                if failures >= MAX_READ_FAILURES or cv2.waitKey(30) & 0xFF == ord("q"):
                    print("The webcam stopped sending pictures.")
                    break
                continue
            failures = 0
            hands = [Hand.from_raw(raw) for raw in raw_hands]
            hand = largest(hands)
            followed_raw = raw_hands[hands.index(hand)] if hand is not None else None
            if record:
                record.write(json.dumps({"t": round(t, 4), "face": face, "hands": raw_hands}) + "\n")
            act(reader.update(hand, face, t), t)

            frames += 1
            if t - fps_t >= 1.0:
                fps, frames, fps_t = frames / (t - fps_t), 0, t

            prompt = None
            if args.mode == "practice":
                if trial_index >= len(trials):
                    break
                trial = trials[trial_index]
                if trial_start is None and t >= resting_until:
                    trial_start = t
                if trial_start is None:
                    prompt = f"Get ready... ({trial_index + 1}/{len(trials)})"
                else:
                    prompt = f"{trial_index + 1}/{len(trials)}: {trial.prompt}"
                    result = score_trial(trial, logged, trial_start)
                    if result["recognised"] or t - trial_start > trial.timeout_s:
                        act(reader.abort(t), t)   # never carry a half-done gesture into the break
                        scores.append({**result, "prompt": trial.prompt})
                        recent = (recent + [f"{'OK' if result['recognised'] else 'MISSED'}: {trial.prompt}"])[-5:]
                        trial_index, trial_start, resting_until = trial_index + 1, None, t + BREAK_S
            elif args.mode == "live":
                prompt = "Live: gestures are on. Press q in this window to stop."
            else:
                left = ends - t
                if left <= 0:
                    break
                prompt = f"Watch only: use the PC normally. {int(left // 60)}:{int(left % 60):02d} left"

            lines = [f"shape {shape_name(hand)}   state {reader.state}{" ARMED" if reader.armed(t) else ""}   face {'yes' if face else 'no'}   {fps:.0f} fps"]
            lines += recent
            if draw(cv2, frame, raw_hands, followed_raw, lines, prompt) == ord("q"):
                break
    finally:
        try:
            act(reader.abort(time.monotonic()), time.monotonic())   # never leave Task View open
        finally:
            seeing.close()
        cv2.destroyAllWindows()
        if record:
            record.close()

    seconds = time.monotonic() - began
    # In live mode nothing is known about intent, so its gestures are counted, not scored as accidents.
    watch = {"seconds": seconds, "events": [item.event for item in logged]} if args.mode == "watch" else None
    summary = summarise(scores, watch)
    out = HERE / "results" / f"{args.mode}-{time.strftime('%Y%m%d-%H%M')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "mode": args.mode,
        "settings": asdict(settings),
        "seconds": round(seconds, 1),
        "trials": scores,
        "events": [{"kind": i.event.kind, "t": round(i.event.t - began, 3), "detail": i.event.detail,
                    "latency_s": round(i.sent_t - i.frame_t, 4)} for i in logged if i.event.kind != "point"],
        "summary": summary,
    }, indent=2), encoding="utf-8")
    if args.mode == "live":
        counts: dict[str, int] = {}
        for item in logged:
            if item.event.kind != "point":
                counts[item.event.kind] = counts.get(item.event.kind, 0) + 1
        print(f"Live for {seconds / 60:.0f} min: " + (", ".join(f"{k} {n}" for k, n in sorted(counts.items())) or "no gestures"))
    else:
        print(report(summary))
    print(f"Saved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
