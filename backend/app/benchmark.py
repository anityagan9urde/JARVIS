"""The private benchmark: the owner's own tasks, scored per unit of compute.

Tasks live in the local database and never in the repository.
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone

from . import llm, metrics

KINDS = ("contains", "regex", "tool")


def setup(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS bench_tasks (
            id TEXT PRIMARY KEY, prompt TEXT NOT NULL, check_kind TEXT NOT NULL, check_value TEXT NOT NULL,
            tools TEXT, approved_for_cloud INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS bench_results (
            id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, task_id TEXT NOT NULL, model TEXT NOT NULL,
            passed INTEGER NOT NULL, seconds REAL NOT NULL, eval_tokens INTEGER NOT NULL,
            output TEXT NOT NULL, run_at TEXT NOT NULL);
        """
    )


def _split_tool(value: str) -> tuple[str, dict]:
    name, sep, raw = value.partition(":")
    if not sep:
        return name.strip(), {}
    wanted = json.loads(raw)
    if not isinstance(wanted, dict):
        raise ValueError("Tool arguments must be an object")
    return name.strip(), wanted


def _same(expected, actual) -> bool:
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.strip().lower() == actual.strip().lower()
    return expected == actual


def check(kind: str, value: str, result: llm.ChatResult) -> bool:
    try:
        if kind == "contains":
            return value.lower() in result.text.lower()
        if kind == "regex":
            return re.search(value, result.text) is not None
        if kind == "tool":
            name, wanted = _split_tool(value)
            return any(
                call["name"] == name and all(key in call["arguments"] and _same(item, call["arguments"][key]) for key, item in wanted.items())
                for call in result.tool_calls
            )
    except (ValueError, re.error):
        return False
    return False


def add_task(connection: sqlite3.Connection, prompt: str, check_kind: str, check_value: str, tools: list[dict] | None = None) -> dict:
    if not prompt.strip():
        raise ValueError("Prompt is empty")
    if check_kind not in KINDS:
        raise ValueError(f"Unknown check kind: {check_kind}")
    if check_kind == "regex":
        try:
            re.compile(check_value)
        except re.error as exc:
            raise ValueError(f"Invalid pattern: {exc}") from exc
    if check_kind == "tool":
        try:
            name, _ = _split_tool(check_value)
        except ValueError as exc:
            raise ValueError(f"Invalid tool check: {exc}") from exc
        if not name:
            raise ValueError("Tool check needs a tool name")
    task_id = str(uuid.uuid4())
    connection.execute(
        "INSERT INTO bench_tasks (id, prompt, check_kind, check_value, tools, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (task_id, prompt.strip(), check_kind, check_value, json.dumps(tools) if tools else None, datetime.now(timezone.utc).isoformat()),
    )
    return next(task for task in tasks(connection) if task["id"] == task_id)


def tasks(connection: sqlite3.Connection) -> list[dict]:
    cursor = connection.execute(
        "SELECT id, prompt, check_kind, check_value, tools, approved_for_cloud, created_at FROM bench_tasks ORDER BY rowid"
    )
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


async def run(connection: sqlite3.Connection, model: str, ask=llm.chat) -> dict:
    run_id = str(uuid.uuid4())
    total = passed = tokens = 0
    seconds = 0.0
    for task in tasks(connection):
        total += 1
        tools = json.loads(task["tools"]) if task["tools"] else None
        try:
            result = await ask([{"role": "user", "content": task["prompt"]}], model=model, tools=tools)
            ok = check(task["check_kind"], task["check_value"], result)
            output = result.text or json.dumps(result.tool_calls)
            spent, used = result.seconds, result.eval_tokens
        except llm.ModelUnavailable as exc:
            ok, output, spent, used = False, f"model unavailable: {exc}", 0.0, 0
        passed += int(ok)
        seconds += spent
        tokens += used
        connection.execute(
            "INSERT INTO bench_results (run_id, task_id, model, passed, seconds, eval_tokens, output, run_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, task["id"], model, int(ok), spent, used, output[:4000], datetime.now(timezone.utc).isoformat()),
        )
    per_minute = passed / (seconds / 60) if seconds > 0 else 0.0
    if total:
        metrics.record(connection, "bench.pass_rate", passed / total, model=model)
        metrics.record(connection, "bench.passed_per_gpu_minute", per_minute, model=model)
    return {"model": model, "tasks": total, "passed": passed, "seconds": seconds, "eval_tokens": tokens, "passed_per_gpu_minute": per_minute}


def summary(connection: sqlite3.Connection) -> list[dict]:
    """The latest run for each model."""
    cursor = connection.execute(
        """
        SELECT model, COUNT(*) AS tasks, SUM(passed) AS passed, SUM(seconds) AS seconds,
               SUM(eval_tokens) AS eval_tokens, MAX(run_at) AS run_at
        FROM bench_results
        WHERE run_id IN (
            SELECT run_id FROM bench_results AS latest
            WHERE latest.id = (SELECT MAX(id) FROM bench_results AS inner_rows WHERE inner_rows.model = latest.model))
        GROUP BY model ORDER BY model
        """
    )
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]
