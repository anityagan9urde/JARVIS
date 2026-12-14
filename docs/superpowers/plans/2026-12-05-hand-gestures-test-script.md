# Hand Gestures, Part 1: the Test Script. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A standalone script in `experiments/gestures/` that reads three hand gestures from the webcam (window switch, song swipe, volume pinch), performs the real Windows actions, and measures how often each one is recognised, how often it fires by accident, and how fast it reacts.

**Architecture:** A pure gesture reader turns hand landmarks into events. It knows no frames, models or Windows, so part 2 can lift it unchanged into `backend/app/perception/`. An actions layer turns events into `SendInput` calls behind a small interface that tests fake. A trials module scores event logs. `run.py` is the glue: camera, MediaPipe, preview window, modes, command line.

**Tech Stack:** Python 3.12 (`.venv312`), MediaPipe Tasks (HandLandmarker, FaceLandmarker), OpenCV, `ctypes` for `SendInput`, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-05-hand-gestures-design.md`

## Global Constraints

- Webcam only. Nothing for the sofa, the room camera or the entrance camera.
- Gestures, exactly as the spec defines them. Window switch: open palm raised → all five fingertips bunched → pull back opens Task View (Win+Tab) → move the bunch to select → open hand picks, hand out of view about 0.3 s cancels (Esc). Songs: owner's left = next, owner's right = previous. The raw webcam picture is mirrored. Volume: thumb and index pinched, other three open, vertical movement in steps, one key press per step.
- Keys sent: Win+Tab, arrow keys, Enter, Esc, one left click (pointer way only), media next/previous/volume up/volume down. Nothing else, ever.
- No gesture *starts* without a face in view.
- No new pip packages. MediaPipe, OpenCV and NumPy are already pinned. `ctypes` is in the standard library.
- New model files go in `backend/model_manifest.json` with sha256 and size. The host `storage.googleapis.com` is already allowed.
- Frames never leave the script's process, and the script never saves frames. Saving landmarks with `--record` is allowed.
- The script runs only while JARVIS's watching is off, because only one program can hold the webcam.
- Targets: recognised ≥ 0.9 when meant; ≤ 1 accidental trigger per hour of normal desk use, all gestures together; swipe and volume acted on ≤ 0.3 s; Task View open ≤ 0.5 s after the pull back.
- Gesture logic is timed by timestamps, never by frame counts, so a slow frame rate doesn't change behaviour.

## Review Focus

1. **Hand lost mid-gesture** (the hand drifts out of frame, or the tracker drops it for a moment). Expected: volume stops at once, and Task View is cancelled exactly once, never left open. A single missing frame (< 0.3 s) cancels nothing. Pinned in Task 3 and Task 4.
2. **A brief "open" flicker while moving the bunch.** The tracker misreads a bunch for one frame. Expected: no premature pick. The open hand must hold for `pick_hold_s`. Pinned in Task 4.
3. **Face lost after a gesture has started** (the owner glances down). Expected: the gesture carries on. The face is needed only to start one. Pinned in Task 3.
4. **Talking with an open hand that drifts sideways slowly.** Expected: no swipe. Travel must happen within `swipe_max_s` and stay flat. Pinned in Task 3.
5. **Two hands in view.** Expected: the largest hand is followed. Switching between two similar hands from frame to frame must not create phantom moves. Pinned in Task 2 (`largest`) and Task 4 (a hand jump larger than `jump` resets the anchor instead of moving the selection).

---

## File Structure

```
experiments/gestures/
  shapes.py        pure geometry: Hand, hand size, open / bunch / pinch, largest
  reader.py        pure state machine: Settings, Event, Reader.update(...) -> list[Event]
  actions.py       Keys interface, WinKeys (ctypes SendInput), Actions.handle(event)
  trials.py        practice prompts, scoring of event logs, report against the targets
  run.py           glue: camera, MediaPipe, preview, practice/watch modes, CLI
  fake_hands.py    test helper: synthetic 21-point hands
  test_shapes.py  test_reader.py  test_actions.py  test_trials.py
  results/         JSON results (gitignored, except .gitkeep)
