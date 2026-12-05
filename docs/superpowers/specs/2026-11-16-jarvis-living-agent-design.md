# JARVIS living agent: design

*Date: 2026-11-16. Status: draft for approval. Nothing here is built yet.*

## What this is and why

JARVIS today is a local task and goal console with optional text chat. The owner wants it to become a living agent on their own PC: one that watches them through cameras, speaks, plays music that fits their mood, raises alerts in rare situations, greets them when they come home, learns their habits, and carries out management tasks by itself or through helper agents. The GPU is mostly idle and should do the heavy work. The CPU must stay free for the owner's other tasks.

This is about ten projects, not one. They share one brain and one perception pipeline, so they are designed together here and built in phases.

## Core principle: maximum intelligence from this machine

Every design choice in this document answers to one rule. **JARVIS derives its intelligence locally, from the hardware listed below, and the goal is to extract more capability from that hardware than accepted practice says is possible.**

The accepted way is to make an assistant smarter by calling a bigger model in the cloud. This project bets on the opposite: a small model becomes far more capable when the system around it is designed well. The thesis to prove or disprove is this:

> A 9 to 12 billion parameter model on one consumer GPU, given structured memory of one person, verification, and the machine's idle time, can match a frontier cloud model on that person's own tasks.

**The rules that follow from it:**

1. **No cloud thinking.** No request is ever answered by an outside model. When JARVIS does not know, it says so. The existing Codex handoff is the one exception: it stays as a tool the owner invokes on purpose, and it is never a silent fallback.
2. **Compile, don't re-think.** When the model solves the same kind of situation several times, the system turns that solution into something cheaper: a stored procedure, a rule, or a small classifier, each with a test that proves it still works. Intelligence moves downward over time, from the model to skills to reflexes. The model's attention is saved for what is new.
3. **Idle time is compute.** The GPU sits unused most of the day and all night. JARVIS uses that time. It retries the day's hard or failed questions with far more effort, prepares answers for what the owner is likely to ask tomorrow, condenses memory, and tests its own stored skills.
4. **Think longer instead of bigger.** A small model that drafts several answers, checks them with tools, and keeps the one that passes can beat a single pass from a larger model. Effort is budgeted by urgency: a reflex in a blink, a spoken answer in a second, a hard problem overnight.
5. **Tools over tokens.** The model writes a query or a short program and lets the CPU compute the exact answer, instead of reasoning in prose. Facts live in a database and are fetched when needed, not carried in the model's context.
6. **The smallest model that can do the job.** A tiny model handles sorting and extraction, the main model reasons, and a learned router decides which to wake, escalating only when confidence is low.
7. **Pixels become symbols early.** The model reads events and numbers. It looks at an image only when it asks to.
8. **Depth on one person beats breadth on everyone.** JARVIS serves one owner, one home, one routine. Personal baselines, corrections, and memory replace the parameters a general model spends on everyone else. An experiment tests whether training a small personal adapter overnight on the owner's corrections helps, and whether it fits in 12 GB.
9. **Know what you know.** Every answer and detection carries a confidence that is checked against outcomes, so the system learns when to trust itself.
10. **A ledger for the hardware.** GPU memory, GPU time, CPU cores, RAM, and disk each have a budget and a measured use. Idle capacity is treated as waste to be put to work: a second model held in RAM for instant swap, saved model contexts on the fast disk so a conversation resumes without recomputing, and spare CPU cores for exact computation.

**How it is measured.** A private benchmark is built from the owner's real tasks and grows every week. The headline number is tasks solved correctly per unit of compute on this machine. Comparing against cloud models is how the thesis gets tested, and that comparison runs only on tasks the owner has approved for sending out, or on rewritten stand-ins. Negative results are reported as plainly as positive ones.

**The honest limit.** A model this size has real ceilings. Long chains of original reasoning and large coding tasks will not match the best cloud models. The claim is narrower and testable: on one person's recurring life and work, system design can close most of the gap. None of the techniques above is new by itself. The contribution would be combining them on one machine, for one person, and measuring the result over months.

## What exists today (checked 2026-11-16)

| Item | State |
|---|---|
| Repo | Local only. No commits, no remote. Nothing was ever pushed. |
| App | Electron + React + Vite shell, Python FastAPI worker, SQLite, tray, scheduler |
| Model | Code expects `qwen3.5:9b`. Only `qwen3.5:4b` is installed in Ollama, so chat currently falls back to the "unavailable" reply. |
| Speech | faster-whisper `base.en` on **CPU**. Speaking uses the browser's built-in voice. |
| Camera | One-shot capture only, from the renderer |
| moodmusic repo | Branch `feature/mood-music` holds a **working app with tests**: nine face states, eight song groups, Spotify and Last.fm, calibration, corrections. Python 3.12, MediaPipe, HSEmotion, PySide6. Only `app/worker.py` in the logic layers depends on Qt. The `master` branch holds documents only. |
| Tapo camera | C200, hardware version 3.0 |
| Spotify | Premium, confirmed by the owner |
| Hardware | RTX 4070 SUPER 12 GB (about 1 GB in use, 8% load), Ryzen 7 7800X3D, 31 GB RAM, Kreo Owl webcam, Python 3.12 and 3.14, Node 24 |

## Goals

1. JARVIS is a local model on the GPU that can call tools and spawn helper agents.
2. A new interface built around a living orb that pulses with JARVIS's voice.
3. Mood-based music from the moodmusic design, inside JARVIS.
4. Rare-event alerts: fall detection, and a loud retro synth alarm when the owner looks asleep.
5. A greeting when the owner arrives home.
6. JARVIS can choose which speaker it talks through.
7. The Tapo camera becomes a movable eye with no Tapo cloud in the loop.
8. It learns from the owner over time.
9. Orchestration techniques measured well enough to publish.
10. A dedicated health module that owns everything about the owner's wellbeing and grows over time.
11. A small pixel-art eye in the bottom-right corner: the minimised, living form of JARVIS.
12. The Tapo camera has body language and a personality: it shakes for no, nods for yes, and wanders on its own.

