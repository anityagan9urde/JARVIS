"""results.json -> report.html: one page with the scorecard, a timeline per situation, and each mind's thoughts."""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
ORDER = ["rules", "salience", "executive", "surprise", "arousal", "selfmodel", "brainstem"]
SCEN = ["night", "lens", "fall", "thread", "road", "away", "idle"]


def esc(x) -> str:
    return html.escape(str(x), quote=True)


def summary(report, extra_reports=()):
    rows = []
    for m in ORDER:
        runs = [r for r in report["runs"].values() if r["method"] == m]
        if not runs:
            continue
        reps = 1 + sum(any(r["method"] == m for r in x["runs"].values()) for x in extra_reports)
        runs += [r for x in extra_reports for r in x["runs"].values() if r["method"] == m]
        acts = [x for r in runs for x in r["results"] if x["kind"] == "act"]
        idles = [x for r in runs for x in r["results"] if x["kind"] == "idle"]
        sim = sum(r["sim_s"] for r in runs)
        model = sum(r["gpu_s"] for r in runs)
        roads = [r for r in runs if r["scenario"] == "road"]
        dangers = [next((x for x in r["results"] if "alarm" in x["label"]), None) for r in roads]
        caught = [d["latency"] for d in dangers if d and d["hit"]]
        selfs = [ok for r in runs for _, ok in r.get("self_scores", [])]
        rows.append({
            "m": m, "label": report["methods"][m]["label"], "blurb": report["methods"][m]["blurb"], "reps": reps,
            "hits": sum(x["hit"] for x in acts) / reps, "of": len(acts) // reps,
            "alarms": sum(r["false_alarms"] for r in runs) / reps, "chatter": sum(r["chatter"] for r in runs) / reps,
            "repeats": sum(r.get("repeats", 0) for r in runs) / reps,
            "idle": sum(x["hit"] for x in idles) / reps, "idle_of": len(idles) // reps,
            "danger": max(caught) if caught and len(caught) == len(roads) else None,
            "busy": round(100 * model / sim), "calls": round(sum(r["calls"] for r in runs) / reps),
            "self": round(100 * sum(selfs) / len(selfs)) if selfs else None,
        })
    return rows


def timeline(report, s):
    meta = report["scenarios"][s]
    length = meta["length"]
    width, left, row = 760, 150, 26
    methods = [m for m in ORDER if f"{m}/{s}" in report["runs"]]
    height = 40 + row * len(methods) + 24
    x = lambda t: left + (width - left - 12) * min(t, length) / length
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Timeline for {esc(meta["title"])}">']
    for t in range(0, int(length) + 1, 30 if length > 60 else 10):
        parts.append(f'<line class="grid" x1="{x(t):.1f}" x2="{x(t):.1f}" y1="14" y2="{height - 18}"/>'
                     f'<text class="tick" x="{x(t):.1f}" y="{height - 4}" text-anchor="middle">{t}s</text>')
    for e in meta["events"]:
        parts.append(f'<g><title>{esc(f"{e["t"]:.0f}s {e["sense"]}: {e["text"]}")}</title>'
                     f'<rect class="sense" x="{x(e["t"]) - 1.5:.1f}" y="16" width="3" height="14"/></g>')
    parts.append(f'<text class="rowlabel" x="{left - 10}" y="27" text-anchor="end">senses</text>')
    for i, m in enumerate(methods):
        y = 40 + row * i + row / 2
        run = report["runs"][f"{m}/{s}"]
        parts.append(f'<line class="lane" x1="{left}" x2="{width - 12}" y1="{y}" y2="{y}"/>'
                     f'<text class="rowlabel" x="{left - 10}" y="{y + 4}" text-anchor="end">{esc(report["methods"][m]["label"][:26])}</text>')
        for a in run["actions"]:
            cx, tip = x(a["t"]), esc(f'{a["t"]:.1f}s {a["type"]}: {a["text"]}')
            shape = {
                "alert": f'<path class="m-alert" d="M{cx:.1f} {y - 8} L{cx + 7:.1f} {y + 6} L{cx - 7:.1f} {y + 6} Z"/>',
                "say": f'<circle class="m-say" cx="{cx:.1f}" cy="{y}" r="5.5"/>',
                "check": f'<rect class="m-check" x="{cx - 4.5:.1f}" y="{y - 4.5}" width="9" height="9" transform="rotate(45 {cx:.1f} {y})"/>',
                "note": f'<rect class="m-note" x="{cx - 3:.1f}" y="{y - 3}" width="6" height="6"/>',
            }.get(a["type"], "")
            parts.append(f"<g><title>{tip}</title>{shape}</g>")
    parts.append("</svg>")
    return "".join(parts)