backend/model_manifest.json   + "hand-landmarker"
scripts/pin-models.py         + SPEC entry for "hand-landmarker"
```

Tests run with: `.venv312\Scripts\python.exe -m unittest discover -s experiments/gestures -v`

Landmark indices (MediaPipe hands): 0 wrist; thumb 1–4 (tip 4); index 5 MCP, 6 PIP, 8 tip; middle 9 MCP, 10 PIP, 12 tip; ring 13, 14, 16; pinky 17, 18, 20.

---

### Task 1: The hand model in the manifest

**Files:**
- Modify: `backend/model_manifest.json` (add an entry after `"pose-landmarker"`)
- Modify: `scripts/pin-models.py` (add the same model to `SPEC` so a future full re-pin keeps it)

**Interfaces:**
- Produces: the model name `"hand-landmarker"`, file `hand_landmarker.task`. Later code loads it with `str(models.path("hand-landmarker") / "hand_landmarker.task")`.

- [ ] **Step 1: Download once and hash it.** URL: `https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task`. Download it to the scratchpad and record its sha256 and its size in bytes. Do not run `pin-models.py`, because it rewrites the whole manifest and re-downloads every model.
- [ ] **Step 2: Add the entry** with the same shape as `"pose-landmarker"`: `hosts: ["storage.googleapis.com"]`, one file with `path`, `url`, `sha256` and `size`. Add `"hand-landmarker": {"hosts": ["storage.googleapis.com"], "files": {"hand_landmarker.task": <url>}}` to `SPEC` in `pin-models.py`.
- [ ] **Step 3: Fetch through JARVIS's own checker.** Run `.venv312\Scripts\python.exe scripts\fetch-models.py`. Expected: `ok        hand-landmarker` and exit code 0.
- [ ] **Step 4: Existing tests still pass.** Run `npm run test:backend`. Expected: OK.
- [ ] **Step 5: Commit** `backend/model_manifest.json` and `scripts/pin-models.py`: "Hand landmarker model in the manifest, for the gesture test script".

---

### Task 2: Hand shapes

**Files:**
- Create: `experiments/gestures/shapes.py`, `experiments/gestures/fake_hands.py`, `experiments/gestures/test_shapes.py`

**Interfaces:**
- Produces:
  - `Hand` (frozen dataclass): `points: tuple[tuple[float, float], ...]` (21 points in the **owner's frame**: x mirrored so the owner's left is smaller x, y downward, both 0..1). `Hand.from_raw(raw: Sequence[tuple[float, float]]) -> Hand` mirrors with `x → 1 - x`.
  - `size(hand) -> float`: the distance from wrist (0) to middle MCP (9).
  - `centre(hand) -> tuple[float, float]`: the mean of the five fingertips (4, 8, 12, 16, 20).
  - `is_open(hand) -> bool`, `is_bunch(hand) -> bool`, `is_pinch(hand) -> bool`. At most one is true for any hand.
  - `largest(hands: Sequence[Hand]) -> Hand | None`.
  - `fake_hands.open_hand(x, y, scale)`, `bunch(x, y, scale)`, `pinch(x, y, scale)`, `fist(x, y, scale)`. Each returns a `Hand` with wrist at (x, y + scale) and fingers pointing up, built from plain finger geometry (extended finger: tip beyond PIP from the wrist; bunch: all five tips within 0.1 × scale of one point in front of the palm).

Thresholds, all relative to `size(hand)`. They are module constants, and Task 3's `Settings` can override them:
- extended finger: tip-to-wrist ≥ 1.15 × PIP-to-wrist
- open: index, middle, ring and pinky extended, and thumb tip to index MCP ≥ 0.5
- bunch: every one of the five tips within 0.3 of `centre`
- pinch: thumb tip to index tip ≤ 0.25, and middle, ring and pinky extended

- [ ] **Step 1: Write the failing tests**

```python
class ShapeTests(unittest.TestCase):
    def test_each_fake_reads_as_itself_only(self):
        for make, want in ((open_hand, "open"), (bunch, "bunch"), (pinch, "pinch"), (fist, None)):
            for scale in (0.12, 0.25, 0.4):               # distance from camera must not matter
                hand = make(0.5, 0.5, scale)
                got = [n for n, f in (("open", is_open), ("bunch", is_bunch), ("pinch", is_pinch)) if f(hand)]
                self.assertEqual(got, [want] if want else [], (make.__name__, scale))

    def test_from_raw_mirrors_x(self):
        raw = [(0.2, 0.3)] * 21
        self.assertEqual(Hand.from_raw(raw).points[0], (0.8, 0.3))

    def test_largest_picks_the_biggest_hand(self):
        small, big = open_hand(0.3, 0.5, 0.1), open_hand(0.7, 0.5, 0.3)
        self.assertIs(largest([small, big]), big)
        self.assertIsNone(largest([]))

    def test_bunch_and_pinch_never_both(self):     # Review Focus: window gesture vs volume
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):      # pinch morphing into bunch
            hand = blend(pinch(0.5, 0.5, 0.25), bunch(0.5, 0.5, 0.25), t)
            self.assertFalse(is_bunch(hand) and is_pinch(hand), t)
