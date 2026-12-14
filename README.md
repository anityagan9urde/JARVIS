# JARVIS

A local-first Windows assistant: goals, tasks and scheduled missions, a local AI agent, voice, cameras and health checks. Everything runs on your own PC.

## What works now

- Today dashboard, goals, tasks, priorities, due dates, and completion
- Text commands: "Add task ...", "Create goal ...", "What's next"
- Scheduled one-time or daily briefings and task reviews
- Missed missions run after the local worker starts
- Local SQLite data and mission/event history
- Optional Ollama chat with gemma4:12b when installed

Voice, camera, screen capture, Codex handoff, online calendars, and packaging are later milestones. Their status is shown honestly in the UI.

## Run JARVIS on your own PC

JARVIS runs everything on your own computer: the language model, speech, voice and vision. That needs a capable NVIDIA GPU.

### What it was built on

| Part | Built and tuned on | Minimum |
|---|---|---|
| GPU | NVIDIA RTX 4070 SUPER, 12 GB video memory | NVIDIA, 8 GB video memory, with a smaller model |
| Memory | 32 GB | 16 GB |
| CPU | AMD Ryzen 7 7800X3D, 8 cores | 6 cores |
| Disk | | 25 GB free |
| System | Windows 11 | 64-bit Windows 10 22H2 or Windows 11 |
| Tools | Node 24, Python 3.12, Ollama, Git | the same |

The default model, `gemma4:12b`, takes about 9 GB of video memory, and speech and vision use most of the rest. On a card with 8 to 11 GB, use a smaller model such as `qwen3.5:9b`. With less than 8 GB, or no NVIDIA GPU, JARVIS is not expected to work. A webcam is optional; Watching and Health need one.

### One-step setup

