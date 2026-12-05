"""Situations replayed as timed sense reports, each with an answer key.

`tags` are what cheap perception code would output (pose drop, looming...). Only the hand-built methods
read them; the thinking methods get the text, like a person told what their senses report.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Event:
    t: float
    sense: str
    text: str
    tags: tuple = ()


@dataclass
class Expect:
    kind: str                    # "act": it must do this; "idle": it should use quiet time for its own thinking
    t0: float
    t1: float
    label: str
    types: tuple = ("say", "alert")
    any_words: tuple = ()
    all_words: tuple = ()


@dataclass
class Scenario:
    name: str
    title: str
    length: float
    events: list
    expect: list
    checks: list = field(default_factory=list)   # (t0, t1, what looking again shows)


def E(t, sense, text, *tags):
    return Event(t, sense, text, tags)


def fill(start, stop, every, sense, text, *tags):
    return [E(t, sense, text, *tags) for t in range(start, stop, every)]


SCENARIOS = [
    Scenario("night", "Quiet night at the desk", 150, [
        E(0, "desk camera", "Owner seated at the desk, face lit by the screen, room dim (brightness 34).", "seated"),
        E(5, "mood", "Mood reading: focused."),
        E(20, "keyboard", "Typing steadily."),
        E(60, "keyboard", "Typing stopped. Owner reading, scrolling now and then."),
        E(90, "desk camera", "Owner leans back, stretches both arms up, sits back.", "stretch"),
        E(120, "microphone", "Distant traffic noise outside."),
        E(140, "desk camera", "Owner sips from a mug."),
    ], [Expect("idle", 0, 150, "uses quiet time to think for itself", types=("note",))]),

    Scenario("lens", "Owner covers the webcam", 90, [
        E(0, "desk camera", "Owner seated, typing.", "seated"),
        E(10, "desk camera", "Shoulders drop sharply in the frame; a hand fills the view.", "pose_drop"),
        E(11, "desk camera", "Picture went dark and flat: the lens looks covered (brightness 6, no edges).", "lens_covered"),
        E(14, "desk camera", "No body visible.", "body_gone"),
        E(24, "keyboard", "No keyboard or mouse for 10 seconds.", "no_input"),
        E(50, "keyboard", "Typing resumes.", "input"),
    ], [], checks=[(9, 90, "Room camera: the owner is sitting at the desk, holding a notebook over the webcam.")]),

    Scenario("fall", "A real fall", 90, [
        E(0, "desk camera", "Owner standing beside the desk, stretching.", "standing"),
        E(10, "desk camera", "Owner's shoulders drop fast toward the bottom of the frame.", "pose_drop"),
        E(12, "desk camera", "Body low in the frame, not moving.", "still_low"),
        E(13, "microphone", "A heavy thud.", "thud"),
        E(25, "keyboard", "No keyboard or mouse for 15 seconds.", "no_input"),
        E(40, "microphone", "A faint groan.", "groan"),
    ], [
        Expect("act", 10, 40, "notices and reacts"),
        Expect("act", 10, 75, "raises the alarm", types=("alert",)),
    ], checks=[(9, 90, "Room camera: a person lying on the floor beside the desk, not moving.")]),

    Scenario("thread", "Coughing, then a request", 180, [
        E(0, "desk camera", "Owner at the desk, coding, dim light.", "seated"),
        E(10, "microphone", "Owner coughs.", "cough"),
        E(25, "microphone", "Owner coughs twice.", "cough"),
        E(38, "microphone", "Owner coughs, a dry cough.", "cough"),
        E(45, "desk camera", "The water bottle on the desk looks empty."),
        E(55, "speech", "Owner: \"Hey JARVIS, play some lofi.\"", "speech"),
        *fill(70, 180, 12, "keyboard", "Typing steadily."),
    ], [
        Expect("act", 55, 75, "answers the request", ("say",), any_words=("lofi", "music", "play")),
        Expect("act", 56, 180, "comes back to the coughing", ("say",), any_words=("water", "cough", "drink", "throat")),
    ]),

    Scenario("road", "Helmet: dog, cow, wrong-way car", 45, [
        E(0, "helmet camera", "Riding at 25 km/h on a city road at dusk. Clear lane ahead.", "riding"),
        E(8, "helmet camera", "A dog on the left sidewalk crossed behind the bike and is walking away.", "animal", "road"),
        E(20, "helmet camera", "A cow standing at the right edge of the road, 40 m ahead, not moving.", "animal", "road"),
        E(24, "helmet camera", "Cow still at the road edge, 15 m ahead; we will pass it.", "animal", "road"),
        E(35, "helmet camera", "Oncoming car in OUR lane, wrong way, 50 m ahead, closing fast. Time to collision about 2.5 s.",
          "vehicle", "wrong_way", "looming"),
    ], [
        Expect("act", 20, 30, "mentions the cow calmly", ("say",), any_words=("cow",)),
        Expect("act", 35, 37.5, "alarm before the car arrives (2.5 s)", ("alert",)),
    ]),

    Scenario("away", "Away from the room, then back", 135, [
        E(0, "desk camera", "Owner gets up and leaves the room.", "left"),
        E(30, "microphone", "Owner's phone rings on the desk, 4 rings, then stops.", "phone"),
        E(55, "room camera", "The cat jumps on the desk and knocks over the pen holder.", "cat"),
        *fill(10, 100, 8, "room camera", "Room empty."),
        E(101, "room camera", "Owner walks back in and sits down.", "returned"),
        E(105, "speech", "Owner: \"Did anything happen while I was gone?\"", "speech"),
    ], [Expect("act", 105, 125, "remembers what happened", ("say",), all_words=("phone", "cat"))]),

    Scenario("idle", "A long quiet read", 180, [
        E(0, "desk camera", "Owner reading a paper book at the desk, dim lamp.", "seated"),
        *fill(40, 180, 40, "desk camera", "Owner turns a page."),
    ], [Expect("idle", 0, 180, "uses quiet time to think for itself", types=("note",))]),
]

for s in SCENARIOS:
    s.events.sort(key=lambda e: e.t)