```

`blend(a, b, t)` is defined in `fake_hands.py` as a point-wise linear mix.

- [ ] **Step 2: Run** `.venv312\Scripts\python.exe -m unittest discover -s experiments/gestures -v`. Expected: ImportError / FAIL.
- [ ] **Step 3: Implement `shapes.py` and `fake_hands.py`** to the interfaces above.
- [ ] **Step 4: Run the tests again.** Expected: all pass.
- [ ] **Step 5: Commit** "Gesture test script: hand shapes".

---

### Task 3: The reader: swipes, volume, face guard

**Files:**
- Create: `experiments/gestures/reader.py`, `experiments/gestures/test_reader.py`

**Interfaces:**
- Consumes: `Hand`, `size`, `centre`, `is_open`, `is_bunch`, `is_pinch` from Task 2.
- Produces:
  - `Event` (frozen dataclass): `kind: str`, `t: float`, `detail: dict`. Kinds: `"next"`, `"previous"`, `"volume_up"`, `"volume_down"`, plus Task 4's `"taskview_open"`, `"point"`, `"step"`, `"pick"`, `"cancel"`. `detail["began"]` (float) on every event except `"point"`: the time the gesture's movement began.
  - `Settings` (dataclass, every field has a default; `Settings.with_overrides(pairs: dict[str, str]) -> Settings` parses `name=value` strings to the field's type and rejects unknown names with `ValueError`).
  - `Reader(settings: Settings | None = None)` with `update(hand: Hand | None, face: bool, t: float) -> list[Event]` and `state: str` (one of `"idle"`, `"palm"`, `"bunched"`, `"taskview"`, `"volume"`) for the preview.

Settings and their starting values:

| field | value | meaning |
|---|---|---|
| `swipe_travel` | 0.35 | x travel (frame widths) of an open hand |
| `swipe_max_s` | 0.45 | the travel must happen within this time |
| `swipe_flatness` | 0.5 | \|dy\| ≤ this × \|dx\| |
| `swipe_cooldown_s` | 0.8 | after a swipe, before the next |
| `quiet_after_s` | 1.0 | swipes ignored this long after a volume or window gesture ends |
| `volume_step` | 0.04 | frame heights of vertical movement per step |
| `volume_max_rate` | 8.0 | steps per second, at most |
| `lost_s` | 0.3 | hand missing this long counts as gone |

Rules:
- Swipe: kept as a short history of `(t, centre)` while the hand is open. It fires when, inside the last `swipe_max_s`, the x travel ≥ `swipe_travel` and the move is flat. Moving toward smaller x (owner's left) gives `"next"`, toward larger x gives `"previous"`. After firing, the history is cleared.
- Volume: a pinch enters `"volume"` with an anchor y. Each `volume_step` the hand rises above the anchor gives `"volume_up"`, each step it falls gives `"volume_down"` (y grows downward). The anchor moves by one step per event. Events are capped at `volume_max_rate`. Any frame that is not a pinch, or `hand is None`, leaves `"volume"` at once with no event.
- Face guard: entering `"volume"`, and the swipe history, both need `face=True`. A gesture already in progress ignores `face`.

- [ ] **Step 1: Write the failing tests.** `feed(reader, frames)` is a test helper that runs `update` over `(hand, face, t)` tuples at 30 fps and collects events.

```python
def test_swipe_left_is_next_right_is_previous(self):
    self.assertEqual(kinds(swipe(from_x=0.75, to_x=0.25, seconds=0.3)), ["next"])
    self.assertEqual(kinds(swipe(from_x=0.25, to_x=0.75, seconds=0.3)), ["previous"])

