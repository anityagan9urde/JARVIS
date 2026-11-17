"""Skills: named procedures stored as Markdown files, loaded only when needed.

A skill file is <name>.md with a front matter block:

    ---
    name: morning-brief
    description: How to give the morning briefing
    ---
    Steps...
"""
from __future__ import annotations

import re
from pathlib import Path

from .. import paths

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class SkillNotFound(Exception):
    pass


def directory() -> Path:
    return paths.subdir("skills")


def _parse(path: Path) -> tuple[dict, str] | None:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
    except StopIteration:
        return None
    meta = {}
    for line in lines[1:end]:
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip()] = value.strip()
    if meta.get("name") != path.stem or not NAME.match(path.stem) or not meta.get("description"):
        return None
    return meta, "\n".join(lines[end + 1:]).strip()


def index() -> list[dict]:
    found = []
    for path in sorted(directory().glob("*.md")):
        parsed = _parse(path)
        if parsed:
            found.append({"name": parsed[0]["name"], "description": parsed[0]["description"]})
    return found


def load(name: str) -> str:
    if not isinstance(name, str) or not NAME.match(name):
        raise SkillNotFound(name)
    parsed = _parse(directory() / f"{name}.md")
    if parsed is None:
        raise SkillNotFound(name)
    return parsed[1]


def save(name: str, description: str, body: str) -> None:
    if not NAME.match(name or ""):
        raise ValueError("Skill names use lowercase letters, digits and hyphens")
    summary = description.strip()
    if not summary or "\n" in summary or "\r" in summary:
        raise ValueError("A skill description is one line")
    (directory() / f"{name}.md").write_text(f"---\nname: {name}\ndescription: {summary}\n---\n\n{body.strip()}\n", encoding="utf-8")
