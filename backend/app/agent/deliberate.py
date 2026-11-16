"""Drafting and checking: think longer instead of bigger.

Write several answers, have the model judge them, keep the best. A small
model that drafts and checks can beat a single pass from a larger one.
"""
from __future__ import annotations

import re

from .. import llm


async def best(messages: list[dict], ask, drafts: int = 3, first: str | None = None) -> str:
    """Return the best of several drafts for the prompt in `messages`."""
    candidates = [first.strip()] if first and first.strip() else []
    failure: Exception | None = None
    for _ in range(max(0, drafts - len(candidates))):
        try:
            result = await ask(messages, options={"temperature": 0.7})
        except llm.ModelUnavailable as exc:
            failure = exc
            continue
        if result.text.strip():
            candidates.append(result.text.strip())
    if not candidates:
        raise failure or llm.ModelUnavailable("No draft was produced")
    if len(set(candidates)) == 1:
        return candidates[0]
    question = next((str(m.get("content") or "") for m in reversed(messages) if m.get("role") == "user"), "")
    listing = "\n\n".join(f"Draft {number}:\n{text}" for number, text in enumerate(candidates, start=1))
    try:
        verdict = await ask(
            [
                {"role": "system", "content": "You are a strict judge. Pick the draft that answers the question most correctly and usefully. Reply with the draft number only."},
                {"role": "user", "content": f"Question:\n{question}\n\n{listing}\n\nWhich draft is best? Reply with its number only."},
            ],
            options={"temperature": 0},
        )
    except llm.ModelUnavailable:
        return candidates[0]
    match = re.search(r"\d+", verdict.text)
    choice = int(match.group()) if match else 1
    return candidates[choice - 1] if 1 <= choice <= len(candidates) else candidates[0]
