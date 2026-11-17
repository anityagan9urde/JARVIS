"""Compare local models on JARVIS's own tool-calling cases.

Usage: python scripts/bakeoff.py --models qwen3.5:9b,gemma4:12b --out docs/bakeoff/2026-11-16.md

Talks only to the local Ollama server.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLLAMA = "http://127.0.0.1:11434"
OPTIONS = {"temperature": 0, "num_ctx": 8192, "seed": 7}


def _norm(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else str(value)
    return str(value).strip().lower()


def _valid(call) -> bool:
    return isinstance(call, dict) and isinstance(call.get("name"), str) and isinstance(call.get("arguments"), dict)


def score(case: dict, tool_calls) -> bool:
    """True when the model's tool calls satisfy the case's expectation."""
    expected = case["expect"]
    calls = tool_calls if isinstance(tool_calls, list) else None
    if calls is None or not all(_valid(call) for call in calls):
        return False
    if expected.get("tool") is None:
        return len(calls) == 0
    matching = [call for call in calls if call["name"] == expected["tool"]]
    if len(matching) < expected.get("count", 1):
        return False
    names = {call["name"] for call in calls}
    if any(other not in names for other in expected.get("also", [])):
        return False

    def satisfies(call) -> bool:
        arguments = call["arguments"]
        for key, wanted in expected.get("args", {}).items():
            if key not in arguments or _norm(arguments[key]) != _norm(wanted):
                return False
        for key, wanted in expected.get("args_contain", {}).items():
            if key not in arguments or _norm(wanted) not in _norm(arguments[key]):
                return False
        return True

    return any(satisfies(call) for call in matching)


def _post(path: str, body: dict, timeout: float = 300.0) -> dict:
    request = urllib.request.Request(OLLAMA + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def _tool_calls(message: dict) -> list[dict]:
    calls = []
    for item in message.get("tool_calls") or []:
        function = item.get("function") if isinstance(item, dict) else None
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            continue
        arguments = function.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                arguments = None
        calls.append({"name": function["name"], "arguments": arguments if isinstance(arguments, dict) else {}})
    return calls


def _vram_mb() -> int | None:
    try:
        done = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        )
        return int(done.stdout.strip().splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _gpu_percent(model: str) -> int | None:
    """Share of the loaded model that sits in GPU memory, from Ollama."""
    try:
        with urllib.request.urlopen(OLLAMA + "/api/ps", timeout=5) as response:
            for item in json.loads(response.read()).get("models", []):
                if item.get("name") == model or item.get("model") == model:
                    size = item.get("size") or 0
                    return round(100 * (item.get("size_vram") or 0) / size) if size else None
    except (OSError, ValueError):
        pass
    return None


MAX_TURNS = 4


def _chat(model: str, system: str, prompt: str, tools: list[dict], think: bool | None, history: list[dict] | None = None) -> dict:
    body = {
        "model": model, "stream": False, "tools": tools, "options": OPTIONS,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}, *(history or [])],
    }
    if think is not None:
        body["think"] = think
    return _post("/api/chat", body)


def converse(ask, max_turns: int = MAX_TURNS) -> tuple[list[dict], str, int, float]:
    """Run a short agent loop: feed each tool call an 'ok' result until the model stops calling tools.

    `ask(history)` returns one Ollama reply. Returns all tool calls, the final text,
    generated tokens, and generation seconds.
    """
    history: list[dict] = []
    calls: list[dict] = []
    text = ""
    tokens = 0
    seconds = 0.0
    for _ in range(max_turns):
        reply = ask(history)
        message = reply.get("message") or {}
        tokens += reply.get("eval_count") or 0
        seconds += (reply.get("eval_duration") or 0) / 1e9
        text = message.get("content") or text
        turn_calls = _tool_calls(message)
        if not turn_calls:
            break
        calls += turn_calls
        history.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": message.get("tool_calls")})
        history += [{"role": "tool", "tool_name": call["name"], "content": "ok"} for call in turn_calls]
    return calls, text, tokens, seconds


def run_model(model: str, data: dict) -> dict:
    try:
        _post("/api/generate", {"model": model, "keep_alive": 0}, timeout=60)  # unload others' leftovers
    except (OSError, ValueError):
        pass
    baseline = _vram_mb()
    think: bool | None = False
    try:
        try:
            first = _chat(model, data["system"], "Hello.", data["tools"], think)
        except urllib.error.HTTPError as exc:
            if exc.code != 400:
                raise
            think = None  # this model has no thinking switch
            first = _chat(model, data["system"], "Hello.", data["tools"], think)
    except (OSError, ValueError) as exc:
        detail = exc.read().decode(errors="replace")[:200] if isinstance(exc, urllib.error.HTTPError) else str(exc)
        return {"model": model, "error": detail or type(exc).__name__}
    loaded = _vram_mb()
    result = {
        "model": model, "error": None, "passed": 0, "total": 0, "failed": [], "details": [],
        "load_seconds": round((first.get("load_duration") or 0) / 1e9, 1),
        "vram_mb": (loaded - baseline) if loaded is not None and baseline is not None else None,
        "gpu_percent": _gpu_percent(model),
    }
    tokens = 0
    eval_seconds = 0.0
    wall = 0.0
    for case in data["cases"]:
        started = time.perf_counter()
        try:
            calls, text, used, spent = converse(
                lambda history: _chat(model, data["system"], case["prompt"], data["tools"], think, history)
            )
        except (OSError, ValueError) as exc:
            calls, text, used, spent = None, f"error: {exc}", 0, 0.0
        wall += time.perf_counter() - started
        tokens += used
        eval_seconds += spent
        ok = score(case, calls)
        result["total"] += 1
        result["passed"] += int(ok)
        if case.get("tier") == "hard":
            result["hard_total"] = result.get("hard_total", 0) + 1
            result["hard_passed"] = result.get("hard_passed", 0) + int(ok)
        if not ok:
            result["failed"].append(case["id"])
            result["details"].append({"id": case["id"], "calls": calls, "text": text[:160]})
        print(f"  {'pass' if ok else 'FAIL'}  {case['id']}", flush=True)
    result["tokens_per_second"] = round(tokens / eval_seconds, 1) if eval_seconds else 0.0
    result["mean_seconds"] = round(wall / max(result["total"], 1), 2)
    try:
        _post("/api/generate", {"model": model, "keep_alive": 0}, timeout=60)
    except (OSError, ValueError):
        pass
    return result


def report(results: list[dict], day: str) -> str:
    lines = [
        f"# Model bake-off, {day}",
        "",
        "Tool-calling cases from `backend/bakeoff_cases.json`, run on this PC through Ollama at temperature 0.",
        "",
        "| Model | Passed | Hard cases | Tokens per second | Mean seconds per case | Load seconds | VRAM used (MB) | In GPU memory |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for item in results:
        if item.get("error"):
            lines.append(f"| {item['model']} | did not run: {item['error']} | | | | | | |")
            continue
        vram = "unknown" if item.get("vram_mb") is None else item["vram_mb"]
        share = "unknown" if item.get("gpu_percent") is None else f"{item['gpu_percent']}%"
        hard = f"{item.get('hard_passed', 0)} of {item['hard_total']}" if item.get("hard_total") else "none"
        lines.append(
            f"| {item['model']} | {item['passed']} of {item['total']} | {hard} | {item['tokens_per_second']} | "
            f"{item['mean_seconds']} | {item['load_seconds']} | {vram} | {share} |"
        )
    for item in results:
        if item.get("error") or not item.get("failed"):
            continue
        lines += ["", f"## Failed cases: {item['model']}", ""]
        details = {entry["id"]: entry for entry in item.get("details", [])}
        for case_id in item["failed"]:
            entry = details.get(case_id)
            if entry:
                lines.append(f"- `{case_id}`: calls `{json.dumps(entry['calls'])}`, text: {entry['text']!r}")
            else:
                lines.append(f"- `{case_id}`")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    data = json.loads((ROOT / "backend" / "bakeoff_cases.json").read_text(encoding="utf-8"))
    results = []
    for model in [name.strip() for name in args.models.split(",") if name.strip()]:
        print(model, flush=True)
        results.append(run_model(model, data))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report(results, date.today().isoformat()), encoding="utf-8", newline="\n")
    out.with_suffix(".json").write_text(json.dumps(results, indent=2), encoding="utf-8", newline="\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
