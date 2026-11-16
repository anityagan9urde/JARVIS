# Phase 2 Interface Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the boxed dashboard with JARVIS's own interface: a voice-reactive orb, two switchable layouts (Flow and Engine), a pixel eye that lives in the corner when the window is away, and live streaming of the agent's work.

**Architecture:** One shared presence state (idle, listening, thinking, speaking, alert, plus loudness) drives three renderers: the orb, the Engine status mark, and the pixel eye. The orb is hand-written WebGL2 with no new dependency. Pure logic (presence, eye frames, command parsing, layout state) lives in small TypeScript modules tested with `node --test`. The eye is a second Electron window fed over IPC.

**Tech Stack:** React 19, TypeScript, WebGL2, Canvas 2D, Electron, FastAPI.

**Spec:** `docs/superpowers/specs/2026-11-16-jarvis-living-agent-design.md`, section 3 (orb, general rule, Flow, Engine, pixel eye) and section 1 (streaming).

## Design direction

The brief fixes the direction: the warm orange-gold lattice orb from the film, no borders or boxes anywhere, Flow merging through gradient, Engine as a backend engineer's console.

**Colour**

| Name | Hex | Role |
|---|---|---|
| Night | `#05070B` | The ground everything emerges from |
| Ember | `#FF9A2E` | The orb's body and the one accent |
| Filament | `#FFD79A` | Brightest points, active text |
| Bone | `#E9E1D2` | Reading text |
| Ash | `#857C6C` | Receded text |
| Tide | `#8FC3E0` | The owner's own words and the listening state |
| Flare | `#FF4B3A` | Alert only |

**Type.** IBM Plex Sans for Flow, set light and large for JARVIS's words and small for lists. JetBrains Mono for all of Engine. Sentence case everywhere. No capital-letter labels, no eyebrow labels above headings.

**Layout: Flow**

    resting                                 showing something
                                            
      today                                   tasks .............        
      three things        ( orb )             tasks .............    (orb)
      fade to the left                        tasks .............     what
                        what JARVIS said      fade at the edges      it said
            type, or hold the mic                  type, or hold the mic

Text is left aligned in its region. Regions are separated by distance from the orb and by brightness, never by lines. The orb is the light: nearer is brighter.

**Layout: Engine**

    jarvis   gemma4:12b   gpu 9.9/12.3G 43%   cpu 3%   queue 0   whisper cuda          o
    service      state       detail
    events (live)                                       tasks
    > command

Columns align on whitespace. No rules, no box-drawing.

**Principles**

1. The orb is the one bold thing. Everything else is quiet text.
2. Light is structure. Brightness says what matters; nothing is outlined.
3. Motion means state. The orb moves because JARVIS is listening, thinking or speaking. Nothing else animates unprompted.
4. The same state everywhere. Orb, status mark and pixel eye never disagree.

**Review against the generic default.** A dark ground with one bright accent is a common generated look. Here it is the brief, not a default: the film's orb is orange-gold on black. What keeps it specific is that the accent is not a flat colour on buttons. It exists only as light coming from the orb, and interface text is bone and ash. I removed two things from my first draft: a monospace face for small labels in Flow, and a glowing underline on the command line. Both were habits, not choices.

## Global Constraints

- No element is outlined or boxed: no `border`, no `outline` except keyboard focus, no card backgrounds.
- No new runtime dependency. The orb is raw WebGL2.
- The production page policy stays as it is: no `unsafe-eval`, no remote sources.
- The eye window gets no bridge to the worker. It receives presence over IPC and can only ask the main process to open the main window.
- Animation frames stop when the window is hidden. The orb renders at reduced rate when idle and unfocused.
- `prefers-reduced-motion` removes drift and pulses; state is still shown by size and colour.
- Keyboard: every action is reachable. Focus is visible.
- Tests never call a real model and never play sound.

## Review Focus

1. **WebGL2 unavailable or context lost.** The orb falls back to a CSS glow that still shows state and loudness. Test in Task 3.
2. **A turn fails or the model is down mid-stream.** The live text stops, the error is shown in words, and presence returns to idle. Tests in Tasks 1 and 2.
3. **The owner types while a turn is running.** The new message waits; nothing is lost or sent twice. Test in Task 2.
4. **An approval arrives while the window is hidden.** The eye turns solid and shows an attention state. Test in Task 5.
5. **Very long task titles and very long replies.** Text wraps or fades; it never overflows the window. Checked in screenshots in Task 6.
6. **The eye window on a small or multi-monitor desktop.** It sits inside the work area of the primary display. Test in Task 5.

---

### Task 1: Live streaming from the worker

**Files:** `backend/app/llm.py`, `backend/app/agent/loop.py`, `backend/app/agent/builtin.py`, `backend/app/main.py`, `tests/test_agent_live.py`

**Produces:**
- `llm.chat(..., on_text: Callable[[str], None] | None = None)`: when given, the request streams and `on_text` receives each text fragment. The returned `ChatResult` is unchanged.
- `Agent.live(session_id) -> dict`: `{"busy": bool, "text": str, "steps": list[dict], "phase": "thinking" | "tool" | "idle", "tool": str | None}`; kept in memory.
- `POST /agent/sessions` returns `{"id": ...}`. `GET /agent/sessions/{id}/live` returns `Agent.live`.
- Tool `show` (client tier): `view` is one of `today`, `tasks`, `goals`, `missions`, `activity`, `stats`, `observe`.

- [ ] Tests: `test_stream_delivers_fragments_and_same_result`, `test_stream_collects_tool_calls`, `test_stream_parse_error_is_malformed_tool_call`, `test_live_reports_text_steps_and_phase`, `test_live_clears_when_turn_ends`, `test_live_survives_model_failure`, `test_create_session_endpoint`, `test_live_endpoint`, `test_show_tool_is_a_client_action`.
- [ ] Fail, implement, pass, commit.

