# Entrance camera: design

Date: 2026-11-28. Approved by the owner in conversation.

## Why

The Tapo C200 that was the room camera now hangs outside the front door. While JARVIS was running, the room
camera's personality turned it toward the ceiling, and a night of a neighbour's dog getting into the garbage went
unrecorded. The owner needs proof for the landlord, and wants JARVIS to know what happens at the door, for
awareness and safety.

## Goals

- The Tapo becomes the **entrance camera**: a fixed camera JARVIS watches through and never moves, not even by a degree.
- The Room camera setup (personality, views, gestures) stays as it is, for a second camera bought later.
- The owner can watch the door for a set time from the Watching view.
- When JARVIS sees something real at the door, it keeps a few pictures and one line saying what happened.
- The agent can answer "anything at the door last night?" from those events.

## Non-goals

- Alerts, notifications or a running commentary.
- Fall checks, face recognition or mood reading on the entrance camera.
- Recording video.

## Anti-goals (a failure even if everything else works)

- Any code path that can turn the entrance camera.
- Saving anything when nothing happened (a light change, night vision switching on, an empty frame).
- A large or chatty log.

## Already done (2026-11-28)

The movement lock: `onvif.Camera` is locked unless made with `locked=False`, and refuses `move`, `relative`,
`go_to` and `stop` before sending anything. `RoomService` defaults to `locked: True`, which the API cannot change;
free will, the Room page actions, the agent's camera tools and the fall check's desk turn all refuse.

## Approaches considered

1. **JARVIS's own motion detector on the stream (chosen).** It already exists (the `room` perception profile at 4 fps on
   the low stream). It has the picture at the moment of motion, so a brief visitor is still caught. Costs a little CPU
   during a watch; night-vision switching can trigger it, which the model check filters out.
2. **The Tapo's own ONVIF motion events.** The PC stays idle until an event, but the picture is fetched one or two
   seconds later and the brief visitor may be gone; Tapo's ONVIF events are known to be unreliable.
3. **Both.** Most reliable, twice the work, little gain for one doorway.

## Design

- **Separate settings.** The entrance camera gets its own sealed settings record (host, Camera Account, quality).
  The existing room settings move there once, on first start; the Room page then reads "not set up" and refuses
  the entrance camera's address. The entrance camera is always built locked; there is no unlock.
- **Watching view, Front door section.** Watch for 1 hour, 3 hours, 6 hours, overnight (until 08:00), or until stopped.
  Shows whether it is watching and until when, a "Show me one picture" button, and the recent events.
- **Seeing.** Its own perception process on the entrance stream with motion only: no pose, falls, faces or presence.
- **Events.** On motion: take a short burst (about three pictures over about three seconds). The local vision model
  is asked what is there. If it reports something real (a person, an animal, a parcel, something moved), save the
  pictures and one line, such as "01:27 a dog at the garbage bin". If not, discard everything.
- **Limits.** At most one event every 30 seconds. Pictures sealed with the vault key on disk, deleted after 14 days.
- **The agent.** A read-tier tool that lists recent door events, and `look` gains the entrance camera.
- **Docs.** The README's privacy section names door events as the one case where pictures are saved.

## Left to the builder

File and module layout, the exact model prompt, how the burst is captured, the event storage format, how the
watch end time is kept across a restart, and the UI wording.