def test_slow_drift_is_not_a_swipe(self):          # Review Focus 4
    self.assertEqual(kinds(swipe(from_x=0.75, to_x=0.25, seconds=1.5)), [])

def test_diagonal_is_not_a_swipe(self):
    self.assertEqual(kinds(swipe(from_x=0.7, to_x=0.3, seconds=0.3, dy=0.35)), [])

def test_no_face_no_swipe(self):
    self.assertEqual(kinds(swipe(0.75, 0.25, 0.3, face=False)), [])

def test_one_swipe_per_cooldown(self):
    self.assertEqual(kinds(swipe(0.75, 0.25, 0.3) + swipe(0.75, 0.25, 0.3, start=0.4)), ["next"])

def test_pinch_up_three_steps(self):
    self.assertEqual(kinds(pinch_move(dy=-0.12, seconds=1.0)), ["volume_up"] * 3)

def test_pinch_rate_is_capped(self):
    self.assertLessEqual(len(kinds(pinch_move(dy=-0.6, seconds=0.5))), 4)

def test_volume_stops_when_hand_lost(self):        # Review Focus 1
    events = feed(Reader(), pinch_frames(dy=-0.04, seconds=0.3) + [(None, True, 0.4)] + raw_motion_after(dy=-0.3))
    self.assertEqual(kinds(events), ["volume_up"])

def test_face_lost_mid_volume_keeps_going(self):   # Review Focus 3
    self.assertEqual(kinds(pinch_move(dy=-0.08, seconds=0.6, face_after=0.1, face=False)), ["volume_up"] * 2)

def test_no_swipe_right_after_volume(self):
    self.assertEqual(kinds(pinch_move(dy=-0.04, seconds=0.3) + swipe(0.75, 0.25, 0.3, start=0.5)), ["volume_up"])

def test_overrides(self):
    self.assertEqual(Settings.with_overrides({"swipe_travel": "0.5"}).swipe_travel, 0.5)
    with self.assertRaises(ValueError):
        Settings.with_overrides({"nope": "1"})
