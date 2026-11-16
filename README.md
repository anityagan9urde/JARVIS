# JARVIS

A local-first Windows command center for goals, tasks, and scheduled missions. This repository is separate from createLinkedinPosts.

## What works now

- Today dashboard, goals, tasks, priorities, due dates, and completion
- Text commands: "Add task ...", "Create goal ...", "What's next"
- Scheduled one-time or daily briefings and task reviews
- Missed missions run after the local worker starts
- Local SQLite data and mission/event history
- Optional Ollama chat with qwen3.5:9b when installed

Voice, camera, screen capture, Codex handoff, online calendars, and packaging are later milestones. Their status is shown honestly in the UI.

## Run in VS Code on Windows

Prerequisites: Node 24, Python 3.14, and npm. Open this folder in VS Code, then run:

    npm install
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
    npm run build
    npm start

For live frontend changes, run `npm run dev` instead.

The Electron window starts the local Python worker. Closing the window leaves JARVIS in the tray so scheduled missions can run. Use the tray menu to quit. Data is kept under the app's user-data directory; the worker only listens on 127.0.0.1 and the desktop process supplies a temporary auth token.

To add local model chat, install Ollama separately and run:

    ollama pull qwen3.5:9b

The task and goal commands work without Ollama.

## Checks

    npm run build
    npm run test:backend
    npm audit

The full product and build sequence are in [docs/PRODUCT_PLAN.md](docs/PRODUCT_PLAN.md).

## Current limits

This is a development build, not an installed Windows executable. The app needs an active Windows session to run. A motherboard RTC alarm or other hardware method must power on the PC after a full shutdown. Missions currently prepare local briefings and task reviews; JARVIS does not yet execute arbitrary scripts or send external messages.