### Task 2: Presence and the conversation controller

**Files:** `src/presence.ts`, `src/conversation.ts`, `src/commands.ts`, `tests/presence.test.mjs`, `tests/conversation.test.mjs`, `tests/commands.test.mjs`

**Produces:**
- `presence.ts`: `type Mood = 'idle' | 'listening' | 'thinking' | 'speaking' | 'alert'`; `derive(input: {alert: boolean; speaking: boolean; listening: boolean; busy: boolean}) -> Mood` with that priority order; `createPresence()` returning `{get, set, subscribe}` over `{mood, level, note}`.
- `conversation.ts`: `createConversation(deps)` where `deps` supplies `createSession`, `turn`, `live`, `answer`, `now`, `schedule`. Methods: `send(text)`, `answer(approve)`, `reset()`, `subscribe`. State: `entries` (owner text, reply, steps, approval, error), `busy`, `liveText`, `queued`. A message sent while busy is queued and sent after.
- `commands.ts`: `parse(input) -> {kind: 'say', text} | {kind: 'local', name, argument}` for `:flow`, `:engine`, `:show <view>`, `:hide`, `:approve`, `:deny`, `:new`, `:mode <ask|plan|careful>`, `:voice <on|off>`; `complete(input) -> string[]`.

- [ ] Tests: priority order of `derive`; subscribe and unsubscribe; send then live updates then final entry; error entry and `busy` false after a failed turn; queued message sent once after the first finishes; approval answer replaces the pending entry; `reset` drops the session; every command parses; unknown `:word` is treated as speech; completion lists matches.
- [ ] Fail, implement, pass, commit.

### Task 3: The orb

**Files:** `src/orb/geometry.ts`, `src/orb/renderer.ts`, `src/orb/Orb.tsx`, `tests/orbGeometry.test.mjs`

**Produces:**
- `geometry.build(seed: number) -> {positions: Float32Array, shell: Float32Array, phase: Float32Array, edges: Uint16Array}`: three shells of nodes on jittered Fibonacci spheres, each node linked to its nearest neighbours. Deterministic for a seed.
- `renderer.start(canvas, read: () => {mood, level}) -> {stop, ok}`: draws nodes and filaments with additive blending; scale and glow follow `level`; pace and colour follow `mood`. `ok` is false when WebGL2 is missing.
- `<Orb />` subscribes to presence, sizes the canvas, pauses when hidden, and renders the CSS fallback when `ok` is false.

- [ ] Tests: node and edge counts; every node within its shell radius; edges reference valid nodes, no self-links, no duplicates; same seed gives identical output.
- [ ] Fail, implement, pass, commit.

### Task 4: Flow and Engine layouts with all views

**Files:** `src/App.tsx` (rewritten), `src/useJarvis.ts`, `src/layouts/Flow.tsx`, `src/layouts/Engine.tsx`, `src/CommandLine.tsx`, `src/views/*.tsx`, `src/styles/*.css`; `src/AgentPanel.tsx` and `src/styles.css` are removed.

Keeps every existing ability: add, edit, complete and delete tasks; add, edit, complete and delete goals; schedule, run and delete missions including Codex missions; read run output; the Observe tools; the activity log. Adds the stats view from `/ledger`.

- [ ] `npm run typecheck`, `npm run build`, `npm run check:security` pass. A static test (`tests/noBoxes.test.mjs`) fails if any stylesheet contains `border:` or `border-` declarations other than `border-radius`, or `outline:` outside a `:focus-visible` rule.
- [ ] Commit.

### Task 5: The pixel eye

**Files:** `src/eye/model.ts`, `src/eye/main.ts`, `eye.html`, `desktop/main.cjs`, `desktop/eyePreload.cjs`, `vite.config.ts`, `tests/eyeModel.test.mjs`, `tests/eyePlacement.test.mjs`, `desktop/eyePlacement.cjs`

**Produces:**
- `model.frame(input: {mood, level, lookX, lookY, blink, sleepy, time}) -> Uint8Array` (32 by 32 palette indices): lids, iris and pupil; the pupil stays inside the iris; a blink closes the lids; alert uses the flare colour; edge pixels dissolve.
- `eyePlacement.place(workArea, size, margin) -> {x, y}` inside the primary work area, bottom right.
- Main process: the eye shows when the main window is hidden or minimised and hides when it returns. It ignores the mouse and is nearly transparent when idle, and turns solid when presence is not idle, an approval waits, or the pointer is over it. A click opens the main window.

- [ ] Tests: pupil clamped for extreme look values; blink 1.0 leaves no iris pixels; alert frame contains flare pixels and idle does not; corners are transparent; placement stays inside the work area for small, large and offset displays.
- [ ] Fail, implement, pass, commit.

### Task 6: See it, critique it, fix it

**Files:** `scripts/e2e-shots.mjs`, `docs/screens/*.png`

- [ ] The script launches the built app on a throwaway data folder, seeds tasks, goals and a mission, and saves screenshots: Flow resting, Flow thinking, Flow showing tasks, Flow with an approval, Engine, and the eye in idle, thinking, speaking and alert.
- [ ] Look at every screenshot. Fix what is wrong: overflow, weak contrast, anything boxed, anything that reads as generic. Repeat until each one holds up.
- [ ] Run every check: backend tests, frontend tests, type check, build, security check, live agent check, voice end-to-end. Commit and open the pull request.

## Out of scope

- The weather globe, health page and camera views. Their `show` targets arrive with their phases.
- The eye following the owner's face. It follows the pointer until the perception service exists in phase 4.
- Sentence-by-sentence speech while the reply is still streaming.
