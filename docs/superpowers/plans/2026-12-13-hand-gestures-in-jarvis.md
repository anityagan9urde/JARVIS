# Hand Gestures in JARVIS Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The tuned hand gestures (songs, volume, window switch, with arming) work inside JARVIS while watching is on, behind an on/off setting that is off by default.

**Architecture:** The gesture reader and hand shapes move from `experiments/gestures/` into `backend/app/perception/` as the only copy. The webcam process (`child.py`) gains a hand stage: MediaPipe's hand landmarker runs on every frame while gestures are on, the loop speeds up to 20 fps while a hand is up, and gesture events cross to the worker like the face events do. In the worker, a perception listener turns gesture events into Windows input, and checks Windows' media status before acting on a swipe.

**Tech Stack:** Python 3.12, MediaPipe Tasks (HandLandmarker), ctypes `SendInput`, `winrt` Windows.Media.Control, FastAPI, React + TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-05-hand-gestures-design.md` (read "Part 1 results" and "Part 2" with its decisions).

## Global Constraints

- Gestures are off by default and the choice is remembered (`perception.settings` in the vault, key `gestures`).
- Gestures only work while watching is on and not paused.
- No frame ever leaves the webcam process; only small event dicts cross.
- Swipes act only while something is playing, read from Windows' media status; if the status cannot be read, swipes act.
- Nothing is sent except: Win+Tab, arrow keys, Enter, Esc, one left click (pointer way), media next/previous, volume up/down.
- Task View is never left open: gestures off, watching paused or stopped, or the webcam process ending sends the cancel.
- A missing hand model disables gestures only; watching carries on.
- Pointer is the default Task View way; steps stays available as a setting value (`select`).
- New Python packages are pinned with hashes in `backend/requirements.txt` (pip-compile, command in its header).
- Backend tests: `.venv312\Scripts\python.exe -m unittest discover -s tests` from the repo root. Front end: `npm run typecheck`, `npm run test:frontend`.
- The tuned `Settings` defaults in the reader do not change in this plan.

## Review Focus

1. The webcam process dies (native crash) while Task View is open: the worker must send the cancel (Esc, pointer restored) when it sees `stopped` or the process gone. Test in Task 2.
2. Gestures turned off, or watching paused, mid window switch: the child aborts the reader and emits the cancel. Test in Task 4.
3. The hand model file is missing: watching runs as before, `gestures_available` is false, no crash loop. Test in Task 4.
4. Media status unreadable (package missing, call throws or hangs): swipes still act, within 1 s. Test in Task 3.
5. A pulse measurement starts while a hand is up: the burst runs at its own rate with no hand stage, and gestures resume after. Test in Task 4.

---

### Task 1: One copy of the reader, in the backend

**Files:**
- Move: `experiments/gestures/shapes.py` → `backend/app/perception/hand_shapes.py`
- Move: `experiments/gestures/reader.py` → `backend/app/perception/gestures.py`
- Move: `experiments/gestures/fake_hands.py` → `tests/fake_hands.py`
- Move: `experiments/gestures/test_shapes.py` → `tests/test_hand_shapes.py`; `experiments/gestures/test_reader.py` → `tests/test_gesture_reader.py`
- Create: `experiments/gestures/backend_path.py`
- Modify: `experiments/gestures/run.py`, `trials.py`, `test_trials.py`, `actions.py`, `test_actions.py` (imports only)

**Interfaces:**
- Produces: `app.perception.gestures.{Event, Settings, Reader}` and `app.perception.hand_shapes.{Hand, centre, size, is_open, is_bunch, is_pinch, largest}`, unchanged from the experiment.

- [ ] **Step 1:** `git mv` the five files. In `gestures.py`, `from .hand_shapes import ...`. In `fake_hands.py` and the two moved tests, import from `app.perception...` after `import support` (as the other tests in `tests/` do, so `app` is importable).
- [ ] **Step 2:** `backend_path.py` inserts `<repo>/backend` at the front of `sys.path`; `run.py`, `trials.py`, `actions.py` and the two remaining experiment tests `import backend_path` first, then take `Event`, `Reader`, `Settings`, `Hand`... from `app.perception`. Drop `run.py`'s own `sys.path.insert` in `model_file`.
- [ ] **Step 3: Verify**
  Run: `.venv312\Scripts\python.exe -m unittest tests.test_hand_shapes tests.test_gesture_reader -v`, then `.venv312\Scripts\python.exe -m unittest discover -s experiments/gestures`, then `.venv312\Scripts\python.exe experiments/gestures/run.py live --help`
  Expected: all reader and shape tests pass from the new place (102 tests minus the experiment's actions and trials tests), the experiment's remaining tests pass, the help prints.
- [ ] **Step 4: Commit** `git commit -m "Hand gestures: the reader and hand shapes move into the backend as the one copy"`

### Task 2: Gesture actions in the worker

**Files:**
- Create: `backend/app/perception/gesture_actions.py` (from `experiments/gestures/actions.py`, which is deleted; the experiment imports this one)
- Move: `experiments/gestures/test_actions.py` → `tests/test_gesture_actions.py`, then extend it

**Interfaces:**
- Consumes: `Event` from Task 1.
- Produces:
  - `Actions(keys: Keys, dry: bool = False, playing: Callable[[], bool | None] | None = None)` with `handle(event: Event) -> str | None` (unchanged behaviour, plus the gate) and property `taskview_open -> bool`.
  - `WinKeys` (unchanged).
  - `GestureListener(actions: Actions, enabled: Callable[[], bool])` with `on_perception(kind: str, event: dict) -> None`, the shape of `Perception.listeners`.
  - The child's event dict (Task 4 emits it): `{"kind": "gesture", "gesture": <Event.kind>, "t": float, "detail": dict}`.

- [ ] **Step 1: Write the failing tests** (in `tests/test_gesture_actions.py`, with the existing `FakeKeys`)

```python
def test_swipe_is_ignored_when_nothing_plays(self):
    actions = Actions(FakeKeys(), playing=lambda: False)
    self.assertIsNone(actions.handle(Event("next", 1.0)))
    self.assertEqual(actions.keys.pressed, [])

