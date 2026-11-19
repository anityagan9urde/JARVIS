# Phase 6: The Tapo Head Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task.

**Goal:** The Tapo C200 becomes JARVIS's second eye and its head. Local video and pan and tilt, no Tapo cloud. Room detectors feed the fall alert. A small fixed gesture set, an `express` tool, and a free-will engine with hard limits.

**Architecture:** A minimal ONVIF client (WS-UsernameToken digest over httpx, LAN addresses only) drives pan and tilt. The RTSP substream feeds a second perception process with a "room" profile: face presence, pose and motion, no mood model. A `RoomService` in the worker owns settings, presets, gestures and the will engine, and forwards room events to the health module.

**Spec:** `docs/superpowers/specs/2026-11-16-jarvis-living-agent-design.md`, sections 4 and 7.

## Found on the owner's network (2026-11-19)

- The camera is at 192.168.1.13. Its TLS certificate is `CN=TPRI-DEVICE` (TP-Link), with ports 443 and 8800 open.
- RTSP 554 and ONVIF 2020 are closed, and WS-Discovery gets no answer, because no Camera Account exists yet. Live checks wait for it.

## Global constraints

- The camera host must be a private address. Anything else is refused.
- Credentials are sealed in the vault and never logged. RTSP URLs are redacted in logs and errors.
- Moves are rate limited: at least 3 s between gestures and at most 12 moves a minute. Each move stops by itself after its duration.
- Safety outranks personality. While an alarm, a fall question or a drowsy flag is open, the will engine holds the desk view.
- Quiet hours default to 23:00 to 08:00. One switch turns the personality off. Idle glances are short.
- Frames stay in memory. Window notes are one line of text.

## Decisions (my calls)

- **Presets are positions read with `GetStatus`.** Going to one is a `RelativeMove` by the difference, falling back to ONVIF `GotoPreset` when status is not supported. The spike decides which one the C200 honours.
- **Gestures are timed `ContinuousMove` steps at low speed, each followed by `Stop`.**
- **The room process runs at 4 fps on stream 2 (640x360).**
- **`express` plays a gesture on the camera and returns a client action that sets the orb and eye mood.**

### Task 1: Connection: settings, discovery, ONVIF client, RTSP source (done)
### Task 2: Room perception and the fall check on the room view (done)
### Task 3: Gestures and the express, turn_camera and look tools (done)
### Task 4: Free will engine and window notes (done)
### Task 5: Room view in the interface (done)
### Task 6: Live spike once the Camera Account exists (waiting for the owner)
