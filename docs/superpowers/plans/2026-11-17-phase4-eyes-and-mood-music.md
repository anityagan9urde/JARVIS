# Phase 4 Eyes and Mood Music Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** JARVIS watches through the webcam: it reads the owner's face states with Mood Music's tuned logic, plays music for them on Spotify, recognises the owner, greets them when they come home, and lets the pixel eye follow their face.

**Architecture:** A perception child process owns the camera and runs the vision pipeline, so a native crash in MediaPipe or ONNX cannot take the worker down; the worker restarts it. The child sends small events (presence, face position, mood, quality, identity) over a queue; frames never leave it except a single JPEG when the owner asks for one. The worker hosts Mood Music's `Engine` in its own thread, feeds it the moods, and serves the interface. Moodmusic is installed headless from a pinned commit.

**Spec:** `docs/superpowers/specs/2026-11-16-jarvis-living-agent-design.md`, sections 4 (perception), 6 (arrival greeting, mood music) and 3 (pixel eye).

## Decisions

- **Off until the owner turns it on.** Watching and music each start off and are switched on in the interface; the choice is remembered. The camera light is the owner's to turn on.
- **Data carries over.** On first use, the standalone app's baselines, corrections, settings and sorted library are copied into JARVIS's data folder. The Spotify login is shared through the same keyring entry.
- **The standalone app must not run at the same time**, or the two fight over the camera. JARVIS reports a busy camera plainly.
- **Identity** uses OpenCV's YuNet detector and SFace recogniser, both Apache-2.0, run only when a face appears and then every 20 seconds. Embeddings are sealed in the vault, never photos.
- **Spotify and Last.fm go through a guard on the `requests` library** that applies the same allowlist as `app.egress`. Their hosts are allowed only while music is on.
- **`opencv-python` is left out of the lock** because it clashes with `opencv-contrib-python`; the lock is installed with `--no-deps`.

## Global Constraints

- Frames stay in memory in the child process. Only events and numbers cross to the worker.
- Model files come from `backend/model_manifest.json` with pinned checksums.
- CPU target for perception: under 5% of the whole machine on average at 8 frames per second.
- One global hotkey, Ctrl+Alt+P, pauses and resumes watching.
- Tests never open a camera, never call Spotify, never load a real model.

## Review Focus

1. **The camera is busy or missing.** Perception reports it and retries; the worker keeps running. Test in Task 3.
2. **The child process crashes.** The worker restarts it with backoff and reports the crash. Test in Task 3.
3. **A stranger walks past.** No greeting. Test in Task 2.
4. **The owner steps away briefly.** No greeting for absences under 30 minutes. Test in Task 2.
5. **Spotify login has expired, or no device is open.** The music view says what to do. Test in Task 4.

---

### Task 1: Guards and models (done)
`app/egress.py` `guard_requests()`; four vision models pinned in the manifest. Tests: requests to an unlisted host raise before connecting; loopback allowed; manifest entries complete.

### Task 2: Identity, presence, greeting (pure) (done)
`perception/identity.py` (cosine match against enrolled embeddings, threshold 0.363), `perception/presence.py` (home and away from sightings), `perception/greeting.py` (the words). Tests for each, including a stranger, a short absence, a long absence, and greetings at different times of day.

### Task 3: The perception process (done)
`perception/child.py` runs the loop with injectable camera, tracker, emotion model and identity; `perception/manager.py` starts, restarts, pauses and talks to it. Tests use fakes in a thread runner: events flow, commands work, a crash restarts, a frame can be requested, enrolment collects embeddings.

### Task 4: Mood music (done)
`music/host.py` builds Mood Music's engine on JARVIS paths, migrates the old data, ticks it, and exposes status and controls; endpoints under `/music`; agent tools `music_status` and `control_music`; agent tool `look` describes the current webcam frame with the local model. Tests with a fake Spotify service.

### Task 5: Interface (done)
Watching view (status, start and pause, teach my face, calibrate, current state and reason), Music view, a watching indicator in both layouts, greeting spoken, the eye following the owner's face, the Observe camera frame taken from perception when it is running, the hotkey.

### Task 6: Live (done)
Run the real webcam pipeline for two minutes and record CPU and memory. Check the Spotify connection read-only. Screenshots. Every check. Pull request.

## Out of scope

- Falls, sleep and posture. They are the health module in phase 5 and will read this pipeline's signals.
- The Tapo camera. Phase 6.
- Rescanning the playlist with Last.fm. The copied library is used as it is; rescans can come later.