## Non-goals for now

- The robot arm. The tool interface is designed so an arm can be added later as one more tool family.
- Mobile app, remote access, multi-user support.
- Packaged installer. The moodmusic goal of a public Windows and macOS release is dropped; this is the owner's machine only. *(My call.)*
- Medical-grade fall detection. This is a best-effort home alert, not a safety device.

## Anti-goals

- JARVIS eats the CPU or stutters games and other work.
- False alarms. A siren when the owner blinks slowly, or a fall alert when they bend to pick something up, would get the feature switched off within a week.
- Video or face images saved to disk or sent off the machine.
- An agent that deletes files, installs software, sends messages, or spends money without review.
- Music that jumps around on a two-second frown. This is carried over from the moodmusic design.

## Architecture

    cameras --> Perception service --> event bus --> Orchestrator (local LLM) --> tools / helper agents
    (webcam,    (cheap detectors,      (symbols,     (wakes only when needed)     (tasks, music, voice,
     Tapo)       always on, GPU)        not frames)                                camera move, Codex)
                                            |
                                            +--> reflexes (no LLM): sleep alarm, fall check-in, greeting, mood music
                                            +--> UI over WebSocket: orb, status, activity

Three layers, each cheaper and faster than the one above it:

1. **Reflexes.** Fixed rules on detector output. They react in under a second and never wait for the LLM.
2. **Perception.** Small models at 5 to 8 frames per second turn video into symbols such as "face present, eyes closed 40 s".
3. **Brain.** The LLM sees symbols and short text, and looks at an actual image only when it asks for one.

### 1. The brain

**Model choice.** Two models fit this card. Published comparisons are secondary sources and disagree with each other.

| | Qwen3.5 9B (Q6) | Gemma 4 12B (QAT Q4) |
|---|---|---|
| VRAM at 16k context | about 7.3 GB | about 7.8 GB |
| Speed on a 12 GB card | faster, about 42 tok/s on a 3060 | about 32 tok/s on a 3060 |
| Tool use (TAU2, reported) | 79.1% | 69.0% |
| Vision (MMMU-Pro, reported) | 70.1 | 69.1 |
| Other | already wired into JARVIS | audio input, said to hold long tool chains better |

**Decision after the bake-off on this PC (2026-11-16): Gemma 4 12B is the default.** The published figures above did not hold here. On 66 JARVIS tool-calling cases, measured through Ollama:

| | Gemma 4 12B | Qwen3.5 9B | Qwen3.5 4B |
|---|---|---|---|
| Cases passed | 66 of 66 | 65 of 66 | 64 of 66 |
| Tokens per second | 125 | 75 | 118 |
| GPU memory used | 9.2 GB | 6.7 GB | 4.1 GB |

Gemma is the most accurate and the fastest, and it costs 2.5 GB more memory. Qwen3.5 9B is the fallback if memory gets tight once speech and perception join. Qwen3.5 4B is the small-model candidate for the router. The full report and its limits are in `docs/bakeoff/2026-11-16.md`. Vision is untested until real camera frames exist in phase 4. The model sits behind one interface, so the choice is a config value.

**VRAM budget (12 GB):** desktop 1 GB, LLM 9 GB, speech-to-text 1 GB, perception models 0.5 GB, about 0.5 GB spare. This is tight. Text-to-speech runs on CPU because it is small, and speech-to-text moves to CPU too if the budget is breached.

**Agent loop.** Replace the regex-and-chat `/command` endpoint with a tool-calling loop. Tools are typed and allowlisted, as the existing product plan requires. First tool set: goals and tasks, missions, memory read and write, look (grab a frame from a camera), speak, set output device, music control, move camera, run Codex job, spawn helper.

**Orchestration at the level of Claude Code, run locally.** The owner wants the same quality of agent harness that Claude Code provides, driven by the local model. The harness, not the model, supplies most of that quality, so phase 1 builds these parts:

- A streaming tool loop that runs tools in parallel when they are independent and feeds results back until the task is done.
- Helper agents with their own context, tool list, and brief, as described below.
- A task list the agent keeps and updates for multi-step work, visible in the interface.
- A plan mode: the agent explores read-only, proposes a plan, and acts after approval.
- Permission modes and per-tool rules, with the review gate for risky actions.
- Context management: automatic summarising when a conversation grows long, and results too large for context saved to disk and read back in parts.
- Skills: named, reusable procedures loaded only when relevant. This is also where compiled reasoning lives.
- Hooks: owner-defined checks that run before or after a tool call.
- Persistent memory files and a project instruction file read at the start of each session.
- A full transcript of every session for the Engine layout and the benchmark.

A small model fails differently from a large one, so the harness adds guards that Claude Code does not need: strict validation and repair of tool arguments, loop detection, a cap on steps per task, and the drafting and checking described in Core principle.

**Phase 1 status (2026-11-16).** Built and tested: the tool loop with parallel read tools, helper agents, the working task list, plan mode, three permission modes with an approval gate, context compaction and large-result spill, skills, hooks, sealed memory, a standing instruction file, sealed transcripts, and the small-model guards. Also built: drafting and checking for high-effort answers, GPU-first hearing, the Kokoro voice, and speaker choice. Deferred with reasons:

- **Model router.** Gemma uses 9.2 GB, so the 4 GB small model cannot sit beside it on the card. The instant fast paths in the command box are the cheap tier for now.
- **Token streaming.** The interface shows steps after each turn. Streaming arrives with the phase 2 interface.

