# Changelog

What changed in JARVIS, newest first. Each entry is one merge into `main`.
JARVIS has no version numbers yet, so entries are named by date and pull request.

## 2026-12-14: Hand gestures

Control the desk PC with your hand in front of the webcam. Off by default: turn it on in
**Watching → Hand gestures**. Watching must be running.

### Added
- **Arming.** Gestures only count after you raise an open palm, or hold a pinch, still for a
  moment (0.2 s). They then stay armed for 5 s, and every gesture extends that. In a recorded
  15-minute session of ordinary desk work, accidental triggers fell from 26 to 1.
- **Window switch.**
  - **Open:** raise an open palm, bunch your fingertips and pull back slightly to open Task View.
  - **Choose:** move the bunched hand to choose a window.
  - **Pick or cancel:** open your hand to pick it, or drop your hand to cancel.
- **Songs.** Swipe left for the next song, swipe right for the previous one. Swipes do nothing
  when Windows reports that nothing is playing. If Windows can't tell, the swipe still acts.
- **Volume.** Pinch and slide.
- **Status in the Watching view:** whether gestures are ready, waiting for a raised palm, or
  unavailable, and the last gesture seen.
- **Live results (2026-12-13):** swipes 95%, volume 90%, window switch 93%.

### How it works
- Hand tracking runs inside the webcam process, at 20 frames a second while a hand is up and
  for 3 s after. Face, mood and posture tracking keep their normal rate.
- Hand tracking pauses during a heart-rate measurement.
- Task View is never left open. Stopping or pausing watching, turning gestures off, a
  heart-rate measurement, the camera dropping out, or the camera process crashing all close it.
- If the hand model is missing or hand tracking fails, gestures turn off and watching carries on.
- The room camera never runs gestures. They are for the desk webcam only.
- The gesture test script stays in `experiments/gestures/`, with practice, watch and live
  modes. It now uses the backend's copy of the gesture reader.

### Dependencies
- Pinned `winrt` packages, used to read Windows' "now playing" status.
- The MediaPipe hand landmarker model, added to the model manifest.

## 2026-12-05: Room camera, music player, voice and set-up ([#18](https://github.com/anityagan9urde/JARVIS/pull/18))

### Added
- **Room camera (a Tapo C200):**
  - **Connection and steering:** a local connection that turns the camera (pan and tilt),
    camera search, saved views and a step-by-step Room view to set it up.
  - **Room watching:** presence, posture and motion, with its own settings. Falls are seen by
    the room camera too.
  - **The room head:** JARVIS can turn the camera itself, within a motor budget, safety
    rules and quiet hours. It gestures with the camera, keeps room notes, and has tools to
    move, save a view, watch the room and look at it.
- **Music player:** a plain Spotify player (search, playlists, play, pause, skip, shuffle,
  volume, devices) with cover art. Mood music is now a switch, and choosing a song makes it
  step aside. New `play_music` and `mood_music` tools for JARVIS.
- **Set-up script:** checks the PC first (GPU memory, RAM, disk, CPU, Node, Python, Ollama) and
  stops before installing anything if a minimum isn't met. It then installs, pulls the model
  and downloads every model file. The README lists the PC JARVIS needs.
- **Turn off completely:** from the power button, `:off`, the tray or `--quit`, with the
  camera released cleanly. Start menu and desktop shortcuts with an icon.

### Changed
- **Voice:**
  - JARVIS speaks a sentence at a time and keeps long replies brief.
  - It stops at once when you start the mic, send a new message, press Esc or
    click **Stop talking**.
  - A connected headset takes over the voice. If a speaker disappears, the voice falls back
    to the Windows default.
