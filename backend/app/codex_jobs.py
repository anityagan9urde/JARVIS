from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def codex_executable() -> str | None:
    configured = os.environ.get("JARVIS_CODEX_PATH")
    if configured:
        path = Path(configured)
        return str(path) if path.is_file() else None
    return shutil.which("codex.exe") or shutil.which("codex")


def run_codex(workspace: str, instructions: str, access: str, resume_latest: bool = False) -> str:
    executable = codex_executable()
    if not executable:
        raise RuntimeError("Codex CLI is unavailable. Set JARVIS_CODEX_PATH to codex.exe.")
    root = Path(workspace).expanduser().resolve()
    if not root.is_dir():
        raise RuntimeError("Codex workspace does not exist.")
    if access not in ("read-only", "workspace-write"):
        raise RuntimeError("Invalid Codex access level.")
    if resume_latest:
        command = [
            executable, "exec", "resume", "--last",
            "-c", f'sandbox_mode="{access}"',
            "-c", 'approval_policy="never"', "-",
        ]
    else:
        command = [
            executable, "exec", "-C", str(root), "--sandbox", access,
            "-c", 'approval_policy="never"', "--skip-git-repo-check", "-",
        ]
    try:
        result = subprocess.run(
            command, input=instructions, text=True, capture_output=True,
            timeout=1800, cwd=root, check=False, encoding="utf-8", errors="replace",
            env={**os.environ, "ELECTRON_RUN_AS_NODE": ""},
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Codex timed out after 30 minutes; inspect the workspace before another run.") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-1500:]
        raise RuntimeError(f"Codex exited with code {result.returncode}: {detail}")
    return (result.stdout or "Codex finished without a text summary.").strip()[-12000:]

