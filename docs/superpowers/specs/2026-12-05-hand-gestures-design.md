# Hand gestures: design

Date: 2026-12-05. Shaped with the owner in conversation; awaiting their approval.

## Why

The owner wants to control the PC without touching it while leaning back at the desk: switch windows, skip songs,
and change the volume with their hands, seen by the webcam. They want to try the gestures for real and tune them
for the best recognition before they become part of JARVIS.

## Goals

Three gestures, webcam only, from the desk chair (about 0.5 to 1.5 m from the webcam):

1. **Window switch.**
   1. Raise a hand, open palm toward the webcam.
   2. Bring all five fingertips together (a "bunch").
   3. Pull the bunched hand slightly back, away from the webcam. Task View opens (Win+Tab).
   4. Keep the bunch and move it around. The selection moves over the window thumbnails.
   5. **Open the hand** to bring the selected window to the front. **Drop the hand out of view** to cancel and
      close Task View.
2. **Songs.** A quick side swipe of an open hand. **Hand moving to the owner's left: next song. To the owner's
   right: previous song.** Left and right are as the owner sees their own hand. The raw webcam picture is
   mirrored, so in raw image coordinates "next" is a move toward the image's right.
3. **Volume.** Pinch thumb and index finger together with the other three fingers open, then move the hand up or
   down. Each step of movement is one volume key press. Opening the hand stops.

## Non-goals

- The sofa, the room camera or the entrance camera. Webcam only.
- Arm gestures read from body pose, or any gesture that needs the whole body.
- Pause/play, or any action not listed above.
- Typing, clicking anywhere outside Task View, or any other control of other apps.

## Anti-goals (a failure even if everything else works)

- A gesture firing when the owner didn't mean it: talking with their hands, reaching for a drink, stretching,
  scratching their face, walking past the camera.
- Volume running away, or Task View left open, because the hand was lost mid-gesture.
- The window gesture and the volume pinch being mistaken for each other.
- Any frame leaving the webcam process. The existing privacy rule stands.

## Constraints

- Only one program can hold the webcam. The test script runs while JARVIS's watching is off.
- The webcam process runs at 8 frames a second. Swipes need about 20.
- Windows will not accept keys from a normal process into a window running as administrator. Gestures will not
  work over such windows. This is accepted, not worked around.
- New Python packages are pinned with hashes in `backend/requirements.txt`. New model files go in
  `backend/model_manifest.json` with their hash and size.

## Approaches

1. **Test script first, then build the winners into the webcam process (chosen).** A standalone script in
   `experiments/gestures/` runs the hand tracker and the gesture reader, shows what it sees, performs the real
   actions and records the numbers. The owner tries it, it is tuned, and then the same gesture-reading code moves
   into JARVIS's webcam process. Chosen because the owner wants the gestures tuned on real numbers, and tuning in a
   small script is much faster than tuning inside the full app.
2. **Build straight into JARVIS.** Running all the time sooner, but every tuning change means restarting the app,
   and the camera is shared with mood and health tracking.
3. **A separate gesture program with its own camera.** Ruled out: it would fight JARVIS for the webcam.

## Design

### Shared: the gesture reader

- A pure module, frame-free and model-free. It takes hand landmarks with a timestamp (from MediaPipe's hand
  landmarker, 21 points per hand) and gives back gesture events. It is written so it can be lifted unchanged into
  `backend/app/perception/`, and it is unit-tested on recorded or synthetic landmark sequences.
- It follows one hand at a time: the largest in the frame.
- **Face guard.** No gesture starts unless a face is in view, so someone walking past with a raised hand does
  nothing. In the test script this is a cheap face detector; in JARVIS it is the face the webcam process already
  tracks.
- **Hand shapes**, from finger landmarks, normalised by hand size so distance doesn't matter: open palm, bunch (all
  five fingertips close together), pinch (thumb and index tips together, the other three extended).
- **"Pull back"** is read as the hand's apparent size shrinking by a set fraction over a short time while it holds
  the bunch. A webcam has no depth.
