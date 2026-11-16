"""Hardware ledger: what the machine has, what is budgeted, what is in use."""
from __future__ import annotations

import os
import sqlite3
import subprocess
from datetime import datetime, timezone

import psutil

from . import metrics

# From the design: 12 GB card, CPU kept free for the owner's other work.
# The llm figure is what gemma4:12b measured in the 2026-11-16 bake-off at an 8k context.
BUDGET = {
    "vram_mb": {"desktop": 1024, "llm": 9216, "speech": 1024, "perception": 512},
    "cpu_percent_avg": 5.0,
}

SMI_COMMAND = [
    "nvidia-smi",
    "--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu,power.draw",
    "--format=csv,noheader,nounits",
]

_process = psutil.Process()


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def parse_nvidia_smi(text: str) -> dict | None:
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    fields = [field.strip() for field in lines[0].split(",")]
    if len(fields) != 6:
        return None
    total, used, util, temp, power = (_number(field) for field in fields[1:])
    if total is None or used is None or util is None:
        return None
    return {
        "name": fields[0],
        "vram_total_mb": int(total),
        "vram_used_mb": int(used),
        "util": int(util),
        "temp_c": None if temp is None else int(temp),
        "power_w": power,
    }


def _gpu(run) -> dict | None:
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        done = run(SMI_COMMAND, capture_output=True, text=True, timeout=5, creationflags=flags)
    except (OSError, subprocess.SubprocessError):
        return None
    if getattr(done, "returncode", 1) != 0:
        return None
    return parse_nvidia_smi(done.stdout or "")


def sample(run=subprocess.run) -> dict:
    memory = psutil.virtual_memory()
    try:
        disk_free = psutil.disk_usage(os.path.abspath(os.sep)).free / 1024**3
    except OSError:
        disk_free = 0.0
    return {
        "ts": datetime.now(timezone.utc).isoformat(),
        "gpu": _gpu(run),
        "cpu_percent": psutil.cpu_percent(interval=None),
        "ram_used_mb": int(memory.used / 1024**2),
        "ram_total_mb": int(memory.total / 1024**2),
        "disk_free_gb": round(disk_free, 1),
        "worker_cpu_percent": _process.cpu_percent(interval=None) / (psutil.cpu_count() or 1),
        "worker_rss_mb": int(_process.memory_info().rss / 1024**2),
    }


def record(connection: sqlite3.Connection, reading: dict) -> None:
    gpu = reading.get("gpu")
    if gpu:
        metrics.record(connection, "gpu.vram_used_mb", gpu["vram_used_mb"])
        metrics.record(connection, "gpu.util", gpu["util"])
    metrics.record(connection, "cpu.percent", reading["cpu_percent"])
    metrics.record(connection, "ram.used_mb", reading["ram_used_mb"])
    metrics.record(connection, "worker.cpu_percent", reading["worker_cpu_percent"])
    metrics.record(connection, "worker.rss_mb", reading["worker_rss_mb"])