def test_swipe_acts_when_media_status_is_unknown(self):     # Review Focus 4
    actions = Actions(FakeKeys(), playing=lambda: None)
    actions.handle(Event("previous", 1.0))
    self.assertEqual(actions.keys.pressed, [(MEDIA_PREV_TRACK,)])

def test_volume_ignores_the_media_status(self):
    actions = Actions(FakeKeys(), playing=lambda: False)
    actions.handle(Event("volume_up", 1.0))
    self.assertEqual(actions.keys.pressed, [(VOLUME_UP,)])

def test_listener_turns_gesture_events_into_keys(self):
    keys = FakeKeys(); listener = GestureListener(Actions(keys), enabled=lambda: True)
    listener.on_perception("gesture", {"kind": "gesture", "gesture": "volume_down", "t": 1.0, "detail": {}})
    self.assertEqual(keys.pressed, [(VOLUME_DOWN,)])

def test_listener_does_nothing_when_gestures_are_off(self):
    keys = FakeKeys(); listener = GestureListener(Actions(keys), enabled=lambda: False)
    listener.on_perception("gesture", {"kind": "gesture", "gesture": "next", "t": 1.0, "detail": {}})
    self.assertEqual(keys.pressed, [])

def test_process_ending_closes_an_open_taskview(self):       # Review Focus 1
    keys = FakeKeys(); listener = GestureListener(Actions(keys), enabled=lambda: True)
    listener.on_perception("gesture", {"kind": "gesture", "gesture": "taskview_open", "t": 1.0, "detail": {}})
    listener.on_perception("stopped", {"kind": "stopped"})
    self.assertEqual(keys.pressed[-1], (ESC,))
    listener.on_perception("stopped", {"kind": "stopped"})       # only once
    self.assertEqual(sum(p == (ESC,) for p in keys.pressed), 1)

def test_other_events_are_ignored(self):
    keys = FakeKeys(); GestureListener(Actions(keys), enabled=lambda: True).on_perception("mood", {"kind": "mood"})
    self.assertEqual(keys.pressed, [])