**Helper agents.** A helper is a fresh context on the same model with a narrow tool list and a written brief. It returns a short report. One GPU means helpers run one at a time, in a priority queue. Safety events jump the queue. Heavy coding work goes to the existing Codex handoff.

**Permissions.** Unchanged from the product plan. Reading and drafting run unattended. Deleting files, installing software, external messages, purchases, and publishing need review.

### 2. Voice and speaker choice

- **Hearing:** move faster-whisper to the GPU with a larger model. Keep push-to-talk first. Wake word comes later.
- **Speaking:** Kokoro text-to-speech in the worker. The audio stream goes to the renderer for playback. *(My call. The built-in browser voice gives no amplitude data and cannot be routed.)*
- **Speaker selection:** the renderer lists output devices and routes JARVIS's audio with `setSinkId`. The choice is exposed to the model as a tool, so "talk through the USB speakers" works. This changes only JARVIS's own audio, not the Windows default. Spotify playback has its own device picker through Spotify Connect.

### 3. The orb interface

In Age of Ultron, JARVIS appears as a warm orange-gold sphere of glowing nodes and filaments. The new interface is an original WebGL version of that idea, built with three.js. No film assets are used.

- The orb rests in the centre of the main window. Tasks, missions, and activity become panels around it.
- When JARVIS wants to show something, such as a web page, statistics, the weather globe, or a camera view, the orb glides to the right side and shrinks, and the content takes the freed space. When the content is dismissed, the orb glides back to the centre. The model triggers this with a `show` tool.
- Web pages are shown in a separate locked-down view that cannot reach JARVIS's own data or tools. See Security.
- JARVIS's voice goes through an audio analyser. Loudness drives the orb's size and glow, so it swells and shrinks as it speaks.
- States have distinct motion: idle drift, listening, thinking, speaking, alert (red pulse).
- It renders on the GPU, drops to a few frames per second when the window is hidden, and has a reduced-motion setting.
- This replaces the "practical console, not a film UI" direction in `docs/PRODUCT_PLAN.md`. That plan gets updated.

**General rule: no borders, no boxes.** Nothing in the interface is outlined or put in a rectangle. This applies to both layouts below. The two layouts are a setting, switchable at any time with a hotkey. Both read the same live state, so switching loses nothing.

**Layout one: Flow.** Everything merges through gradient.

- Regions have no edges. Content emerges from a dark background and fades out at its margins through gradient masks and soft blur.
- The orb is the light source. Content near it picks up its glow, and things further away dim.
- Groups are separated by space, light, and type size, never by lines or cards.
- Lists are rows of text with breathing room. The active row brightens; the rest recede.
- When the orb docks right, content fades in from the left as one continuous surface.
- The pixel eye has no frame in this layout. Its pixels thin out and dissolve at the edges.

**Layout two: Engine.** A backend engineer's view of what JARVIS is: a set of services, queues, and events.

- Text first, monospace, dense, and driven from the keyboard. Structure comes from column alignment and whitespace, not from lines or box-drawing characters.
- A service table: the model, speech, perception, each camera, each helper agent, with state, queue depth, latency, and GPU memory.
- A live event stream with structured fields: time, source, event, confidence, and the action taken.
- Every model decision can be opened to show the exact tool call, arguments, timing, and token rate.
- A command line at the bottom with completion and history. Everything the mouse can do has a command.
- Numbers show as small inline trend lines. Animation is close to none.
- The orb shrinks to a small status mark that still pulses with speech.

The Engine layout doubles as the instrument panel for the research measurements.

**Phase 2 status (2026-11-16).** Built and checked against screenshots of the real app: the WebGL orb with a plain-glow fallback, the Flow and Engine layouts, the docking orb, live streaming of replies and tool calls, push to talk, and the pixel eye. Two things wait for later phases: the eye follows the pointer until the perception service can give it the owner's face, and the orb's `show` targets for weather, health and cameras arrive with those modules.

**The pixel eye.** When the main window is minimised or closed, JARVIS lives on as a small pixel-art box in the bottom-right corner showing a single digital eye. It is the same JARVIS in a smaller body: the orb and the eye are two renderers of one shared state.

- It is a separate frameless, transparent, always-on-top Electron window, drawn on a low-resolution canvas scaled up with hard pixels.
- The eye is alive. It blinks, its pupil follows where the owner's face is, it narrows while thinking, darts while reading or searching, widens on surprise, and droops when the owner has been away. It shows short pixel icons for what it is doing, such as a helper agent running or music changing.
- When nothing needs attention it fades to nearly transparent and lets clicks pass through to whatever is underneath. It becomes solid when JARVIS speaks, an alert fires, a task needs review, or the pointer rests on it.
- A click opens the main window. A right-click gives pause observation, mute, and quit.
- It redraws only when its state changes or on a slow idle tick, so its cost is near zero.

### 4. Perception service

One Python process owns every camera. It runs on Python 3.12 because MediaPipe has no 3.14 wheels. The whole worker moves to 3.12. *(My call.)* The existing one-shot camera button asks this service for a frame, so two parts of the app never fight over the webcam.

| Detector | Method | Used for |
|---|---|---|
| Face and blendshapes | MediaPipe Face Landmarker | eyes closed, head pose, mood input |
| Emotion | HSEmotion on ONNX Runtime | mood music |
| Body pose | MediaPipe Pose | falls, posture |
| Identity | Face embedding (OpenCV SFace, Apache licence) | "this is the owner" for greetings |
| Motion | Frame differencing | wake the other detectors only when something moves |