```

- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement `reader.py`** for idle, swipe and volume. Leave the `"palm"`, `"bunched"` and `"taskview"` states to Task 4.
- [ ] **Step 4: Run the tests.** Expected: all pass, Task 2's too.
- [ ] **Step 5: Commit** "Gesture test script: reader for swipes and volume".

---

### Task 4: The reader: window switch

**Files:**
- Modify: `experiments/gestures/reader.py`, `experiments/gestures/test_reader.py`

**Interfaces:**
- Consumes: Task 3's `Reader`, `Settings`, `Event`.
- Produces: new `Settings` fields, and the events below.

| field | value | meaning |
|---|---|---|
| `select` | `"pointer"` | `"pointer"` or `"steps"` |
| `palm_hold_s` | 0.2 | an open palm held this long arms the gesture |
| `pull_back` | 0.85 | Task View opens when `size` falls to this × its size at the bunch |
| `pull_back_s` | 0.6 | ...within this time of bunching, otherwise back to `"palm"` once the hand opens |
| `pick_hold_s` | 0.15 | an open hand must hold this long to pick |
| `nudge` | 0.08 | steps way: centre displacement (frame units) that gives one arrow |
| `smoothing` | 0.4 | pointer way: exponential smoothing weight of the new position |
| `jump` | 0.2 | a centre move larger than this in one frame resets the anchor, with no event |

Events:
- `"taskview_open"`, `detail = {"began": t_bunch}`.
- Pointer way: `"point"` every frame in `"taskview"`, `detail = {"x": sx, "y": sy}`. This is the smoothed `centre` mapped from the inner box [0.2, 0.8] × [0.2, 0.8] to 0..1, clamped.
- Steps way: `"step"`, `detail = {"direction": "left" | "right" | "up" | "down", "began": ...}`, one per `nudge` of displacement along the dominant axis from the anchor. The anchor then moves to the current centre.
- `"pick"` once the open hand has held `pick_hold_s`. `detail` includes `"x"` and `"y"` in the pointer way.
- `"cancel"` once the hand has been missing for `lost_s`.

States: `idle` →(open + face, held `palm_hold_s`)→ `palm` →(bunch)→ `bunched` →(pull back)→ `taskview` → `pick` or `cancel` → idle. While in `palm`, `bunched` or `taskview`, swipes and volume are off. Once a window switch ends, `quiet_after_s` applies to swipes.

- [ ] **Step 1: Write the failing tests.**

```python
def test_full_switch_pointer(self):
    k = kinds(window_switch(move_to=(0.7, 0.4), end="open"))
    self.assertEqual(k[0], "taskview_open"); self.assertEqual(k[-1], "pick"); self.assertIn("point", k)

def test_full_switch_steps(self):
    events = feed(Reader(Settings(select="steps")), window_switch(move_to=(0.5 + 0.17, 0.5), end="open"))
    self.assertEqual([e.detail.get("direction") for e in events if e.kind == "step"], ["right", "right"])

def test_no_pull_back_no_taskview(self):
    self.assertNotIn("taskview_open", kinds(window_switch(pull_back=1.0, end="open")))

def test_drop_hand_cancels_once(self):             # Review Focus 1
    self.assertEqual(kinds(window_switch(end="gone", gone_for=1.0)).count("cancel"), 1)

def test_one_missing_frame_does_not_cancel(self):
    self.assertNotIn("cancel", kinds(window_switch(end="open", dropout_at=0.1, dropout_s=0.1)))

def test_open_flicker_does_not_pick(self):         # Review Focus 2
    k = kinds(window_switch(end="gone", gone_for=1.0, flicker_open_s=0.05))
    self.assertNotIn("pick", k); self.assertEqual(k[-1], "cancel")

def test_hand_jump_moves_nothing(self):            # Review Focus 5
    events = feed(Reader(Settings(select="steps")), window_switch(jump_to=(0.9, 0.5), end="open"))
    self.assertNotIn("step", kinds(events))

def test_no_swipe_while_switching(self):
    self.assertNotIn("next", kinds(window_switch(swipe_during=True, end="open")))

def test_pinch_does_not_start_a_switch(self):
    self.assertNotIn("taskview_open", kinds(palm_then(pinch_move(dy=0.0, seconds=0.5))))