```

- [ ] **Step 2: Run** `.venv312\Scripts\python.exe -m unittest tests.test_gesture_actions -v`. Expected: the new tests fail (no `playing`, no `GestureListener`); the moved ones pass.
- [ ] **Step 3: Implement.**
  - The gate applies to `next` and `previous` only: act unless `playing()` returns exactly `False`.
  - `taskview_open` is true from a `taskview_open` event until `pick` or `cancel`.
  - The listener rebuilds `Event(event["gesture"], event["t"], event["detail"])`. On `stopped`, or `status` with camera `paused`, it handles a synthetic `Event("cancel", ...)` if `taskview_open`.
  - It catches and logs any exception from `handle`, because a listener must not break the manager's reading thread.
- [ ] **Step 4: Run** the same command. Expected: all pass. Then run `.venv312\Scripts\python.exe -m unittest discover -s experiments/gestures` and expect it to pass.
- [ ] **Step 5: Commit** `git commit -m "Hand gestures: actions and a perception listener in the worker; swipes wait for something playing"`

### Task 3: Windows media status

**Files:**
- Create: `backend/app/perception/media_status.py`
- Modify: `backend/requirements.in`, `backend/requirements.txt`
- Test: `tests/test_media_status.py`

**Interfaces:**
- Produces: `playing(timeout_s: float = 1.0) -> bool | None`. `True` means a media session is playing, `False` means none is, and `None` means unknown (the package is missing, or the call throws or times out).

- [ ] **Step 1: Write the failing tests**

```python
def test_unknown_when_the_package_is_missing(self):
    with mock.patch.dict(sys.modules, {"winrt.windows.media.control": None}):
        self.assertIsNone(media_status.playing())

def test_unknown_when_windows_hangs(self):                      # Review Focus 4
    async def never(): await asyncio.sleep(10)
    with mock.patch.object(media_status, "_any_playing", never):
        started = time.monotonic()
        self.assertIsNone(media_status.playing(timeout_s=0.2))
        self.assertLess(time.monotonic() - started, 1.0)

def test_true_and_false_pass_through(self):
    for value in (True, False):
        async def answer(): return value
        with mock.patch.object(media_status, "_any_playing", answer):
            self.assertIs(media_status.playing(), value)