Models run through ONNX Runtime on the GPU where a GPU build exists, at 5 to 8 frames per second. **CPU target: under 5% average.** A governor watches GPU load and foreground fullscreen apps, and lowers the frame rate or pauses non-safety detectors while the owner is gaming.

**Many cameras, one focus.** JARVIS has access to every camera: the webcam, the Tapo, and any added later. Running every detector on every camera would waste the machine, so attention works the way eyes do:

- Every camera gets a cheap peripheral watch: motion and "is a person here", a few times per second.
- One camera at a time is the focus and gets the full detector stack.
- Focus follows the owner by default. It moves to the camera that sees them best.
- The model can switch focus itself with a `focus_camera` tool, for example to look at a noise in the other room or to check the window view.
- Safety checks always run on whichever camera currently sees the owner.

Frames stay in memory. Only events and numbers are stored. A visible indicator shows when cameras are live, and one hotkey pauses all observation. This replaces the product plan's "no continuous observation by default" rule, at the owner's request.

### 5. Health module

Health is its own module with its own page, its own tables, and its own section in the daily briefing. Everything about the owner's body and wellbeing lives here, including the sleep alarm and fall alert below.

It is built to be added to. Each health check is one small class with the same shape: it subscribes to perception events, keeps its own numbers, and may emit an observation, a gentle nudge, or an alert. Adding a check means adding one file and one settings entry. The module and the orchestrator do not change.

| Check | Signal (already produced by perception or moodmusic) | Response |
|---|---|---|
| Fall | body pose | three-stage alert, below |
| Asleep at desk | eyes closed, head drop | retro synth alarm, below |
| Drowsy or tired | blink length, eyelid droop, yawns | nudge to rest, feeds mood music |
| Posture | shoulder and head position against a calibrated baseline | nudge after sustained slouch |
| Sitting time | continuous presence at desk | stand-up nudge |
| Eye strain | blink rate, unbroken screen gaze | 20-20-20 nudge |
| Stress | brow and jaw tension over time | nudge, trend on the health page |
| Daily rhythm | first and last time seen each day | trend only |
| Air quality | outdoor AQI from the weather module | nudge to close windows or skip outdoor exercise |
| Vitals (experimental) | pulse from face video, see below | trend only, never an alarm |

**Vitals from the camera (rPPG).** Reading pulse from tiny colour changes in facial skin is possible on this hardware, with real limits.

- **What works:** the open-source `open-rppg` toolbox runs in real time and ships a general-purpose model, FacePhys. Heart rate is usually reasonable when the owner is still, facing the camera, and well lit.
- **What is weak:** heart-rate variability and breathing rate are rough estimates. Accuracy drops with movement, dim or flickering light, webcam compression, and darker skin tones. I found no independent benchmark of these models on ordinary webcams.
- **Fit with the pipeline:** it needs about 30 frames per second of the face, against 5 to 8 for everything else. So it runs as short measurements of about 30 seconds, a few times per hour, only when the face is still and well lit. It does not run continuously.
- **Known technical risk:** the toolbox runs on JAX, which has no official GPU support on Windows. The spike decides between running it on CPU in bursts, converting the model to ONNX, or falling back to the classical POS method.
- **Trust:** the first step is a spike that compares readings against a fingertip oximeter or a smartwatch over a few days. If it is not within a few beats per minute at rest, the check stays off. Each reading carries a quality score, and poor readings are discarded. Model weight licences are checked before use.

Nudges are spoken softly or shown on the pixel eye, are rate limited, and each has an off switch. The health page shows today and trends over weeks. Health data is numbers only, stored locally, and kept apart from other tables so it can be exported or wiped by itself. Later additions fit the same shape: hydration, wearable or phone health imports, medication reminders. Nothing here is medical advice or a medical device.

### 6. Reflexes

**Sleep alarm.** Eyes closed plus head drop for a set time (default 30 s) while in a "keep me awake" mode triggers the alarm. The alarm is synthesised live with Web Audio: detuned saw-wave arpeggio, filter sweep, rising volume. It stops when eyes open or on a hotkey. Assumption: it is armed manually or on a schedule, so it never fires when the owner goes to bed on purpose.

**Fall alert.** Three stages, to keep false alarms rare:

1. Pose detector sees a fast drop of the torso followed by a low, still body for 10 s.
2. The LLM looks at a short burst of frames and confirms or rejects.
3. JARVIS asks aloud "Are you all right?" and waits 30 s for a voice or gesture reply.

No reply raises a loud alarm. Messaging an emergency contact is a later option that needs an external channel. The desk webcam sees little of the room, so this feature becomes much more useful once the Tapo camera is connected.

**Arrival greeting.** A presence state machine tracks "home" and "away". Away for more than 30 minutes followed by the owner's recognised face triggers a spoken greeting and a short briefing: time away, due tasks, anything that ran. Enrollment stores face embeddings only, never photos.

**Mood music.** The moodmusic app is reused, not rebuilt. JARVIS installs the `moodmusic` package from the `feature/mood-music` branch at a pinned commit and imports its logic layers: vision signals, face states, baselines, rules, tracker, song library, selector, Spotify client, and the engine.

- One small change is needed in the moodmusic repo first: move PySide6 into an optional `ui` extra, so JARVIS does not install Qt. The standalone app keeps working with the extra.
- `app/worker.py` is the only logic file tied to Qt. JARVIS replaces it with a plain thread inside the perception service that feeds the same engine.
- The Qt widget, dashboard, wizard, and review screens are not used. Their jobs move to React panels in JARVIS, and the pixel eye shows the current state.
- moodmusic's per-frame signals and nine states become the shared source for the health checks too. Its Sleepy, Tired, and Stressed states already exist and are already tuned to the owner's face.
- The existing calibration baselines, corrections, and sorted song library carry over from the standalone app's data folder.

