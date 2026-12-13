"""Practice prompts, scoring of what the reader did, and a report against the owner's targets.

Latency is measured from the capture of the frame that produced an event to the moment its action was sent:
camera, models, reader and SendInput together. A gesture's own length (from its movement starting to the event)
is reported separately as gesture_s.
"""
from __future__ import annotations

import random
import statistics
from dataclasses import dataclass

import backend_path  # noqa: F401
from app.perception.gestures import Event

IGNORED = {"point", "step"}
TARGET_RECOGNISED = 0.9
TARGET_LATENCY_S = {"swipe": 0.3, "volume": 0.3, "window": 0.5}
TARGET_PER_HOUR = 1.0


@dataclass(frozen=True)
class Trial:
    prompt: str
    expect: list[str]
    timeout_s: float = 6.0


@dataclass(frozen=True)
class Logged:
    event: Event
    frame_t: float
    sent_t: float


PRACTICE: list[Trial] = (
    [Trial("Swipe to your LEFT for the next song", ["next"])] * 10
    + [Trial("Swipe to your RIGHT for the previous song", ["previous"])] * 10
    + [Trial("Pinch and raise: volume UP three steps", ["volume_up"] * 3)] * 5
    + [Trial("Pinch and lower: volume DOWN three steps", ["volume_down"] * 3)] * 5
    # The window switch has five parts and a choice to make, so it gets twice as long.
    + [Trial("Open Task View, move, and open your hand to PICK a window", ["taskview_open", "pick"], 12.0)] * 10
    + [Trial("Open Task View, then drop your hand to CANCEL", ["taskview_open", "cancel"], 12.0)] * 5
)


def practice_trials(rng: random.Random | None = None, only: str | None = None) -> list[Trial]:
    """The practice set, shuffled; `only` keeps one group: swipe, volume or window."""
    trials = [t for t in PRACTICE if only is None or group_of(t.expect[0]) == only]
    (rng or random).shuffle(trials)
    return trials


def group_of(kind: str) -> str:
    if kind in ("next", "previous"):
        return "swipe"
    if kind.startswith("volume"):
        return "volume"
    return "window"


def score_trial(trial: Trial, logged: list[Logged], start: float) -> dict:
    inside = [item for item in logged
              if start <= item.event.t <= start + trial.timeout_s and item.event.kind not in IGNORED]
    matched: list[Logged] = []
    misfires = 0
    for item in inside:
        if len(matched) < len(trial.expect) and item.event.kind == trial.expect[len(matched)]:
            matched.append(item)
        else:
            misfires += 1
    recognised = len(matched) == len(trial.expect)
    last = matched[-1].event if recognised else None
    return {
        "group": group_of(trial.expect[0]),
        "recognised": recognised,
        "misfires": misfires,
        "gesture_s": round(last.t - last.detail["began"], 3) if last and "began" in last.detail else None,
        "latency_s": round(max(m.sent_t - m.frame_t for m in matched), 4) if recognised else None,
    }


def _triggers(events: list[Event]) -> list[str]:
    """One trigger per gesture: a volume run counts once, a window switch counts at its taskview_open."""
    kinds, runs = [], set()
    for event in events:
        if event.kind in IGNORED or event.kind in ("pick", "cancel"):
            continue
        if event.kind.startswith("volume"):
            run = event.detail.get("began")
            if run in runs:
                continue
            runs.add(run)
        kinds.append(event.kind)
    return kinds


def _percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(share * (len(ordered) - 1))))]


def summarise(practice: list[dict], watch: dict | None) -> dict:
    summary: dict = {"groups": {}}
    for group in ("swipe", "volume", "window"):
        results = [r for r in practice if r["group"] == group]
        if not results:
            continue
        latencies = [r["latency_s"] for r in results if r["latency_s"] is not None]
        rate = sum(r["recognised"] for r in results) / len(results)
        p90 = _percentile(latencies, 0.9) if latencies else None
        summary["groups"][group] = {
            "trials": len(results),
            "recognised": round(rate, 3),
            "misfires": sum(r["misfires"] for r in results),
            "latency_median_s": round(statistics.median(latencies), 4) if latencies else None,
            "latency_p90_s": p90,
            "pass_recognised": rate >= TARGET_RECOGNISED,
            "pass_latency": p90 is not None and p90 <= TARGET_LATENCY_S[group],
        }
    if watch is not None:
        triggers = _triggers(watch["events"])
        hours = max(watch["seconds"], 1e-9) / 3600
        by_kind: dict[str, int] = {}
        for kind in triggers:
            by_kind[kind] = by_kind.get(kind, 0) + 1
        per_hour = round(len(triggers) / hours, 2)
        summary["watch"] = {"seconds": watch["seconds"], "triggers": len(triggers), "per_hour": per_hour,
                            "by_kind": by_kind, "pass": per_hour <= TARGET_PER_HOUR}
    return summary


def _verdict(ok: bool) -> str:
    return "PASS" if ok else "FAIL"


def report(summary: dict) -> str:
    lines = []
    for group, g in summary.get("groups", {}).items():
        lines.append(f"{group:7} recognised {g['recognised']:.0%} of {g['trials']}  (target >= {TARGET_RECOGNISED:.0%})"
                     f"  {_verdict(g['pass_recognised'])}   misfires {g['misfires']}")
        p90 = "n/a" if g["latency_p90_s"] is None else f"{g['latency_p90_s']:.3f} s"
        lines.append(f"{group:7} reaction p90 {p90}  (target <= {TARGET_LATENCY_S[group]:.1f} s)  {_verdict(g['pass_latency'])}")
    if "watch" in summary:
        w = summary["watch"]
        kinds = ", ".join(f"{k} {n}" for k, n in sorted(w["by_kind"].items())) or "none"
        lines.append(f"accidental triggers {w['per_hour']:.1f} per hour over {w['seconds'] / 60:.0f} min"
                     f"  (target <= {TARGET_PER_HOUR:.0f})  {_verdict(w['pass'])}   [{kinds}]")
    return "\n".join(lines) or "Nothing to report."