```

- [ ] **Step 2: Run** `.venv312\Scripts\python.exe -m unittest tests.test_media_status -v`. Expected: an ImportError (the module doesn't exist yet).
- [ ] **Step 3: Implement.**
  - `async def _any_playing() -> bool` imports `GlobalSystemMediaTransportControlsSessionManager` and `GlobalSystemMediaTransportControlsSessionPlaybackStatus` from `winrt.windows.media.control` inside the function. It awaits `request_async()`, and returns true if any session in `get_sessions()` has `get_playback_info().playback_status == PLAYING`.
  - `playing()` runs it with `asyncio.run(asyncio.wait_for(_any_playing(), timeout_s))` in a fresh daemon thread, joined with `timeout_s + 0.2`. Any exception, a timeout or an ImportError returns `None`; log once at warning level.
- [ ] **Step 4: Pin the packages.** Add `winrt-runtime`, `winrt-Windows.Media.Control`, `winrt-Windows.Foundation` and `winrt-Windows.Foundation.Collections` to `backend/requirements.in`. Regenerate with the pip-compile command in the header of `requirements.txt`; if pip-compile is missing, first run `.venv312\Scripts\python.exe -m pip install pip-tools`. Install into `.venv312` with `pip install --require-hashes -r backend/requirements.txt`.
- [ ] **Step 5: Run** the tests again (expect all to pass), then `.venv312\Scripts\python.exe -c "from app.perception import media_status; print(media_status.playing())"` from `backend/`. Expected: `True` with music playing, `False` with nothing playing.
- [ ] **Step 6: Wire it.** In Task 5, the worker builds `Actions(WinKeys(), playing=media_status.playing)`.
- [ ] **Step 7: Commit** `git commit -m "Hand gestures: read whether anything is playing from Windows' media status, pinned winrt packages"`

### Task 4: The hand stage in the webcam process

**Files:**
- Modify: `backend/app/perception/child.py`
- Test: `tests/test_gesture_stage.py` (pure parts), `tests/test_perception_process.py` (wiring)

**Interfaces:**
- Consumes: `Reader`, `Settings`, `Hand`, `largest` from Task 1. The gesture event dict defined in Task 2.
- Produces:
  - In `child.py`, constants `GESTURE_FPS = 20.0` and `HAND_KEEP_S = 3.0`.
  - `HandTracker(model_path: str | None)` with `process(frame, timestamp_ms: int) -> list[list[tuple[float, float]]]`: raw, unmirrored (x, y) points, 21 per hand, at most 2 hands. It uses VIDEO mode and keeps timestamps increasing, the same as `PoseTracker`.
  - `GestureStage(settings: Settings | None = None)`:
    - `feed(raw_hands, face: bool, t: float) -> list[dict]`: gesture event dicts, plus `{"kind": "hands", "armed": bool}` when armed changes.
    - `abort(t: float) -> list[dict]`.
    - `active(t: float) -> bool`: a hand seen within `HAND_KEEP_S`, or the reader not idle.
  - `intervals(fps: float, live: bool, gestures_active: bool) -> tuple[float, float]` returns `(full_every_s, loop_every_s)`.
    - `full_every_s` is `1 / max(fps, LIVE_FPS)` while `live`, else `1 / fps`.
    - `loop_every_s` is `min(full_every_s, 1 / GESTURE_FPS)` while `gestures_active`, else `full_every_s`.
  - `Parts.hands: Callable[[str | None], Any] | None = None`. `real_parts()` sets it to `HandTracker`.
  - Config keys: `gestures` (bool) and `models["hand"]`. Command: `("gestures", bool)`.
  - New events: `{"kind": "gestures", "available": bool}`, emitted once the hand tracker loads or fails.

- [ ] **Step 1: Write the failing pure tests** (`tests/test_gesture_stage.py`, using `tests/fake_hands.py`; raw hands are `[(1 - x, y) for (x, y) in hand.points]` so that mirroring gives the fake back)

```python
def test_still_palm_then_flick_gives_next(self):
    stage = child.GestureStage(); out = []
    for hand, face, t in held(then(still_palm(0.35), swipe(0.75, 0.25, 0.3))):
        out += stage.feed([raw(hand)], face, t)
    self.assertEqual([e["gesture"] for e in out if e["kind"] == "gesture"], ["next"])
    self.assertEqual([e["armed"] for e in out if e["kind"] == "hands"], [True])

def test_abort_mid_taskview_emits_cancel(self):                  # Review Focus 2
    stage = child.GestureStage(); t = 0.0
    for hand, face, t in window_switch_until_open():               # palm, bunch, pull back, then stop
        stage.feed([raw(hand)] if hand else [], face, t)
    self.assertEqual([e["gesture"] for e in stage.abort(t + 0.1)], ["cancel"])

def test_active_while_a_hand_is_up_and_for_three_seconds_after(self):
    stage = child.GestureStage(); stage.feed([raw(open_hand(0.5, 0.4, 0.2))], True, 10.0)
    self.assertTrue(stage.active(12.9)); self.assertFalse(stage.active(13.1))

def test_intervals(self):
    self.assertEqual(child.intervals(8, False, False), (0.125, 0.125))
    self.assertEqual(child.intervals(8, False, True), (0.125, 0.05))
    self.assertEqual(child.intervals(8, True, True), (1 / 15, 0.05))
```

(`held`, `then`, `still_palm`, `swipe` and `window_switch` are already in `tests/test_gesture_reader.py`; import them from there, and add `window_switch_until_open` beside them.)

- [ ] **Step 2: Run** `.venv312\Scripts\python.exe -m unittest tests.test_gesture_stage -v`. Expected: AttributeError (`GestureStage` and `intervals` are not defined yet).
- [ ] **Step 3: Implement `HandTracker`, `GestureStage` and `intervals`.** `GestureStage.feed` picks `largest([Hand.from_raw(h) for h in raw_hands])`, calls `reader.update`, and turns each `Event` into the Task 2 dict.
- [ ] **Step 4: Run** the tests again. Expected: they pass.
- [ ] **Step 5: Write the failing wiring tests** in `tests/test_perception_process.py`.
  - `World` gets `hand_script`, a function from the seconds since the start to a fake hand (or None), and `hands_broken`.
  - `parts()` gets `hands=lambda path: <tracker returning [raw(world.hand_script(now))]>`, which raises if `hands_broken`.
  - The config gains `"gestures": True`.

```python
def test_a_flick_reaches_listeners_as_a_gesture(self):
    self.world.hand_script = palm_then_flick_left          # still raised palm 0.6 s, flick over 0.15 s, then held
    self.start()
    self.assertTrue(wait_for(lambda: any(p.get("gesture") == "next" for p in self.payloads)))