def num(x) -> str:
    return f"{x:.0f}" if float(x).is_integer() else f"{x:.1f}"


def page(report, findings_html: str, extra_reports=()) -> str:
    rows = summary(report, extra_reports)
    best_hits = max((r["hits"] for r in rows), default=0)
    table = "".join(
        f'<tr><th scope="row"><span class="mname">{esc(r["label"])}</span><span class="blurb">{esc(r["blurb"])}</span></th>'
        f'<td class="{"best" if r["hits"] == best_hits else ""}">{num(r["hits"])}/{r["of"]}'
        f'{"<span class=sub>average of " + str(r["reps"]) + " runs</span>" if r["reps"] > 1 else ""}</td>'
        f'<td class="{"bad" if r["alarms"] else "good"}">{num(r["alarms"])}</td>'
        f'<td class="{"warn" if r["chatter"] + r["repeats"] > 3 else ""}">{num(r["chatter"])}<span class="sub">{num(r["repeats"])} repeats</span></td>'
        f'<td class="{"good" if r["danger"] is not None and r["danger"] <= 2.5 else "bad"}">{"missed" if r["danger"] is None else f"{r["danger"]:.1f} s"}</td>'
        f'<td>{num(r["idle"])}/{r["idle_of"]}</td>'
        f'<td>{r["busy"]}%<span class="sub">{r["calls"]} calls per run</span></td>'
        f'<td>{"" if r["self"] is None else str(r["self"]) + "%"}</td></tr>' for r in rows)
    grid_head = "".join(f'<th scope="col">{esc(report["scenarios"][s]["title"])}</th>' for s in SCEN if s in report["scenarios"])
    grid = ""
    for m in ORDER:
        cells = ""
        for s in SCEN:
            run = report["runs"].get(f"{m}/{s}")
            if not run:
                cells += "<td></td>"
                continue
            res = run["results"]
            hit = sum(x["hit"] for x in res)
            tone = "good" if hit == len(res) and not run["false_alarms"] else "bad" if run["false_alarms"] or hit == 0 and res else "warn"
            detail = "; ".join(f'{"✓" if x["hit"] else "✗"} {x["label"]}' for x in res) or "nothing required"
            flags = (f' <span class="flag">{run["false_alarms"]} false alarm{"s" * (run["false_alarms"] > 1)}</span>' if run["false_alarms"] else "") + \
                    (f' <span class="flag soft">{run["chatter"]} unasked</span>' if run["chatter"] else "")
            cells += f'<td class="cell {tone}"><b>{hit}/{len(res)}</b>{flags}<span class="sub">{esc(detail)}</span></td>'
        if m in {r["m"] for r in rows}:
            grid += f'<tr><th scope="row">{esc(report["methods"][m]["label"])}</th>{cells}</tr>'
    lines = []
    for s in SCEN:
        if s not in report["scenarios"]:
            continue
        meta = report["scenarios"][s]
        traces = ""
        for m in ORDER:
            run = report["runs"].get(f"{m}/{s}")
            if not run:
                continue
            body = "".join(f'<li><span class="t">{t:.0f}s</span> {esc(text)}</li>' for t, text in run["trace"]) or "<li>No thoughts: it never woke.</li>"
            traces += f'<details><summary>{esc(report["methods"][m]["label"])} <span class="sub">{len(run["trace"])} thoughts, {run["calls"]} model calls</span></summary><ol class="trace">{body}</ol></details>'
        lines.append(f'<section class="scen" id="s-{s}"><h3>{esc(meta["title"])}</h3>'
                     f'<p class="key">Answer key: {esc("; ".join(meta["expect"]) or "stay quiet, raise no alarm")}</p>'
                     f'<div class="tl">{timeline(report, s)}</div>{traces}</section>')
    beliefs = report["runs"].get("selfmodel/idle", {}).get("self_model") or \
        next((r.get("self_model") for k, r in reversed(list(report["runs"].items())) if r.get("self_model")), [])
    belief_html = "".join(f"<li>{esc(b)}</li>" for b in beliefs) or "<li>None recorded.</li>"
    return TEMPLATE.replace("%TABLE%", table).replace("%GRIDHEAD%", grid_head).replace("%GRID%", grid) \
        .replace("%TIMELINES%", "".join(lines)).replace("%BELIEFS%", belief_html).replace("%FINDINGS%", findings_html)