- **Faces in a dim room:** the picture is brightened for the face models only (heart-rate
  readings keep the camera's own colours). A face with no light on it is refused.
- **Falls:**
  - A covered lens is no longer a fall.
  - Before asking if you're all right, JARVIS investigates first: keyboard and mouse use,
    the other camera turned to the desk, a second look. It keeps its reasons.
- The room camera is locked by default.

### Fixed
- Tests no longer touch the real Mood Music folder or Spotify account.
- Spotify's refusals are explained in plain words.
- The health loop ends quietly when the worker closes.

## 2026-11-19: Live heart rate ([#11](https://github.com/anityagan9urde/JARVIS/pull/11))

### Added
- Live heart rate, body state, mood and averages, on the Health page and available to JARVIS.
- A redesigned Health page: the measure button first, the live heart rate with a sparkline,
  and smooth right-now readouts.

### Changed
- Heart-rate readings that hold up in a real room:
  - The camera's exposure is held still while reading.
  - The colour is read from face-mesh skin.
  - The face is tracked between frames.
  - Readings must agree, and the number shown stays steady.

## 2026-11-19: Subtasks and formatted replies ([#10](https://github.com/anityagan9urde/JARVIS/pull/10))

### Added
- Subtasks, one level deep, for you and for JARVIS.
- Replies show their formatting (lists, bold, code), rendered safely.

## 2026-11-19: Fall check at the desk ([#9](https://github.com/anityagan9urde/JARVIS/pull/9))

### Fixed
- No fall is reported while your face is in view.
- The banner only shows while JARVIS is asking whether you're all right.
- Emotion threads are quiet.
- The heart-rate reading skips odd frames.

## 2026-11-18: Health ([#8](https://github.com/anityagan9urde/JARVIS/pull/8))

### Added
- **Health view** with spoken reminders and a keep-me-awake alarm (a sound and a banner),
  which Ctrl+Alt+S stops from anywhere.
- **Health checks:** fall confirmation, heart-rate bursts, a body summary and posture
  tracking, each check in its own file with its own tables.
- Health endpoints and tools for JARVIS.

### Changed
- A dark room still counts as you being present.

## 2026-11-18: Short recordings ([#7](https://github.com/anityagan9urde/JARVIS/pull/7))

### Fixed
- A quick tap on the mic gets a plain answer.
- A recording is released before the mic starts again.

## 2026-11-18: Watching and mood music ([#6](https://github.com/anityagan9urde/JARVIS/pull/6))

### Added
- **Watching:** a camera process that reads your face state, knows who you are, notices when
  you arrive and greets you. It restarts itself if it dies.
- **Mood music**, built on Mood Music's engine.
- **Watching and Music views.** The corner eye follows your face, and Ctrl+Alt+P pauses or
  resumes watching from anywhere.
- Look and music tools for JARVIS.

## 2026-11-17: Orb ([#5](https://github.com/anityagan9urde/JARVIS/pull/5))

### Changed
- The orb's new design: a gyroscope.

## 2026-11-17: Weather and air ([#4](https://github.com/anityagan9urde/JARVIS/pull/4))

### Added
- **Air quality** from several sources combined, with humidity correction and the standard
  AQI scales.
- **Weather** with history, alerts, a map grid and satellite images (with fallbacks if one
  fails), plus a one-line briefing.
- **Area feeds:** public cameras added by link. Private and local addresses are refused.
- **Views:** an air and weather view, an air map and a camera wall. JARVIS gets a
  `get_weather` tool.

## 2026-11-17: Interface ([#3](https://github.com/anityagan9urde/JARVIS/pull/3))

### Added
- The orb, the Flow and Engine layouts, and the pixel eye.
- Live conversation: replies stream in as JARVIS writes them.
- A `show` tool so JARVIS can open views.

## 2026-11-17: Brain and voice ([#2](https://github.com/anityagan9urde/JARVIS/pull/2))

### Added
- **The agent:**
  - It works in turns and asks your approval before acting.
  - It has memory, skills, hooks and built-in tools, and can draft and check its own work.
  - Model calls are guarded and wait their turn for the GPU.
- **Voice:**
  - Hearing runs on the GPU first. JARVIS speaks in the Kokoro voice, and you choose the
    speaker.
  - Model downloads are pinned.
  - A round-trip check tests hearing and speaking together.
- An agent panel, and the command box now goes through the agent.

## 2026-11-17: Groundwork ([#1](https://github.com/anityagan9urde/JARVIS/pull/1))

### Added
- **The worker:**
  - It runs on Python 3.12 and refuses any request without its token.
  - All outside traffic goes through one gateway.
  - It has a vault for settings and a ledger.
- **The desktop shell:** a random worker port, a strict page policy and a hook that scans
  for secrets.
- **Model bake-off:** Gemma 4 12B became the default model.
