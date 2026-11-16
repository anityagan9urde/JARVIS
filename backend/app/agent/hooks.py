"""Owner rules that run before a tool is used.

<data>/hooks.json holds a list of rules, first match wins:

    [{"tool": "delete_*", "action": "deny", "reason": "No deleting"},
     {"tool": "create_task", "action": "review"}]

If the file exists but cannot be understood, nothing is trusted: every tool
needs approval until the file is fixed.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from .. import paths

ACTIONS = ("allow", "deny", "review")


def path() -> Path:
    return paths.data_dir() / "hooks.json"


@dataclass
class Rules:
    rules: list[dict] = field(default_factory=list)
    error: str | None = None

    def decide(self, tool_name: str) -> tuple[str, str]:
        if self.error:
            return "review", f"The hooks file is invalid ({self.error}), so every tool needs approval."
        for rule in self.rules:
            if fnmatchcase(tool_name, rule["tool"]):
                return rule["action"], rule.get("reason") or ""
        return "allow", ""


def load() -> Rules:
    file = path()
    if not file.exists():
        return Rules()
    try:
        data = json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return Rules(error=f"cannot read: {exc}")
    if not isinstance(data, list):
        return Rules(error="expected a list of rules")
    rules = []
    for number, item in enumerate(data, start=1):
        if not isinstance(item, dict) or not isinstance(item.get("tool"), str) or not item["tool"]:
            return Rules(error=f"rule {number} needs a tool pattern")
        if item.get("action") not in ACTIONS:
            return Rules(error=f"rule {number} has an unknown action")
        reason = item.get("reason")
        rules.append({"tool": item["tool"], "action": item["action"], "reason": reason if isinstance(reason, str) else ""})
    return Rules(rules=rules)