def test_gestures_off_mid_taskview_cancels(self):           # Review Focus 2
    self.world.hand_script = palm_bunch_pull_then_hold        # opens Task View, then keeps the bunch up
    self.start()
    self.assertTrue(wait_for(lambda: any(p.get("gesture") == "taskview_open" for p in self.payloads)))
    self.perception._send("gestures", False)
    self.assertTrue(wait_for(lambda: any(p.get("gesture") == "cancel" for p in self.payloads)))

def test_pause_mid_taskview_cancels(self):                  # Review Focus 2
    # as above, with self.perception.pause() instead of the gestures command

def test_missing_hand_model_leaves_watching_working(self):  # Review Focus 3
    self.world.hands_broken = True
    self.start()
    self.assertTrue(wait_for(lambda: "mood" in self.events))
    self.assertTrue(any(p.get("kind") == "gestures" and p["available"] is False for p in self.payloads))

def test_pulse_burst_skips_the_hand_stage(self):            # Review Focus 5
    # a hand up throughout; measure_pulse(0.5); the fake hand tracker records calls with world.pulse_running;
    # assert no hand call happened while the burst ran, and gesture events resume after the vitals event
```

- [ ] **Step 6: Run** `.venv312\Scripts\python.exe -m unittest tests.test_perception_process -v`. Expected: the new tests fail; the old ones pass.
- [ ] **Step 7: Wire `run()`.**
  - The hand tracker is built beside the pose tracker, only when `config["gestures"]` and `parts.hands` exist. A failure sets `hands_failed`, emits `gestures available False`, and is never retried in a loop. Success emits `gestures available True`.
  - **Every iteration, after the frame is read:** if gestures are on, the tracker exists and `pulse is None`, feed the stage with the latest `face`, and emit its events.
  - **The face, mood, identity, quality and pose work (the "full step")** runs only when `t >= next_full`, or while a pulse burst runs. After it runs, `next_full = t + full_every_s`.
  - **The sleep at the end** uses `loop_every_s`, computed from `intervals(fps, live is not None, stage.active(t))`.
  - **Abort the stage** (and emit its cancel) on `("gestures", False)`, on `pause`, and in the `finally` before `stopped`.
  - `("gestures", True)` turns the stage back on and builds the tracker if it is missing.
  - Close the hand tracker in `finally`, like the pose tracker.
- [ ] **Step 8: Run** the whole backend suite: `.venv312\Scripts\python.exe -m unittest discover -s tests`. Expected: OK.
- [ ] **Step 9: Commit** `git commit -m "Hand gestures: a hand stage in the webcam process, 20 fps only while a hand is up"`

### Task 5: Setting, worker wiring and API

**Files:**
- Modify: `backend/app/perception/manager.py`, `backend/app/main.py`
- Test: `tests/test_perception_api.py`, `tests/test_perception_process.py`

**Interfaces:**
- Consumes: `GestureListener`, `Actions`, `WinKeys` (Task 2); `media_status.playing` (Task 3); the child config, command and events (Task 4).
- Produces:
  - `DEFAULTS["gestures"] = False`.
  - `Perception.set_gestures(connection, on: bool) -> dict`, which saves the setting and sends `("gestures", on)` if running.
  - `_launch` passes `config["gestures"]` from the settings.
  - State gains `gestures_available: bool | None`, `armed: bool` and `last_gesture: {"kind": str, "at": float} | None`. `point` and `step` events are not stored.
  - `POST /perception/settings` accepts `gestures: bool`. A change does not restart the webcam process.
  - `perception_config()` adds `models["hand"]` (`models.path("hand-landmarker") / "hand_landmarker.task"`), guarded like the pose model, so a failure leaves it `None`.

- [ ] **Step 1: Write the failing tests**
  - In the API tests: `POST /perception/settings {"gestures": true}` and then `GET /perception` show `settings.gestures == True`. A fresh vault shows `False`. A `gestures` change sends the command and does not call `stop`/`start`; patch `perception.stop` and assert it was not called.
  - In the process tests: after `set_gestures(connection, True)` and `start()`, the child config the runner received has `gestures` true. A `hands` event sets `snapshot()["armed"]`. A `next` gesture sets `last_gesture.kind`, and a `point` event leaves it alone.
- [ ] **Step 2: Run** `.venv312\Scripts\python.exe -m unittest tests.test_perception_api tests.test_perception_process -v`. Expected: the new tests fail.
- [ ] **Step 3: Implement.**
  - In `main.py`, after `perception` is created, build `gesture_listener = GestureListener(Actions(WinKeys(), playing=media_status.playing), enabled=lambda: <settings gestures and watching running and not paused>)` and append `gesture_listener.on_perception` to `perception.listeners`.
  - Build `WinKeys()` lazily on the first event, so tests and non-Windows imports never touch `user32`.
- [ ] **Step 4: Run** the whole backend suite. Expected: OK.
- [ ] **Step 5: Commit** `git commit -m "Hand gestures: a remembered on/off setting, off by default, and the worker sends the input"`

### Task 6: Watching view and README

**Files:**
- Modify: `src/types.ts` (adds `settings.gestures: boolean`, `gestures_available: boolean | null`, `armed: boolean`, `last_gesture: { kind: string; at: number } | null`), `src/api.ts` (the `perceptionSettings` body takes `gestures?: boolean`), `src/views/Watching.tsx`, `README.md`

- [ ] **Step 1:** In `Watching.tsx`, add a `Hand gestures` section (an `h3`) after the camera controls, shown whether or not watching is live.
  - A button: `Turn hand gestures on` / `Turn hand gestures off`, which calls `api.perceptionSettings({ gestures: !state.settings.gestures })` through the existing `run` helper.
  - Exact copy, as a `view-note`: "Control the PC with one hand while watching is on. Hold an open palm still for a moment first. Then flick left for the next song or right for the previous one (only while something is playing), pinch and slide up or down for the volume, or bunch your fingertips and pull back for Task View: move to choose, open your hand to pick, drop it to cancel."
  - While on and live, show one line:
    - `gestures_available === false`: "The hand model is missing, so gestures are off."
    - otherwise, while `armed`: "Ready for a gesture."
    - otherwise: "Raise an open palm to start."
    - Add ` Last: <kind words>.` when `last_gesture` is set. The words are: next → next song, previous → previous song, volume_up → volume up, volume_down → volume down, taskview_open → Task View, pick → picked a window, cancel → cancelled.
- [ ] **Step 2:** In `README.md`, under "Watching, mood music and greetings", add a short "Hand gestures" paragraph with the same gesture list. Note that it is off by default and turned on in the Watching view, and that it doesn't work over windows running as administrator.
- [ ] **Step 3: Verify** with `npm run typecheck`, then `npm run test:frontend`, then `npm run build`. Expected: no errors.
- [ ] **Step 4: Commit** `git commit -m "Hand gestures: on/off and status in the Watching view, README section"`

### Task 7: Live check with the owner

- [ ] **Step 1:** Fetch the hand model if needed (`.venv312\Scripts\python.exe scripts/fetch-models.py`). Start JARVIS the usual way (README "Run in VS Code on Windows"), turn watching on, then turn hand gestures on in the Watching view.
- [ ] **Step 2:** The owner tries each gesture once:
  - next and previous with music playing, and once with nothing playing (expect no action)
  - volume up and down
  - window switch with a pick and with a cancel
  - pause watching with Ctrl+Alt+P mid window switch (expect Task View to close)
- [ ] **Step 3:** Read the Watching view's processor figure with a hand up and with no hand. Record both in the ledger.
- [ ] **Step 4:** Record the outcome in the ledger. Any failure goes to systematic debugging before the final review.