### 7. The Tapo camera as a roaming eye

The camera is a Tapo C200, hardware version 3.0. There is no ready-made replacement firmware for it. The realistic path has three rungs:

1. **Stock firmware, local only (recommended).** Create a Camera Account once in the Tapo app. The camera then serves RTSP video on port 554 and ONVIF pan and tilt control on port 2020, both on the local network. Owners of version 3 units report this working. One reported trap is that special characters in the Camera Account password break the login. Then block the camera's internet access at the router. The Tapo cloud is out of the loop without touching firmware.
2. **pytapo** for features ONVIF does not cover, such as presets, privacy mode, and finer motor steps. It can break after firmware updates, so updates are frozen once it works.
3. **Real firmware replacement.** The documented serial-console root method and the Realtek RTS3903 chip notes are for hardware version 1. I found nothing confirming the chip or a root method for version 3, and OpenIPC lists no confirmed port. It means opening the case, a 3.3 V serial adapter, a flash backup, and a real chance of bricking the camera. It stays a separate research spike and is not needed for anything below.

**Shared sight.** The Tapo is a second source in the perception service. The same detectors run on it, the `look` tool takes a camera name, and the fall check gains a view of the whole room. Frames stay in memory, as with the webcam.

**Body language.** The camera is JARVIS's head. A fixed gesture library maps feelings to motor moves:

| Feeling | Move |
|---|---|
| No, disagree | shake left and right |
| Yes, agree | nod up and down |
| Excited | quick small wiggle |
| Curious | turn toward motion, slight tilt |
| Thinking | slow drift upward and back |
| Sad or sleepy | droop downward |
| Greeting | turn to the owner, small nod |

The model never sends raw motor commands. It tags a reply with a feeling, and one `express` tool plays the matching gesture on every body at once: the Tapo moves, the orb changes motion, and the pixel eye changes expression. The gesture set is small and fixed so it stays readable.

**Free will.** When nothing is asked of it, a small behaviour engine decides what the camera does. It keeps a few drives that rise and fall over time: curiosity, boredom, and attention to the owner. The strongest drive picks an idle behaviour: gaze out the window, scan the room, watch the owner, or look toward new motion. Timing is randomised so it never feels scripted. On some glances it asks the model what it sees and keeps a one-line note, such as "raining outside", which JARVIS can bring up later.

**Limits on the personality.** These keep it charming instead of annoying or unsafe:

- Safety outranks personality. While a health alert is open, or the owner is flagged drowsy or at risk, the camera stays on the owner.
- Wandering glances are short, and the webcam keeps covering the desk meanwhile.
- Moves are rate limited to protect the small motors, and the C200 moves slowly, so gestures are short and low in amplitude. Real motor speed and noise are measured in a spike before the gesture library is tuned.
- Quiet hours stop all idle movement, and one switch turns the personality off.

### 8. Learning

- Every correction is a label: "not how I feel", "wrong vibe", "false alarm", "I was not asleep". Labels adjust the owner's personal thresholds.
- The event log builds a routine model: usual desk hours, usual arrival times, usual moods by time of day.
- A nightly job, run while the GPU is idle, has the LLM condense the day's events into a short memory file the owner can read and edit. JARVIS reads that file at the start of every conversation.

### 9. Weather and air

A weather module with air quality as a first-class signal, shown the way earth.nullschool.net shows it: a globe with wind drawn as flowing particles and a colour layer underneath.

| Need | Source | Notes |
|---|---|---|
| Forecast, wind, rain, temperature | Open-Meteo forecast API | Free, no key |
| AQI, PM2.5, PM10, ozone, NO2, forecast | Open-Meteo air quality API | Free, no key, built on the Copernicus CAMS model. It is a model estimate for the area, not a sensor on the street. |
| Satellite imagery | NASA GIBS map tiles | Open, no key: true-colour Earth, aerosol and smoke layers |

**Phase 6 status (2026-11-19).** Built and tested against a simulated ONVIF camera: the local ONVIF client with a digest login, the RTSP stream source, discovery, a room perception process with presence, pose and motion, falls seen by the room camera, the gesture library with a motor budget, the free-will engine with its safety, quiet-hours and glance limits, window notes, the Room view, and the `express`, `turn_camera`, `room_notes` and room `look` tools. On the owner's network the camera was found at 192.168.1.13 by its TP-Link certificate. Its RTSP and ONVIF ports stay closed until a Camera Account exists, so the live spike (stream, motor speed and noise, whether `GetStatus` positions work) waits for that step. Network isolation is the owner's router step.

**Phase 5 status (2026-11-18).** Built and run on the real webcam: the health module with one file per check, its own tables, export and wipe, the keep me awake alarm with a live Web Audio synth and its schedule, the three-stage fall alert, reminders for sitting, eye strain, posture, tiredness, stress and air, the daily rhythm, the Health page and briefing line, and the `health_status` and `keep_me_awake` tools. MediaPipe Pose Landmarker lite runs twice a second. The camera process used about 1% of the whole CPU, and 1.9% during a pulse reading. Vitals use the classical POS method instead of `open-rppg`, because JAX has no GPU support on Windows and POS needs no model weights. The pulse reading is not yet checked against a reference device, so it stays off by default. A dim room reads as present but unreadable: eye checks and the sleep alarm need light.

**Phase 4 status (2026-11-17).** Built and run on the real webcam: the perception process using Mood Music's own face-state logic, identity with OpenCV's YuNet and SFace, home and away, the spoken greeting, mood music on Mood Music's engine with the library and Spotify login carried over, the `look`, `music_status` and `control_music` tools, the eye following the owner's face, and the Ctrl+Alt+P pause. The process used 0.4% of the whole CPU and 261 MB. Mood Music's repository gained a headless install, in its own pull request. Watching and music start off until the owner turns them on.

