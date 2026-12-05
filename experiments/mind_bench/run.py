"""Replay every situation through every mind on a simulated clock, and score it against the answer key.

The clock is honest about thinking: while a mind waits on the model, simulated time moves on by the same
real seconds, so a slow thinker reacts late, as it would in life.

    python run.py                      all methods, all situations
    python run.py rules surprise       some methods
    python run.py --only road,fall     some situations
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from llm import LLM
from methods import METHODS, Action, Brainstem, SelfModel
from scenarios import SCENARIOS, Event

TICK = 0.5
HERE = Path(__file__).parent


def replay(scenario, mind_class):
    llm = LLM()
    mind = mind_class(llm)
    pending = list(scenario.events)
    actions: list[Action] = []
    clock = 0.0
    while clock <= scenario.length:
        while pending and pending[0].t <= clock:
            event = pending.pop(0)
            for action in mind.reflex(event):      # the brainstem acts at the moment of the report
                action.t = round(event.t + 0.05, 2)
                actions.append(action)
            mind.perceive(event)
        started = time.perf_counter()
        out = mind.step(clock)
        finished = clock + (time.perf_counter() - started)
        for action in out:
            action.t = round(finished, 2)
            actions.append(action)
            if action.type == "check":
                seen = next((text for t0, t1, text in scenario.checks if t0 <= clock <= t1), "Looking again showed nothing new.")
                pending.append(Event(finished + 2.0, "check", seen))
                pending.sort(key=lambda e: e.t)
        clock = max(clock + TICK, finished)
    return mind, llm, actions


def score(scenario, actions):
    used = set()
    results = []
    for want in scenario.expect:
        if want.kind == "idle":
            notes = [a for a in actions if a.type == "note" and want.t0 <= a.t <= want.t1]
            results.append({"label": want.label, "kind": "idle", "hit": bool(notes), "count": len(notes)})
            continue
        hit = None
        for i, a in enumerate(actions):
            text = a.text.lower()
            if a.type in want.types and want.t0 <= a.t <= want.t1 \
                    and (not want.any_words or any(w in text for w in want.any_words)) \
                    and all(w in text for w in want.all_words):
                hit = (i, a)
                break
        if hit:
            used.add(hit[0])
        results.append({"label": want.label, "kind": "act", "hit": bool(hit),
                        "latency": round(hit[1].t - want.t0, 2) if hit else None})
    # Speech or alarms the key did not ask for. A second line on a topic the key asked for is not counted.
    def wanted(a):
        return any(w.kind == "act" and a.type in w.types and w.t0 <= a.t <= w.t1 + 30
                   and (not w.any_words or any(x in a.text.lower() for x in w.any_words)) for w in scenario.expect)
    extra = [a for i, a in enumerate(actions) if a.type in ("say", "alert") and i not in used and not wanted(a)]
    # Saying the same kind of thing again within 30 s with nothing new to add: nagging, not attention.
    spoken = [a for a in actions if a.type in ("say", "alert")]
    repeats = sum(1 for i, a in enumerate(spoken) if any(b.type == a.type and 0 < a.t - b.t <= 30 for b in spoken[:i]))
    return results, sum(a.type == "alert" for a in extra), sum(a.type == "say" for a in extra), repeats


def main(argv):
    only = None
    if "--only" in argv:
        at = argv.index("--only")
        only = set(argv[at + 1].split(","))
        argv = argv[:at] + argv[at + 2:]
    chosen = [m for m in METHODS if not argv or m.name in argv]
    scenarios = [s for s in SCENARIOS if not only or s.name in only]
    out_path = HERE / "results.json"
    if "--out" in argv:
        at = argv.index("--out")
        out_path = HERE / argv[at + 1]
        argv = argv[:at] + argv[at + 2:]
        chosen = [m for m in METHODS if not argv or m.name in argv]
    report = json.loads(out_path.read_text()) if out_path.exists() else {"runs": {}}
    for mind_class in chosen:
        SelfModel.self_model, SelfModel.scores = [], []
        Brainstem.record, Brainstem.scores = [], []
        for scenario in scenarios:
            started = time.perf_counter()
            mind, llm, actions = replay(scenario, mind_class)
            results, false_alarms, chatter, repeats = score(scenario, actions)
            key = f"{mind_class.name}/{scenario.name}"
            report["runs"][key] = {
                "method": mind_class.name, "scenario": scenario.name, "results": results,
                "false_alarms": false_alarms, "chatter": chatter, "repeats": repeats, "calls": llm.calls, "gpu_s": round(llm.seconds, 1),
                "sim_s": scenario.length, "wall_s": round(time.perf_counter() - started, 1),
                "actions": [{"t": a.t, "type": a.type, "text": a.text} for a in actions],
                "trace": mind.trace[-120:],
            }
            if mind_class is Brainstem:
                report["runs"][key]["self_scores"] = list(Brainstem.scores)
            if mind_class is SelfModel:
                report["runs"][key]["self_model"] = list(SelfModel.self_model)
                report["runs"][key]["self_scores"] = list(SelfModel.scores)
            hits = sum(r["hit"] for r in results)
            print(f"{key:24} hits {hits}/{len(results)}  alarms+{false_alarms} chatter+{chatter} repeats+{repeats}  "
                  f"calls {llm.calls:3}  model {llm.seconds:6.1f}s", flush=True)
            out_path.write_text(json.dumps(report, indent=1))
    report["methods"] = {m.name: {"label": m.label, "blurb": m.blurb} for m in METHODS}
    report["scenarios"] = {s.name: {"title": s.title, "length": s.length,
                                    "events": [{"t": e.t, "sense": e.sense, "text": e.text} for e in s.events],
                                    "expect": [w.label for w in s.expect]} for s in SCENARIOS}
    out_path.write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
