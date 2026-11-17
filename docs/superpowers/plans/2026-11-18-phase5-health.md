# Phase 5: Health Module Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task.

**Goal:** A health module with its own page, tables and briefing line. It holds the sleep alarm, the fall alert, nudges for posture, sitting, eye strain, tiredness, stress and air, the daily rhythm, and an experimental pulse reading.

**Architecture:** The perception process adds two small event kinds: `body` once a second (from Mood Music's rolling face features plus an eyes-closed timer) and `pose` twice a second (MediaPipe Pose Landmarker lite, optional). It also runs short pulse bursts on command. The worker's `HealthModule` listens to perception events like mood music does. Each check is one file with one class. The module applies on/off settings, cooldowns and a global nudge limit, stores numbers in its own tables, and runs the alarm and fall stages. The interface polls `/health`, speaks nudges softly, plays the alarm with a live Web Audio synth, and shows the Health view.

**Spec:** `docs/superpowers/specs/2026-11-16-jarvis-living-agent-design.md`, sections 4, 5 and 6.

## Global constraints

- Health data is numbers only, in `health_readings` and `health_events`, apart from other tables, exportable and wipeable by itself.
- Every nudge has an off switch, a cooldown, and a global limit of one nudge per 5 minutes. No nudges while nobody is at the desk or while the alarm sounds.
- The sleep alarm fires only when armed: the "keep me awake" switch or its schedule.
- Fall escalation is a local alarm only. No outside message.
- Vitals are experimental, off by default, trend only, never an alarm. Poor-quality readings are discarded.
- A camera, model or network failure shows a clear status and never crashes the app. The pose model failing only disables posture and falls.
- Nothing here is medical advice or a medical device. The page says so.

## Decisions (my calls, from "left to the builder")

| Check | Fires when | Cooldown |
|---|---|---|
| Asleep at desk | armed, eyes closed 30 s and still 15 s; clears after eyes open 2 s | alarm |
| Fall | torso centre drops 0.25 of the frame within 1.5 s, then stays low and still 10 s | alarm after stages |
| Drowsy | PERCLOS 15%+, 2+ yawns in 4 min, 2+ long closures, or tired/sleepy mood, for 3 min | 30 min |
| Posture | neck ratio under 85% of the learned upright value, or shoulder tilt over 8°, for 2 min | 15 min |
| Sitting | at the desk 50 min, gaps under 3 min don't count as breaks | 25 min |
| Eye strain | gaze on screen 20 min without a 20 s look away | 20 min |
| Stress | stressed mood or high brow and jaw tension for 10 min | 90 min |
| Air | AQI 150+ while at the desk | once a day |
| Rhythm | first and last time seen each day | trend only |
| Vitals | POS method on forehead and cheeks, 30 s bursts every 20 min when still | trend only |

- The fall's stage 2 asks the local model about 3 frames. If the model is unavailable, the stage counts as "not ruled out".
- Stage 3 speaks "Are you all right?" and waits 30 s. An answer is the I'm all right button, a typed or spoken "okay", "fine", "yes" or "all right", or the owner's face back at the desk.
- Ctrl+Alt+S stops the alarm from anywhere.
- Vitals use the classical POS method in NumPy, not `open-rppg`: JAX has no GPU support on Windows, and POS needs no model weights or licence check.

## Review focus

1. A face lost with the head down on the desk must keep the asleep timer running, not reset it.
2. Looking down at a phone must not sound the alarm: closure requires stillness.
3. Watching paused or off clears every presence-based timer and never raises an alarm.
4. A nudge never repeats inside its cooldown, even across a worker restart of the camera process.
5. A wipe removes every health row and leaves other tables untouched.

### Task 1: Health checks and module (pure) (done)
Files: `backend/app/health/{__init__,base,module,store,rppg}.py`, `backend/app/health/checks/*.py`, `tests/test_health_checks.py`, `tests/test_health_module.py`, `tests/test_rppg.py`.

### Task 2: Perception: body, pose and pulse (done)
Files: `backend/app/perception/child.py`, `backend/app/perception/manager.py`, `backend/model_manifest.json` (`pose-landmarker`, sha256 `59929e1d…574a`, 5,777,746 bytes), `tests/test_perception_process.py`, `tests/test_models.py`.

### Task 3: Worker wiring, tools and fall stages (done)
Files: `backend/app/main.py`, `backend/app/agent/builtin.py`, `tests/test_health_api.py`, `tests/test_agent_builtin.py`.

### Task 4: Interface (done)
Files: `src/views/Health.tsx`, `src/alarm.ts`, `src/useJarvis.ts`, `src/api.ts`, `src/types.ts`, `src/views/index.tsx`, `src/views/Tasks.tsx` (briefing line), `desktop/main.cjs` (Ctrl+Alt+S), `tests/alarm.test.mjs`.

### Task 5: Live checks and docs (done)
Real webcam run of the body, pose and pulse events. Screenshots. README, spec status.