**Phase 3 status (2026-11-17).** Built: the consensus with every source, the regional map, alerts, the briefing line, the `get_weather` tool, and the camera wall. Findings that changed the plan: no citizen sensor from Sensor.Community or AirGradient reports within 40 km of Mulund, so without keys the only live air source is the CAMS model; and NASA's VIIRS SNPP layer came back black, so the map falls back through NOAA-20, Terra and Aqua. The whole-Earth globe is deferred: the map covers the Mumbai region.

**Air quality for Mulund, Mumbai: a consensus, not one number.** The owner does not trust government readings alone, so no single source is ever shown as the truth. Checked on 2026-11-16:

| Source | Who controls it | Status | Weakness |
|---|---|---|---|
| Mulund West station | Government (MPCB, published by CPCB) | Confirmed to exist. Reachable through the WAQI feed (free token, non-commercial terms) or OpenAQ (free key). | The source the owner distrusts. Station siting problems are documented in India, and scientists have warned that garden sites under-read. |
| Neighbouring government stations | Government | To be listed at build time | Same operator, so they are not independent of each other |
| CAMS model through Open-Meteo | European Copernicus programme | Confirmed live for Mulund, no key | Coarse grid, so it smooths out local peaks |
| Satellite aerosol readings | NASA and ESA | Open | Measures the whole air column, not street level. Blind under cloud and at night, so weak in monsoon. |
| Independent sensor networks | Private companies and citizens | Not confirmed for Mulund. A third-party Mulund West reading exists, but I could not identify its operator. | Unknown calibration |
| **The owner's own sensor** | The owner | Recommended purchase: a small laser PM2.5 sensor on the balcony or window, read over USB or local Wi-Fi | Cheap sensors over-read in humid air, so a humidity correction is applied |

How the sources are combined:

- Everything is converted to raw PM2.5 in micrograms per cubic metre before comparing. AQI scales differ between India and the US, so indices are computed only at the end, and both are shown.
- The headline value is a weighted median, not a plain average. One source reading far too low or too high cannot drag it.
- Weights are grouped by who controls the source. Several government stations count as one voice, not several.
- The spread is always shown next to the headline, with every source's own reading one tap away.
- A disagreement detector flags when one source departs from the rest: a station sitting well below the others for hours, flatlining, or going silent during peaks. Flags are logged, so there is a record over months of which source diverges and when.
- Once the owner's own sensor is running, it becomes the anchor. Each outside source is scored against it over time, and the weights follow the evidence.

A note on the manipulation concern. My searches found documented siting and coverage problems with official monitors in India, and no proof of deliberate tampering in Mumbai. The design does not need to settle that question, because it never relies on one operator and it records every divergence. The owner's own sensor is the only source that nobody else can influence, which is why it is the recommended anchor.

- **The view:** an original WebGL globe with animated wind particles over a selectable layer: PM2.5, temperature, rain, or satellite imagery. It zooms from the whole Earth to the owner's region. The orb docks right while it is open. The wind data and particle technique start from God's Eye View's MIT-licensed wind pipeline. See Reuse from God's Eye View.
- **Updates:** JARVIS speaks up when it matters. Examples are AQI crossing a threshold, a sharp change coming in the next few hours, or rain before a planned outing. The morning briefing includes weather and air.
- **Health link:** AQI feeds the health module, as listed above.
- **Privacy:** these services receive a location. JARVIS sends coordinates rounded to about 10 km, never the exact address.

### 10. Area feeds

The owner wants eyes on their neighbourhood through public live cameras. This starts simple.

**What exists, checked 2026-11-16.** I found no public live camera covering Mulund, Thane, or the Eastern Express Highway. Mumbai's traffic cameras are not published. So the module is built around sources that can be added one by one:

| Source | Status | Notes |
|---|---|---|
| Windy Webcams | Needs a free key. Coverage near Mulund is unknown until the key is in hand. | Free tier gives low-resolution stills, links that expire after 10 minutes, and terms that restrict republishing images |
| Public video streams the owner adds by link | Works for any public stream, including live city streams on video sites | The owner curates the list |
| The owner's own Tapo, window view | Certain to work | The one guaranteed view of the area. It ties in with the camera's window-gazing habit. |

- **First version:** a wall of still images that refresh every minute or so. Selecting one plays it live. The orb docks right while the wall is open.
- **What JARVIS does with them:** scene-level reading only, such as rain, traffic density, and haze. A haze estimate from the window view becomes one more cross-check for the air quality consensus. No face or person analysis runs on public feeds.
- **Hard rule:** only cameras that are published for public viewing, or that the owner owns. Directories of unsecured private cameras are never used.
- **Security:** each feed is untrusted content. It loads through the outbound gateway, its host is added to the allowlist when the owner adds the feed, and it renders in the sandboxed view.

### 11. Reuse from God's Eye View

God's Eye View (`bilawalsidhu/gods-eye-view`) is a live open-data globe. Checked on 2026-11-16: its code is MIT licensed, it is very actively maintained, and it is written in JavaScript and Vue on a 3D globe engine. The MIT licence covers code only. Each data feed keeps its own terms.

**What it does not have for this project.** Its camera catalogue has no cameras in India. Its air quality layer covers Canada only. Its voice and chat features call paid cloud models, which conflicts with the local-only rule.

**What is worth taking:**

