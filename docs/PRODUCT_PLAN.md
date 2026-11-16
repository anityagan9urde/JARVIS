# JARVIS — product and build plan

Status: first local development milestone implemented. Goals, tasks, scheduled briefings/task reviews, SQLite history, Electron shell, and optional Ollama text chat are in place. The built Electron window and authenticated renderer-to-worker bridge have been verified locally. Voice, vision, Codex handoff, and external connectors remain planned.

## Purpose

JARVIS is a personal command center for daily goals, scheduled work, and supervised computer tasks. It should make the next useful action obvious, carry out approved routines, and show what happened. Text is always available. Voice, screen, and camera are explicit inputs.

## Daily experience

- Today: current focus, three priorities, calendar blocks, due items, and a short morning briefing.
- Command: type or speak a request; show the interpreted intent and proposed actions before execution.
- Missions: reusable multistep processes with triggers, prerequisites, progress, pause/cancel, and run history.
- Schedule: calendar, reminders, recurring routines, and missed-run recovery after boot.
- Observe: capture a selected window, screen region, or camera frame on request; explain what was seen.
- Activity: chronological record of model suggestions, tool calls, approvals, results, and errors.
- Settings: model choice, resource use, integrations, retention, device permissions, and startup behavior.

Example path: "Tomorrow at 9, review my coding backlog, run tests, and prepare the top issue for Codex." JARVIS creates a scheduled mission. At runtime it gathers the backlog, runs bounded tests, prepares a brief, and invokes Codex only when its account and permissions allow it.

## Visual direction

A practical operations console, inspired by terminal and tactical interfaces without copying a film UI.

Palette: graphite #101719, panel #172321, text #E4EEE8, status green #55D6A5, attention amber #F2B766, failure coral #E57777. Green represents active systems and completed steps; it is not used for every heading. IBM Plex Sans for normal reading, JetBrains Mono for timestamps, commands, and status. Text is left aligned.

One signature element: a narrow live command strip at the top showing current focus, the next scheduled run, mic/camera/screen status, and model state. The main area uses a readable Today timeline and mission queue. Dense telemetry expands only when requested. Optional subtle Matrix-inspired motion may appear during launch or idle; reduced-motion mode removes it.

    +--------------------------------------------------------------+
    | JARVIS  Focus: ship release brief   Next: 09:00   Model: idle |
    +----------------+---------------------------+-----------------+
    | Today          | Current mission           | Command         |
    | priorities     | steps / evidence / status | type or speak   |
    | calendar       |                           |                 |
    +----------------+---------------------------+-----------------+
    | Activity timeline: what ran, what changed, what needs review  |
    +--------------------------------------------------------------+

## Technical shape

- Desktop shell: Electron with React, Vite, and TypeScript. It provides a tray icon, global hotkey, notifications, screen source selection, and camera/microphone access.
- Local worker: Python FastAPI process for goal/task APIs, scheduler, model orchestration, speech, and bounded tool execution. Electron starts and monitors it.
- Storage: SQLite in the user's app-data directory. Structured tables for goals, projects, tasks, routines, mission definitions, runs, events, approvals, and user-editable memory. Migrations and export/backup from the start.
- Model: Ollama with Qwen3.5 9B as the initial text and vision candidate for the 4070 Super 12 GB. Benchmark latency and GPU fit on the actual PC; allow model switching. Keep the server available but unload an idle model from VRAM.
- Speech: text first, then push-to-talk transcription with faster-whisper. Evaluate a local TTS voice such as Kokoro. Wake word is optional after the first usable version.
- Sensing: selected screen/window capture and one-shot camera frames first. Continuous observation is a later opt-in feature with exclusions and retention controls.
- Actions: typed, allowlisted tools for app launch, approved scripts, files, calendar, reminders, and Codex. Each mission has a step list, timeout, cancellation, output, and retry policy. The model proposes tool arguments; the executor validates and runs them.
- Online adapters: separate connectors for calendar, messaging, web research, and Codex. Store credentials in the OS credential store. Show when a request leaves the machine.
- Full-shutdown boot: motherboard RTC alarm or another hardware wake method is separate from JARVIS. Once Windows starts, JARVIS resumes due missions. No local program runs while the PC is fully off.

## Permission rules

Read-only reasoning and drafting can run unattended. Launching approved local routines can run unattended when enabled per routine. File deletion, software installation, external messages, purchases, and publication require a review step. Screen, camera, and microphone have visible active indicators and user-controlled capture scopes. Save only the evidence needed for a task; no default continuous recording.

## Research and reuse

- God's Eye View: use its globe/HUD as visual inspiration and perhaps add a separate World tab later. It is a live public-data globe, not a goals engine. Its source is MIT; bundled/live data have separate terms. Its voice features use an online key. Test its MCP integration before connecting it.
- Gods Eye gateway: reference its channel/gateway architecture only if remote messaging becomes a priority.
- AI Personal Assistant: useful daily task, journal, and briefing flows. Its Supabase dependency does not suit the local core.
- jarvis-local and Peeky: useful examples of explicit camera/screen controls and Windows voice/vision behavior.
- screenpipe: optional integration for searchable desktop history. It is source-available with its own license and is too invasive for the default experience.

## Build sequence and acceptance

1. Foundation: separate Electron/React desktop app, SQLite, tray, startup, error log, and a usable Today screen. Create, edit, complete, and reschedule goals/tasks without a model.
2. Local assistant: Ollama connection, streaming command input, structured intent, task and mission creation, and reviewable action proposals. Test with the 4070 Super.
3. Execution: scheduler, bounded approved tools, durable run journal, cancel/retry, restart recovery, and Codex handoff. A failed step must have a concrete error and must not replay an uncertain external write.
4. Voice and vision: push-to-talk, spoken responses, selected-window/screen capture, and one-shot camera capture with visible controls.
5. Integrations: calendar and messaging chosen by the user; optional God's Eye View World tab and remote access.

First full journey: create a goal by text, split it into three tasks, schedule one routine, shut down and boot the PC, see the missed/due run recovered, review its evidence, and approve the next action. This journey should work before expanding to continuous sensing or a broad plugin system.

## Decisions to revisit

- Whether a mobile companion is needed, and whether it should only review/trigger work or also control the PC.
- Which calendar and messaging services to connect first.
- Whether desktop activity history should ever be captured continuously.
- Whether public release is planned; "JARVIS" is treated as a private working name.
