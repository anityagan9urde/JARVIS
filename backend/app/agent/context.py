"""Keeping the conversation inside the model's context window."""
from __future__ import annotations

import json
import re
import uuid

from .. import llm, paths

SPILL_ID = re.compile(r"^[0-9a-f]{12}$")
SPILL_LIMIT = 2000


def estimate(messages: list[dict]) -> int:
    """A rough token count: four characters per token."""
    return sum(len(json.dumps(message, default=str)) for message in messages) // 4


def _render(messages: list[dict]) -> str:
    lines = []
    for message in messages:
        role = message.get("role", "?")
        if message.get("tool_calls"):
            calls = ", ".join(f"{c['function']['name']}({json.dumps(c['function'].get('arguments', {}))})" for c in message["tool_calls"])
            lines.append(f"assistant called: {calls}")
        content = str(message.get("content") or "")
        if content:
            lines.append(f"{role}: {content[:1500]}")
    return "\n".join(lines)


async def compact(messages: list[dict], ask, limit: int = 6000, keep: int = 6) -> list[dict]:
    """Replace older messages with a summary once the conversation grows past the limit."""
    if estimate(messages) <= limit or len(messages) <= 1:
        return messages
    start = max(len(messages) - keep, 1)
    while start < len(messages) - 1 and estimate(messages[start:]) > limit // 2:
        start += 1
    while start < len(messages) - 1 and messages[start].get("role") == "tool":
        start += 1  # never begin with a tool result whose call was summarised away
    older, recent = messages[:start], messages[start:]
    try:
        result = await ask(
            [
                {"role": "system", "content": "Summarise this conversation between the owner and JARVIS in under 200 words. Keep names, decisions, facts the owner stated, and anything still unfinished. Output only the summary."},
                {"role": "user", "content": _render(older)[:24000]},
            ],
            options={"temperature": 0},
        )
        note = "Summary of the earlier conversation: " + (result.text.strip() or "(nothing notable)")
    except llm.ModelUnavailable:
        note = "Earlier conversation omitted to save space."
    return [{"role": "system", "content": note}, *recent]


def spill(text: str, limit: int = SPILL_LIMIT) -> str:
    """Save a long result to disk and return a preview that says how to read the rest."""
    if len(text) <= limit:
        return text
    spill_id = uuid.uuid4().hex[:12]
    (paths.subdir("spill") / f"{spill_id}.txt").write_text(text, encoding="utf-8")
    return (
        f"{text[:limit]}\n[Result too long: {len(text)} characters, showing the first {limit}. "
        f"Read more with read_result, id {spill_id} .]"
    )


def read_spill(spill_id: str, offset: int = 0, length: int = SPILL_LIMIT) -> str:
    if not isinstance(spill_id, str) or not SPILL_ID.match(spill_id):
        raise ValueError("Unknown result id")
    file = paths.subdir("spill") / f"{spill_id}.txt"
    if not file.is_file():
        raise ValueError("Unknown result id")
    text = file.read_text(encoding="utf-8")
    start = max(0, int(offset))
    return text[start:start + max(1, min(int(length), 8000))]