| Piece | Use in JARVIS | How |
|---|---|---|
| Wind pipeline | The wind globe. It reads NOAA GFS and ECMWF wind forecasts directly, with no key, by fetching only the needed bytes of each forecast file. | Borrow the code with its copyright notice. This replaces the earth.nullschool reference as the starting point. |
| Camera provider packs | The area feeds module. Each camera source is a small pack with its licence, credit, refresh rate, and allowed media hosts, served through a local proxy. | Copy the pattern and its checklist for vetting a source's terms before use |
| Air quality reading shape | The consensus. Each reading carries provider, scale, value, and band, because indices are not interchangeable. | Copy the idea |
| Fire detections from NASA FIRMS | An air quality input. Fires upwind explain and predict smoke. | Add as a layer on the wind globe |
| Flights, ships, satellites overhead | Awareness around Mumbai. Flights are keyless. Ships need a free key. | Later, as extra globe layers |
| News events layer | Local awareness and briefings | Later |
| Its MCP server | Lets an agent drive the full globe with tools | Only with the optional World tab below |

**Two ways to use it, and the choice made here.**

1. **Borrow pieces (chosen for the core).** JARVIS keeps its own light globe, its own borderless look, and its outbound allowlist stays short.
2. **Run the whole app beside JARVIS (optional, later).** A "World" tab shows the full God's Eye View in the docked content area, and JARVIS drives it through its MCP server. It is off by default because it is large, runs its own local server, talks to dozens of outside hosts, and has its own boxed interface. When switched on, its hosts are added to the allowlist as a named group, and its cloud voice features stay disabled.

### 12. Security

The aim is that no data leaves the machine unasked and no door is left open. No one can honestly promise zero vulnerabilities in any software. What this design can do is keep the attack surface very small, deny by default, and test those claims every phase.

**What the app already does well:** the worker listens on 127.0.0.1 only, the desktop shell generates a random auth token per launch, the window runs sandboxed with context isolation, new windows are denied, and navigation is restricted.

**Weaknesses found in the current code, fixed in phase 0:**

- The worker skips authentication entirely when its token variable is unset. It must refuse to start without one.
- The token is compared with a plain comparison. It moves to a constant-time comparison.
- The page's content policy allows `unsafe-eval`. The production build removes it.
- The worker port is fixed. It becomes random per launch.

**Controls by threat:**

| Threat | Control |
|---|---|
| Someone on the network reaches JARVIS | Nothing listens beyond 127.0.0.1. Ollama is checked to be bound to localhost too. No remote access feature exists. A test scans for open ports on every build. |
| Data leaks out through a service | One outbound gateway with an allowlist: Spotify, Last.fm, Open-Meteo, NASA GIBS, the station feed, and pinned model downloads. Everything else is blocked and logged. No telemetry. The UI shows when anything leaves. |
| A web page, image, or file tricks the model | Everything JARVIS reads is treated as data, never as instructions. A helper that reads the web has no access to memory, health data, files, or cameras. Content from outside can never trigger a reviewed action without the owner's approval. Because outbound traffic is allowlisted, an injected instruction has nowhere to send data. |
| A web page shown in the app attacks the app | Pages load in a separate sandboxed view with its own session, no access to JARVIS's bridge, and all permissions denied. |
| The PC is stolen or another program reads the files | Health data, face embeddings, and memory are encrypted at rest with a key held by Windows credential storage. Spotify and camera credentials live there too. Turning on BitLocker is recommended. No camera frames are ever written to disk. |
| The camera is the way in | The Tapo goes on an isolated network segment or behind router rules: no internet, and only this PC may talk to it. It gets a strong unique Camera Account password. Its local video stream is unencrypted, which is why isolation matters. Freezing its firmware means no security patches, and isolation is what makes that acceptable. |
| A poisoned dependency or model file | Dependencies are pinned with hashes. Audits run in the checks. Model files are verified against known checksums. moodmusic is pinned to a commit. |
| The agent itself does damage | Allowlisted typed tools, the review gate for destructive or outward actions, Codex read-only by default, and an append-only activity log. Motor and alarm tools are rate limited. |
| Secrets end up on GitHub | The repo is private, data folders are ignored, and a secret scan runs before every commit. |

**Verification.** Each phase ends with a security review of its changes, plus automated tests for: auth required on every endpoint, nothing listening off loopback, and outbound requests to unlisted hosts failing.

## Research angles

The central thesis is in Core principle above. The angles below are the separate experiments that support it. Each one comes with a baseline and a measurement, so the result is publishable or honestly negative.

1. **Surprise-gated wake.** The LLM sleeps until the cheap layer sees something the routine model did not predict. Baseline: a vision model polled on a fixed timer. Measure GPU-seconds per day, time to detect, and missed events.
2. **Three-stage alert verification.** Cheap detector, then model check, then human check-in. Measure false alarms per week at each stage against staged test falls and naps.
3. **Single-GPU agent scheduling.** One loaded model, a shared cached prompt prefix across the orchestrator and helpers, and a priority queue with safety preemption. Measure wake latency and helper throughput against loading a model per agent.
4. **Foreground-aware governor.** Perception quality traded against the owner's other work. Measure frame-time impact in games with JARVIS on and off.
5. **Idle-time consolidation.** Does the nightly memory digest improve answers about the owner's habits, compared with raw log retrieval?
7. **Compiling reasoning downward.** How much of the model's workload moves into skills and reflexes over months, and does accuracy hold? Measure the share of events handled without waking the model, and the error rate of compiled skills against the model's own answers.
8. **Overnight effort.** Do answers improve when the day's hard questions are retried at night with many drafts and verification? Measure accuracy on the private benchmark with and without the night shift, per unit of GPU time.
9. **Small models with search against one large pass.** On the owner's tasks, compare the main model with drafting and checking against a single pass, and against approved cloud baselines.
6. **Embodied expression on a commodity camera.** Does a drive-based idle engine plus a small gesture set on a cheap pan-tilt camera make an assistant feel more alive and easier to read? Baseline: the same assistant with a static camera. Measure gesture recognition accuracy by people who were not told the mapping, and the owner's own ratings over weeks.