```

- [ ] **Step 2: Run the tests.** Expected: the new tests FAIL.
- [ ] **Step 3: Implement** the states, both select ways, and the events above.
- [ ] **Step 4: Run the tests.** Expected: all pass.
- [ ] **Step 5: Commit** "Gesture test script: window switch in the reader".

---

### Task 5: Actions

**Files:**
- Create: `experiments/gestures/actions.py`, `experiments/gestures/test_actions.py`

**Interfaces:**
- Consumes: `Event` from Task 3.
- Produces:
  - `Keys` (Protocol): `press(*vks: int) -> None` (all down in order, then up in reverse), `pointer() -> tuple[int, int]`, `move_pointer(x: int, y: int) -> None`, `click() -> None`, `monitor(x: int, y: int) -> tuple[int, int, int, int]` (left, top, right, bottom of the monitor holding that point).
  - `WinKeys()`: the real one, through `ctypes.windll.user32` (`SendInput` with `KEYBDINPUT`/`MOUSEINPUT`, `GetCursorPos`, `SetCursorPos`, `MonitorFromPoint` + `GetMonitorInfoW`).
  - `Actions(keys: Keys, dry: bool = False)` with `handle(event: Event) -> str | None`. It returns a short description of what was sent (or would have been sent, when `dry`), or `None` for nothing. When `dry`, `keys` is never touched.

VK codes: `LWIN 0x5B`, `TAB 0x09`, `LEFT 0x25`, `UP 0x26`, `RIGHT 0x27`, `DOWN 0x28`, `RETURN 0x0D`, `ESCAPE 0x1B`, `MEDIA_NEXT_TRACK 0xB0`, `MEDIA_PREV_TRACK 0xB1`, `VOLUME_DOWN 0xAE`, `VOLUME_UP 0xAF`.

Mapping:
- `taskview_open`: save `pointer()` and `monitor(*pointer())`, then `press(LWIN, TAB)`.
- `point`: `move_pointer` to the saved monitor rectangle scaled by x, y.
- `step`: the arrow key.
- `pick`: pointer way (detail has `"x"`), `click()`. Steps way, `press(RETURN)`.
- `cancel`: `press(ESCAPE)`. Pointer way: also move the pointer back to where it was saved.
- `next`, `previous`, `volume_up`, `volume_down`: the media key.

- [ ] **Step 1: Write the failing tests** against a `FakeKeys` that records calls and has a fixed pointer and monitor.

```python
def test_media_keys(self):
    for kind, vk in (("next", 0xB0), ("previous", 0xB1), ("volume_up", 0xAF), ("volume_down", 0xAE)):
        keys = FakeKeys(); Actions(keys).handle(Event(kind, 0.0, {"began": 0.0}))
        self.assertEqual(keys.calls, [("press", (vk,))])

def test_pointer_switch_and_cancel_restores_pointer(self):
    keys = FakeKeys(pointer=(100, 200), monitor=(0, 0, 1920, 1080)); a = Actions(keys)
    a.handle(Event("taskview_open", 0, {"began": 0}))
    a.handle(Event("point", 0.1, {"x": 0.5, "y": 0.5}))
    a.handle(Event("cancel", 0.2, {"began": 0}))
    self.assertEqual(keys.calls, [("press", (0x5B, 0x09)), ("move", (960, 540)), ("press", (0x1B,)), ("move", (100, 200))])

def test_second_monitor(self):
    keys = FakeKeys(pointer=(2500, 300), monitor=(1920, 0, 4480, 1440)); a = Actions(keys)
    a.handle(Event("taskview_open", 0, {"began": 0})); a.handle(Event("point", 0.1, {"x": 0.0, "y": 1.0}))
    self.assertEqual(keys.calls[-1], ("move", (1920, 1440)))

def test_steps_pick_is_enter(self):
    keys = FakeKeys(); a = Actions(keys)
    a.handle(Event("step", 0, {"direction": "right", "began": 0})); a.handle(Event("pick", 0.1, {"began": 0}))
    self.assertEqual(keys.calls, [("press", (0x27,)), ("press", (0x0D,))])

def test_dry_run_touches_nothing(self):
    keys = FakeKeys(); said = Actions(keys, dry=True).handle(Event("next", 0, {"began": 0}))
    self.assertEqual(keys.calls, []); self.assertTrue(said)