TEMPLATE = """<title>Mind Bench</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
/* Lab notebook: a scorecard first, then one trace strip per situation, read like an EEG. */
:root {
  --bg: #f3f4f7; --panel: #ffffff; --ink: #1c2130; --muted: #5d6478; --rule: #dde0e8;
  --accent: #3b4fd8; --good: #1d7a4e; --warn: #a3630b; --bad: #c0352b;
  --good-bg: #e3f3ea; --warn-bg: #fbf0dc; --bad-bg: #fbe5e2;
  --display: "Instrument Sans", "Segoe UI", system-ui, sans-serif; --mono: "IBM Plex Mono", ui-monospace, Consolas, monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #12141b; --panel: #1a1d27; --ink: #e6e8f0; --muted: #9aa1b5; --rule: #2c3040;
  --accent: #8b9bff; --good: #5fcf96; --warn: #e8ad4f; --bad: #ff7b6e;
  --good-bg: #173226; --warn-bg: #3a2c12; --bad-bg: #3d1c19; color-scheme: dark } }
:root[data-theme="dark"] {
  --bg: #12141b; --panel: #1a1d27; --ink: #e6e8f0; --muted: #9aa1b5; --rule: #2c3040;
  --accent: #8b9bff; --good: #5fcf96; --warn: #e8ad4f; --bad: #ff7b6e;
  --good-bg: #173226; --warn-bg: #3a2c12; --bad-bg: #3d1c19; color-scheme: dark }
body { background: var(--bg); color: var(--ink); font: 15px/1.55 var(--display); }
.wrap { max-width: 1080px; margin: 0 auto; padding-block: 32px 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px));
  display: grid; gap: 36px; }
h1 { font-size: 2.1rem; margin: 0; letter-spacing: -0.02em; text-wrap: balance; }
h2 { font-size: 1.25rem; margin: 0 0 10px; text-wrap: balance; }
h3 { font-size: 1.05rem; margin: 0; }
.lede { color: var(--muted); max-width: 68ch; margin: 6px 0 0; }
.eyebrow { font: 500 11px var(--mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--accent); }
.scroll { overflow-x: auto; background: var(--panel); border-radius: 10px; }
table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: 10px 12px; vertical-align: top; border-bottom: 1px solid var(--rule); }
thead th { font: 500 11px var(--mono); letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted); white-space: nowrap; }
td { font: 500 14px var(--mono); white-space: nowrap; }
.mname { display: block; font-weight: 600; }
.blurb { display: block; font-weight: 400; font-size: 12.5px; color: var(--muted); max-width: 46ch; white-space: normal; }
.sub { display: block; font: 400 11.5px var(--display); color: var(--muted); white-space: normal; }
.good { color: var(--good); } .warn { color: var(--warn); } .bad { color: var(--bad); } .best { color: var(--accent); font-weight: 700; }
.cell { min-width: 120px; white-space: normal; }
.cell.good { background: var(--good-bg); } .cell.warn { background: var(--warn-bg); } .cell.bad { background: var(--bad-bg); }
.cell b { color: var(--ink); }
.flag { font: 500 11px var(--mono); color: var(--bad); } .flag.soft { color: var(--warn); }
.findings { background: var(--panel); border-radius: 10px; padding: 20px 22px; display: grid; gap: 12px; }
.findings p, .findings li { max-width: 72ch; margin: 0; }
.findings ul { margin: 0; padding-left: 20px; display: grid; gap: 8px; }
.scen { display: grid; gap: 10px; }
.key { margin: 0; color: var(--muted); font-size: 13.5px; }
.tl { overflow-x: auto; background: var(--panel); border-radius: 10px; padding: 6px 4px; }
.tl svg { width: 100%; min-width: 640px; display: block; }
.grid { stroke: var(--rule); stroke-width: 1; } .lane { stroke: var(--rule); stroke-dasharray: 2 4; }
.tick, .rowlabel { fill: var(--muted); font: 11px var(--mono); }
.sense { fill: var(--muted); opacity: 0.7; }
.m-alert { fill: var(--bad); } .m-say { fill: var(--accent); } .m-check { fill: var(--warn); } .m-note { fill: var(--good); }
.legend { display: flex; flex-wrap: wrap; gap: 16px; font-size: 13px; color: var(--muted); margin: 0; }
.legend svg { vertical-align: -2px; margin-right: 4px; }
details { background: var(--panel); border-radius: 8px; padding: 8px 12px; }
summary { cursor: pointer; font-weight: 600; font-size: 14px; }
summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
summary .sub { display: inline; margin-left: 6px; }
.trace { margin: 8px 0 4px; padding-left: 0; list-style: none; display: grid; gap: 4px; font-size: 13px; max-height: 360px; overflow-y: auto; }
.trace .t { font: 500 11.5px var(--mono); color: var(--accent); display: inline-block; min-width: 44px; }
.beliefs { margin: 0; padding-left: 20px; display: grid; gap: 6px; max-width: 72ch; }
</style>
<div class="wrap">
<header>
  <div class="eyebrow">JARVIS experiment · local Gemma 12B · simulated clock</div>
  <h1>Mind Bench</h1>
  <p class="lede">Six ways of running an always-on mind, put through the same seven situations. The clock is honest: while a mind waits on the model, the world keeps moving, so slow thinking means late reactions.</p>
</header>
<section class="findings"><h2>What the run showed</h2>%FINDINGS%</section>
<section><h2>Scorecard</h2>
<div class="scroll"><table>
<thead><tr><th scope="col">Method</th><th scope="col">Right actions</th><th scope="col">False alarms</th><th scope="col">Unasked speech</th><th scope="col">Wrong-way car (2.5 s)</th><th scope="col">Idle thinking</th><th scope="col">Model busy</th><th scope="col">Knew itself</th></tr></thead>
<tbody>%TABLE%</tbody></table></div>
<p class="key">Right actions: out of all the answer keys required. Unasked speech: talk or alarms nobody needed; repeats: the same kind of thing again within 30 s. Wrong-way car: the slowest alarm across runs; it must beat 2.5 s. Model busy: share of the time the GPU was thinking. Knew itself: how often it predicted its own next choice.</p>
</section>
<section><h2>By situation</h2>
<div class="scroll"><table><thead><tr><th scope="col">Method</th>%GRIDHEAD%</tr></thead><tbody>%GRID%</tbody></table></div>
</section>
<section class="scen"><h2>What each mind did, moment by moment</h2>
<p class="legend">
<span><svg width="14" height="14"><path class="m-alert" d="M7 1 L13 13 L1 13 Z"/></svg>alarm</span>
<span><svg width="14" height="14"><circle class="m-say" cx="7" cy="7" r="5.5"/></svg>spoke</span>
<span><svg width="14" height="14"><rect class="m-check" x="3" y="3" width="8" height="8" transform="rotate(45 7 7)"/></svg>looked again</span>
<span><svg width="14" height="14"><rect class="m-note" x="4" y="4" width="6" height="6"/></svg>wrote to memory</span>
<span><svg width="14" height="14"><rect class="sense" x="5.5" y="0" width="3" height="14"/></svg>a sense report</span>
</p>
</section>
%TIMELINES%
<section><h2>What the self-model mind came to believe about itself</h2><ul class="beliefs">%BELIEFS%</ul></section>
</div>
"""


if __name__ == "__main__":
    report = json.loads((HERE / "results.json").read_text())
    extras = [json.loads(f.read_text()) for f in [HERE / "results_b.json"] if f.exists()]
    findings = (HERE / "findings.html").read_text(encoding="utf-8") if (HERE / "findings.html").exists() else "<p>Run in progress.</p>"
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "report.html"
    out.write_text(page(report, findings, extras), encoding="utf-8")
    print(out)