The app logs these metrics locally from the first phase, so the data exists if a paper is written.

## Build order

| Phase | Delivers | Why here |
|---|---|---|
| 0. Groundwork | Python 3.12 worker, security fixes and tests, outbound gateway, encrypted storage, model bake-off, metrics log, hardware ledger, first private benchmark tasks | Everything depends on it, and the thesis needs measurements from day one |
| 1. Brain and voice | Tool-calling loop with drafting and checking, model router, helper agents, skill store, GPU speech-to-text, Kokoro voice, speaker choice | Makes JARVIS an agent |
| 2. Orb and pixel eye | New UI in both layouts, voice-reactive orb that docks right for content, corner eye, shared expression state | Needs the voice stream from phase 1 |
| 3. Weather, air, and area feeds | Data sources, wind globe, air quality consensus and alerts, feed wall, briefing section | Independent of the owner's cameras, and the first real content for the docking orb |
| 4. Eyes and mood music | Perception service built on moodmusic's vision layers, mood panels, greeting | moodmusic already works, so it is the fastest way to a live camera pipeline |
| 5. Health module | Module shell, health page, sleep alarm, fall alert, posture, sitting, eye strain, air quality nudges, rPPG spike | Reuses phase 4 signals |
| 6. Tapo head | Isolated network setup, RTSP and ONVIF source, camera focus switching, gestures, free-will engine | Extends sight to the room and gives JARVIS a body |
| 7. Learning and evaluation | Corrections, routine model, night shift, compiling skills into reflexes, personal adapter experiment, cloud comparison on approved tasks | Needs weeks of event data |
| Later | Firmware spike, wake word, emergency contact, arm | |

Each phase gets its own implementation plan and ends in something usable.

## Assumptions to confirm

These change what gets built. Each has the default the plan will use if nothing is said.

Settled by the owner: the camera is a Tapo C200 version 3.0, Spotify Premium is available, and the project lives in a private GitHub repo.

1. **When the sleep alarm is armed.** Default: manual "keep me awake" toggle plus an optional schedule.
2. **Fall alert escalation.** Default: local loud alarm only, no outside message.
3. **Model.** Settled by the bake-off: Gemma 4 12B, with Qwen3.5 9B as the fallback.
4. **Changing the moodmusic repo.** Default: make PySide6 an optional extra there, on its feature branch.
5. **Where the window is.** The "gaze out the window" behaviour needs the owner to save that camera position once.
6. **Quiet hours for camera movement.** Default: 23:00 to 08:00.
7. **Home location for weather.** Mulund, Mumbai. Stored locally, sent out only in rounded form.
10. **Own air sensor.** Default: build the consensus from outside sources first, and add the owner's sensor as the anchor when one is bought.
12. **Windy Webcams key.** A free sign-up by the owner. Default: start with the Tapo window view and any stream links the owner supplies.
13. **Default layout.** Default: Flow on launch, Engine on a hotkey.
11. **WAQI and OpenAQ accounts.** Both need a free sign-up by the owner. WAQI's terms are non-commercial.
8. **Router access.** Isolating the Tapo needs a router that supports a guest network or device rules. Default: assume it does.
9. **A reference device for vitals.** The rPPG spike needs a fingertip oximeter or smartwatch to compare against. Default: skip the vitals check if none is available.

## Left to the builder

Exact thresholds and timings, the orb's shader and particle design, the tool schema details, the storage format for events and memory, the alarm's exact synth patch, and the test strategy. The reliability bar from the moodmusic design applies: a camera, model, or network failure shows a clear status and never crashes the app.

## Sources

- https://atomic.chat/blog/guides/best-local-llm-12gb
- https://www.betterclaw.io/blog/gemma-4-12b-vs-qwen-3-5-9b
- https://gemma4all.com/blog/gemma-4-vs-qwen-3-5-benchmarks
- https://www.promptquorum.com/power-local-llm/local-vision-models-llava-ollama-2026
- https://runaihome.com/blog/best-local-llm-12gb-vram-2026/
- https://www.xda-developers.com/tapo-c210-camera-local-onvif-rtsp-puts-cloud-only-cameras-to-shame/
- https://www.smartrtsp.com/guides/tapo-rtsp-onvif-model-compatibility
- https://github.com/OpenIPC/wiki/blob/master/en/tp-link.md
- https://github.com/nervous-inhuman/tplink-tapo-c200-re/discussions/6
- https://github.com/anityagan9urde/moodmusic
- https://community.tp-link.com/en/smart-home/forum/topic/642062
- https://www.tp-link.com/us/support/faq/2680/
- https://leo.leung.xyz/wiki/Tapo_C200
- https://github.com/KegangWangCCNU/open-rppg
- https://github.com/JoshPola96/rppg-monitor
- https://open-meteo.com/en/docs/air-quality-api
- https://earth.nullschool.net
- https://github.com/bilawalsidhu/gods-eye-view
- https://api.windy.com/webcams/docs
- https://account.windy.com/agreements/windy-api-webcams-terms-of-use
- https://aqicn.org/city/india/mumbai/mulund-west/
- https://aqicn.org/data-platform/token/
- https://data.opencity.in/dataset/mumbai-hourly-air-quality-reports/resource/c497090e-02c3-40a8-88ba-7af93a429908
- https://www.newslaundry.com/2024/12/31/exclusive-delhi-aqi-data-is-unreliable-air-monitors-flout-norms-blocked-by-trees
- https://theprint.in/india/bmc-to-install-five-more-air-quality-monitoring-stations-in-mumbais-gardens/3097818/