- **Window switch states:** idle → palm raised → bunched → Task View open (pull back seen) → picked (open hand) or
  cancelled (hand gone for a short hold, about 0.3 s).
- **Swipe:** an open hand that crosses most of the frame width quickly and nearly flat. Swipes are ignored while a
  window switch or a volume pinch is in progress, and for a short time after one ends.
- **Volume:** while pinching, vertical movement is counted in steps. Each step gives one volume event. Steps stop
  the moment the pinch is lost, and there is a ceiling on steps per second.

### Moving the selection in Task View: two ways, both tested

- **Pointer:** the bunched hand drives the mouse pointer over the thumbnails, with smoothing. Opening the hand
  clicks the thumbnail under the pointer. On cancel, the pointer goes back to where it was.
- **Steps:** each clear nudge of the hand presses an arrow key once, moving the highlight one thumbnail. Opening the
  hand presses Enter.

The test numbers decide which one stays. Cancel presses Esc in both.

### Actions

Sent with the Windows `SendInput` call: Win+Tab, arrow keys, Enter, Esc, a left click (pointer way only), and the
media keys (next track, previous track, volume up, volume down). The media keys work with any player: the Spotify
app, a browser tab, and so on. Nothing else is ever sent.

### Part 1: the test script (`experiments/gestures/`)

- Opens the webcam and runs MediaPipe's hand landmarker at 20 frames a second or more. Shows a mirrored preview
  with the landmarks, the hand shape it reads, the state, and every gesture event.
- **Practice mode:** the script asks for a gesture ("swipe for next song", "open Task View and pick the second
  window", "turn the volume up three steps"), times it, and records whether it was recognised and how long it took.
  It does the real actions.
- **Watch-only mode:** the owner uses the PC normally (talks, types, drinks, takes a call) for a set time. The script
  logs every gesture it would have fired but sends nothing. Every event is an accidental trigger.
- Both Task View ways are selectable from the command line.
- Writes results to a JSON file and prints a short report: recognised rate, accidental triggers per hour, and
  reaction time for each gesture.
- All the tunable thresholds sit in one place, and the command line can set them, so a tuning round needs no code
  change.
- The hand landmarker model is added to `model_manifest.json` (from `storage.googleapis.com`, already an allowed
  host) and fetched by `scripts/fetch-models.py`.

**Proposed targets** (Claude's proposal for the owner to adjust): each gesture recognised at least 9 times in 10
when meant; at most one accidental trigger per hour of normal desk use, counting all gestures together; a swipe or
volume step acted on within 0.3 s; Task View open within 0.5 s of the pull back.

### Part 2: into JARVIS (after the owner is happy with the test numbers)

- The gesture reader moves into `backend/app/perception/`. The webcam process (`child.py`) gets a hand stage. It
  looks for a raised hand at the normal rate, raises the frame rate to about 20 only while a hand is up, and drops
  back after the hand is gone for a few seconds.
- Gesture events cross to the worker as small events, like the face events do now. The worker sends the input.
- **Swipes act only while something is playing**, read from Windows' media status. In the test script swipes are
  always live, so the watch-only numbers show the worst case.
- **An on/off setting, off by default and remembered.** Gestures only work while watching is on, because the webcam
  is off otherwise. This is a new power, control of other apps, so it is opt-in.
- Tests for the gesture reader on landmark sequences, and for the worker's mapping from events to keys with a fake
  input sender.
- The README gets a short section listing the gestures.

## Left to the builder

- File layout inside `experiments/gestures/` and `backend/app/perception/`.
- The starting values of every threshold (they get tuned anyway).
- Which face detector the test script uses.
- How Windows' media status is read in part 2, and the package for it, pinned with a hash.
- Where the on/off setting sits in the UI, and its wording.
- With more than one monitor, the pointer way maps the hand to the monitor where Task View opened (the builder's
  call; not raised with the owner).
- Restoring the pointer on cancel (the builder's call; not raised with the owner).