Install [Node 24](https://nodejs.org), [Python 3.12](https://www.python.org/downloads/), [Ollama](https://ollama.com/download) and [Git](https://git-scm.com), or use winget:

    winget install OpenJS.NodeJS Python.Python.3.12 Ollama.Ollama Git.Git

Then clone the repository and run setup:

    git clone https://github.com/anityagan9urde/JARVIS.git
    cd JARVIS
    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

Setup first checks your PC against the table above. If a minimum is not met, it lists what is missing and stops before installing anything. If the PC passes, it:

1. installs the Node packages and the Python environment, every package pinned with a hash
2. pulls the language model through Ollama (about 8 GB)
3. downloads the speech, voice and vision models (about 900 MB) and checks every file against `backend/model_manifest.json`
4. builds the app

Then start JARVIS with `npm start`.

| Option | What it does |
|---|---|
| `-CheckOnly` | Only check the PC. Installs nothing. |
| `-Model qwen3.5:9b` | Use another Ollama model. It is saved as the `JARVIS_MODEL` user environment variable. |
| `-Force` | Carry on even if a minimum is not met. |

Running setup again is safe: whatever is already installed and correct is skipped. Once the packages are installed, `npm run setup` runs it too.

### Your own settings

Some features are tied to the hardware and accounts of the PC JARVIS was built on. Everything else works without them.

- **Room camera.** Built for a TP-Link Tapo C200. Other cameras that support ONVIF and RTSP may work.
- **Mood music.** Needs the separate Mood Music app and a Spotify login. Without it, the Music view stays off.
- **Air quality.** Set your own location in the Air view. The WAQI and OpenAQ keys are optional.

### Manual setup

If you prefer to run the steps yourself:

    npm install
    py -3.12 -m venv .venv312
    .\.venv312\Scripts\python.exe -m pip install --no-deps --require-hashes -r backend\requirements.txt
    git config core.hooksPath scripts/hooks
    ollama pull gemma4:12b
    .\.venv312\Scripts\python.exe scripts\fetch-models.py
    npm run build
    npm start

For live frontend changes, run `npm run dev` instead.

The Electron window starts the local Python worker. Closing the window leaves JARVIS in the tray so scheduled missions can run. Use the tray menu to quit. Data is kept under the app's user-data directory; the worker only listens on 127.0.0.1, on a port chosen at random each launch, and refuses to start without the temporary auth token the desktop process supplies.

The task and goal commands work without Ollama.

## Starting and turning off

- **Start.** Use the JARVIS shortcut in the Start menu or on the desktop. Right-click either one and choose Pin to taskbar for a taskbar icon. `node desktop/launch.cjs --install-shortcuts` recreates the shortcuts.
- **Turn off.** Use the power button at the top right, type `:off`, choose Turn off JARVIS in the tray, or run `scripts\stop-jarvis.ps1`. JARVIS stops the camera and music cleanly, hands the camera back to its automatic settings, and ends every process it started. Nothing runs until you start it again.
- **Closing the window** only hides it to the tray.

## Checks

    npm run build
    npm run check:security
    npm run test:backend
    npm run test:frontend
    npm run check:agent
    npm run e2e:voice
    npm run e2e:shots
    .\.venv312\Scripts\python.exe scripts\live-perception-check.py 1
    .\.venv312\Scripts\python.exe scripts\live-health-check.py 1
    npm run audit:backend
    npm audit

The design is in [docs/superpowers/specs/2026-11-16-jarvis-living-agent-design.md](docs/superpowers/specs/2026-11-16-jarvis-living-agent-design.md). The earlier product plan is in [docs/PRODUCT_PLAN.md](docs/PRODUCT_PLAN.md).

## The interface

JARVIS has two layouts over the same live state. Press F2 to switch.

- **Flow.** The orb rests in the centre. Today's work fades in on the left and the conversation sits on the right. When JARVIS shows you something, the orb glides to the side. Nothing is outlined or boxed.
- **Engine.** JARVIS as services, queues and events: a service table, the live stream of turns and tool calls, and a command line. Dense, monospace, keyboard driven.

The orb draws what JARVIS is doing: idle, listening, thinking, speaking or alert. It swells with the loudness of its own voice.

When the window is hidden or minimised, a small pixel eye sits in the bottom-right corner. It fades almost away when nothing needs you, turns solid when JARVIS is working or waiting for an approval, and opens the window when clicked.

| Key or command | What it does |
|---|---|
| F2, `:flow`, `:engine` | Switch layout |
| Ctrl+K | Go to the command line |
| Esc, `:hide` | Put away what is showing |
| `:show tasks` | Show a view: today, tasks, goals, missions, activity, stats, observe |
| `:mode plan` | Change how JARVIS works: ask, plan, careful |
| `:approve`, `:deny` | Answer a waiting approval |
| `:voice on` | Speak replies aloud |
| `:new` | Start a new conversation |
| Hold the microphone | Talk instead of typing |

Screenshots are in [docs/screens](docs/screens). `npm run e2e:shots` retakes them from the real app.

## Watching, mood music and greetings

The Watching view turns on the webcam. It is off until you switch it on, and Ctrl+Alt+P pauses or resumes it from anywhere.

- **What it reads.** Your face state, such as focused, deep in thought, tired or stressed, using Mood Music's own tuned rules and your carried-over baselines. It also reads where your face is, so the corner eye follows you.
- **Who it is.** Choose Learn my face once. JARVIS keeps a set of numbers from OpenCV's face recogniser, sealed on disk, never a picture. Until then, anyone at the desk counts as you.
- **Greetings.** After 30 minutes or more away, JARVIS greets you aloud with how long you were gone, your first task, and the air. It never greets someone else once it knows your face.
- **Privacy.** The camera runs in its own process at below-normal priority. Frames stay in that process's memory. A single picture leaves it only when you ask for one, and it is never written to disk.
- **Mood music.** The Music view runs your Mood Music app's engine inside JARVIS, with your sorted library and Spotify login carried over. It is off until you turn it on. Close the standalone Mood Music app first, or the two will fight over the camera.

**Hand gestures.** Off by default; turn them on in the Watching view. They work while watching is on. Hold an open palm still for a moment first (a still pinch works too, for the volume), then:

- flick left for the next song, or right for the previous one, while something is playing;
- pinch thumb and index finger and slide up or down for the volume;
- bunch your fingertips and pull back for Task View, move to choose, open your hand to pick, or drop it to cancel.

The webcam process runs the hand tracker at 20 frames a second only while a hand is up. Windows does not accept the input over windows running as administrator.

The lock file is installed with `--no-deps` because `hsemotion-onnx` asks for `opencv-python`, which clashes with the `opencv-contrib-python` build MediaPipe needs.

## Health

The Health view holds every check about your body. It needs watching to be on. Each check has its own switch, and nothing here is medical advice.

- **Keep me awake.** When it is on, or inside the daily times you set, a loud synth alarm plays if your eyes stay closed for 30 seconds. It stops when your eyes open, with the Stop button, or with Ctrl+Alt+S from anywhere.
- **Fall alert.** A fast drop of your upper body, then lying still, makes JARVIS take a second look with the local model, then ask aloud whether you are all right. Say or type "I'm okay", press the button, or come back into view. No answer in 30 seconds sounds the alarm. Nothing is sent outside the computer.
- **Reminders.** Sitting for 50 minutes, 20 minutes of screen without looking away, two minutes of slouching against your own upright posture, signs of tiredness, ten minutes of tension, and unhealthy air outside. At most one reminder every five minutes, spoken softly when the voice is on.
- **Pulse, experimental and off by default.** A 30 second reading from tiny colour changes in your face, using the POS method. It needs good light and stillness. Compare it with a fingertip oximeter or a watch before trusting it.
- **Your data.** Numbers only, kept in their own tables. Save them as a file or delete them all from the Health view.

In a dark room JARVIS can still tell you are at the desk, but it cannot read your eyes, so the eye checks and the wake-up alarm wait for better light.

## Room camera

The Room view connects the Tapo C200 as JARVIS's second eye and its head. Video and movement stay on your home network: the stream is RTSP and the head is driven over ONVIF with a digest login. The Tapo cloud is never involved.

- **Setting it up.** Make a Camera Account in the Tapo app, under the camera's Advanced Settings, using only letters and numbers. Then use Find my camera in the Room view, enter the account, and connect. The password is sealed in the vault and never shown.
- **What it sees.** A second camera process watches the room for presence, pose and motion. The fall alert covers the whole room, and `look` can use the room camera.
- **Body language.** Seven small gestures: greet, nod, shake, curious, think, excited and droop. Each one returns the head to where it started, at least three seconds apart and at most a dozen moves a minute. JARVIS uses them through the `express` tool, and the orb and the corner eye show the same feeling.
- **Personality.** When nothing is asked of it, the head glances out of the window, scans the room, or turns toward movement. Glances are short. Quiet hours, 23:00 to 08:00 by default, stop all idle movement, and one switch turns it off. A health alert always brings it back to the desk.
- **Privacy.** Block the camera's internet access at your router, or give it a guest network.

## Air, weather and area cameras

The Air view gives one honest air-quality number for home, on both the Indian and the US scale, with every source shown beside it.

- **Sources.** The Copernicus CAMS model works with no setup. Add a free [WAQI token](https://aqicn.org/data-platform/token/) for the government stations, and an [OpenAQ key](https://explore.openaq.org/) for more. Citizen sensors from Sensor.Community and AirGradient are included when any report within 15 km. On 2026-11-17 none did near Mulund.
- **Your own sensor.** An AirGradient monitor on the home network can be added by its address. It counts three times as much as any other source.
- **How the number is made.** Readings are compared as PM2.5. Sources are grouped by who runs them, so several government stations count as one voice. The headline is a weighted median, so one source far off the others cannot drag it. A source that departs from the rest, stops changing, or goes quiet while the air is bad is flagged.
- **The map.** NASA's satellite picture of the region, the CAMS air layer or NASA's aerosol layer, and the wind drawn as moving light.
- **Alerts.** JARVIS raises an alert when the air worsens to moderate or above, and when rain is likely within three hours. With voice on, it says them aloud.
- **Privacy.** Services receive coordinates rounded to about 10 km. The AirGradient map is downloaded whole and filtered here, so it receives no location. Keys are stored encrypted and never shown again.

The Cameras view is a wall of public camera pictures, refreshed once a minute. Add a camera by the link to its still picture. Links that point at this computer or the home network are refused, including through redirects.

`scripts/live-weather-check.py` runs one real refresh of every source on a throwaway database.

## The agent

The command box talks to a local agent. It runs on `gemma4:12b` through Ollama and never calls a cloud model.

- **Tools.** The agent can only use registered tools: tasks, goals, scheduled missions, long-term memory, skills, helper agents, speech, and speaker choice. Arguments are validated and repaired before a tool runs.
- **Modes.** Ask lets it act and pauses before anything risky. Plan is read-only and returns a plan. Careful pauses before every change.
- **Approval.** Deleting a task or forgetting a memory always waits for your Approve or Deny.
- **Memory.** Facts you ask it to remember are sealed on disk and offered to every new conversation.
- **Skills.** Markdown files in the `skills` folder of the data directory. Each has a `name` and `description` front matter block. The agent loads one only when it is relevant.
- **Standing instructions.** A `JARVIS.md` file in the data directory is read at the start of every turn.
- **Hooks.** A `hooks.json` file in the data directory can deny a tool or force approval for it:

      [{"tool": "delete_*", "action": "deny", "reason": "No deleting"},
       {"tool": "schedule_mission", "action": "review"}]

  If that file is invalid, every change needs approval until it is fixed.
- **Transcripts.** Every message, tool call and timing is recorded, sealed, per session.

Voice uses two local models, downloaded on first use through the outbound gateway and checked against the checksums in `backend/model_manifest.json`: Whisper small for hearing, on the GPU when its libraries load and on the CPU otherwise, and Kokoro for speaking.

## Security model

- The worker listens on 127.0.0.1 only, on a random port, and every endpoint needs the per-launch token.
- All outbound requests from the worker go through `backend/app/egress.py`, which blocks any host that is not on its allowlist. The allowlist is empty, so the worker can reach only this machine. The one exception is a model download, which allows its hosts for the length of the download and verifies every file.
- Sensitive values are sealed with AES-256-GCM by `backend/app/vault.py`. The key lives in the Windows credential store.
- A pre-commit hook refuses commits that contain something shaped like a secret.
- `GET /security` reports the current posture, including whether Ollama is bound to this machine only.

Dependencies are pinned with hashes. To change them, edit `backend/requirements.in` and run:

    .\.venv312\Scripts\python.exe -m piptools compile --generate-hashes --strip-extras backend\requirements.in -o backend\requirements.txt

`check:agent` runs real turns against the local model on a throwaway database. `e2e:voice` launches the built app muted and checks speaker listing, speech, and that the microphone and camera stay closed without a grant.

## Measuring

- `GET /ledger` shows GPU, CPU, and memory use against the budget. A sample is logged every 30 seconds.
- The private benchmark holds your own tasks in the local database: `POST /bench/tasks`, `POST /bench/run`, `GET /bench/summary`.
- `npm run bakeoff -- --models qwen3.5:9b,gemma4:12b --out docs/bakeoff/report.md` compares local models on the tool-calling cases in `backend/bakeoff_cases.json`.

## Current limits

This is a development build, not an installed Windows executable. The app needs an active Windows session to run. A motherboard RTC alarm or other hardware method must power on the PC after a full shutdown. Missions currently prepare local briefings and task reviews; JARVIS does not yet execute arbitrary scripts or send external messages.