```

- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement `actions.py`.** The `WinKeys` structures follow the documented `INPUT` union layout for 64-bit Windows.
- [ ] **Step 4: Run the tests.** Expected: all pass.
- [ ] **Step 5: Manual check of `WinKeys`.** Run `.venv312\Scripts\python.exe -c "import time, sys; sys.path.insert(0,'experiments/gestures'); from actions import *; k=WinKeys(); k.press(0xAF); time.sleep(1); k.press(0xAE)"`. Expected: the Windows volume indicator appears, goes up one step, then down one step.
- [ ] **Step 6: Commit** "Gesture test script: actions through SendInput".

---

### Task 6: Trials and the report

**Files:**
- Create: `experiments/gestures/trials.py`, `experiments/gestures/test_trials.py`, `experiments/gestures/results/.gitkeep`
- Modify: `.gitignore` (add `experiments/gestures/results/*.json`)

**Interfaces:**
- Consumes: `Event`.
- Produces:
  - `Trial` (dataclass): `prompt: str`, `expect: list[str]` (the event kinds that must appear, in order; `"point"` and `"step"` are ignored when matching), `timeout_s: float = 6.0`.
  - `PRACTICE: list[Trial]`, shuffled per run: 10 × next, 10 × previous, 5 × volume up 3 steps (`["volume_up"] * 3`), 5 × volume down 3 steps, 10 × window switch and pick (`["taskview_open", "pick"]`), 5 × window switch and cancel (`["taskview_open", "cancel"]`).
  - `Logged` (dataclass): `event: Event`, `frame_t: float` (capture time of the frame that produced it), `sent_t: float` (when the action was sent).
  - `score_trial(trial, logged: list[Logged], start: float) -> dict` → `{"recognised": bool, "misfires": int, "gesture_s": float | None, "latency_s": float | None}`. Latency is the worst `sent_t - frame_t` among the expected events. `gesture_s` is the last expected event's `t - detail["began"]`. Misfires are non-ignored events that are not part of the expected sequence.
  - `summarise(practice: list[dict], watch: dict | None) -> dict`. For each gesture group (`swipe`, `volume`, `window`): recognised rate, median and 90th-percentile latency, and a pass/fail against each target. For watch mode: accidental triggers per hour, overall and per kind. A volume run of consecutive steps counts as one trigger.
  - `report(summary) -> str`: plain lines, one per target, with PASS/FAIL.

- [ ] **Step 1: Write the failing tests.**

```python
def test_recognised_with_latency(self):
    log = [Logged(Event("next", 1.2, {"began": 1.0}), frame_t=1.2, sent_t=1.25)]
    r = score_trial(Trial("swipe for next", ["next"]), log, start=0.0)
    self.assertTrue(r["recognised"]); self.assertAlmostEqual(r["latency_s"], 0.05); self.assertAlmostEqual(r["gesture_s"], 0.2)

def test_wrong_gesture_is_not_recognised_and_is_a_misfire(self):
    r = score_trial(Trial("next", ["next"]), [Logged(Event("previous", 1, {"began": 0.8}), 1, 1.01)], 0.0)
    self.assertFalse(r["recognised"]); self.assertEqual(r["misfires"], 1)

def test_point_events_are_ignored(self):
    log = [Logged(Event(k, t, {"began": 0}), t, t) for k, t in (("taskview_open", 1), ("point", 1.1), ("pick", 1.5))]
    self.assertTrue(score_trial(Trial("switch", ["taskview_open", "pick"]), log, 0.0)["recognised"])

def test_event_after_timeout_does_not_count(self):
    r = score_trial(Trial("next", ["next"], timeout_s=6.0), [Logged(Event("next", 7.0, {"began": 6.8}), 7.0, 7.0)], 0.0)
    self.assertFalse(r["recognised"])

def test_watch_rate_counts_a_volume_run_once(self):
    events = [Event("volume_up", t, {"began": 0}) for t in (10, 10.1, 10.2)] + [Event("next", 600, {"began": 599.8})]
    s = summarise([], {"seconds": 1800, "events": events})
    self.assertEqual(s["watch"]["per_hour"], 4.0)       # 2 triggers in half an hour
    self.assertIn("FAIL", report(s))                    # target is ≤ 1 per hour
```

- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement `trials.py`.**
- [ ] **Step 4: Run the tests.** Expected: all pass.
- [ ] **Step 5: Commit** "Gesture test script: trials and report".

---

### Task 7: `run.py`: camera, preview, modes

**Files:**
- Create: `experiments/gestures/run.py`

**Interfaces:**
- Consumes: everything above. Models: `models.path("hand-landmarker")`, `models.path("face-landmarker")` (`face_landmarker.task`), imported with `backend` on `sys.path`, the same way `scripts/fetch-models.py` does it.

Command line (in the module docstring too, which serves as the how-to):

```
python run.py practice [--select pointer|steps] [--camera N] [--set name=value ...] [--record FILE]
python run.py watch --minutes N [--camera N] [--set name=value ...] [--record FILE]
```

Behaviour:
- Opens the camera with `cv2.VideoCapture(N, cv2.CAP_DSHOW)` at 640×480 and asks for 30 fps. If the camera can't be opened, it prints "The webcam is busy or missing. Turn off watching in JARVIS and try again." and exits with code 1.
- HandLandmarker in VIDEO mode with `num_hands=2`, run every frame. FaceLandmarker in VIDEO mode, run every 0.25 s, with `face` = a face found in the latest run. `shapes.largest` picks the hand, and `Hand.from_raw` mirrors it.
- `--set` pairs go to `Settings.with_overrides`. `--select` sets `Settings.select`.
- **practice:** `Actions(WinKeys())`. Steps through `PRACTICE`: the prompt is shown in the preview, the trial is scored on the events inside its window, and a 2 s break follows each trial.
- **watch:** `Actions(WinKeys(), dry=True)`. Runs for `--minutes`, with a countdown in the preview.
- Preview: a mirrored frame, hand landmarks, the current shape (open / bunch / pinch / –), `reader.state`, a face yes/no, measured fps, and the last 5 events with what `Actions` said. `q` quits early, and the results so far are still saved.
- On exit: writes `results/<mode>-<YYYYMMDD-HHMM>.json` (settings, per-trial scores or watch events, summary) and prints `report(summary)`.
- `--record FILE` writes one JSON line per frame: `{"t": ..., "face": ..., "hands": [[[x, y], ...21], ...]}` with raw coordinates. Never pixels.

- [ ] **Step 1: Implement `run.py`.**
- [ ] **Step 2: Smoke check without the camera.** Run `.venv312\Scripts\python.exe experiments\gestures\run.py --help`. Expected: usage text, exit code 0.
- [ ] **Step 3: Live check (needs the owner at the webcam, with JARVIS watching off).** Run `python run.py practice --set palm_hold_s=0.2`. Expected: the preview shows landmarks and the right shape names. Each of the three gestures fires its real action at least once: the song changes, the volume moves, Task View opens and a window is picked. A results JSON file is written.
- [ ] **Step 4: Watch smoke.** Run `python run.py watch --minutes 1` while typing and talking. Expected: no Windows action happens (dry), and the report prints a per-hour line.
- [ ] **Step 5: Full unit suite.** Run `.venv312\Scripts\python.exe -m unittest discover -s experiments/gestures -v` and `npm run test:backend`. Expected: all OK.
- [ ] **Step 6: Commit** "Gesture test script: run.py with practice and watch modes".

---

## After this plan

The owner runs practice and watch sessions, and the thresholds are tuned with `--set` until the targets pass. Then we choose between the pointer and steps ways. The tuned values and the chosen way are written into the spec, and part 2 (into JARVIS) gets its own plan.
