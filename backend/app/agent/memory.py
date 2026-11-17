"""Long-term facts about the owner, sealed at rest."""
from __future__ import annotations

import re
import sqlite3
import uuid
from datetime import datetime, timezone

from .. import vault

NAME = "memory"
WORD = re.compile(r"[a-z0-9]+")
STOP = {
    "a", "an", "and", "are", "about", "did", "do", "for", "from", "i", "in", "is", "it", "me", "my", "of", "on",
    "s", "tell", "that", "the", "to", "was", "what", "when", "where", "who", "you", "your", "told",
}


def _words(text: str) -> set[str]:
    found = set()
    for word in WORD.findall(text.lower()):
        if word in STOP or len(word) < 2:
            continue
        found.add(word)
        if len(word) > 4 and word.endswith("s"):
            found.add(word[:-1])
        if len(word) > 5 and word.endswith("ies"):
            found.add(word[:-3] + "y")
    return found


def all_facts(connection: sqlite3.Connection) -> list[dict]:
    return vault.get(connection, NAME, [])


def remember(connection: sqlite3.Connection, fact: str) -> dict:
    text = " ".join(fact.split())
    if not text:
        raise ValueError("Nothing to remember")
    facts = all_facts(connection)
    for existing in facts:
        if existing["fact"].lower() == text.lower():
            return existing
    entry = {"id": uuid.uuid4().hex[:12], "fact": text, "created_at": datetime.now(timezone.utc).isoformat()}
    facts.append(entry)
    vault.put(connection, NAME, facts)
    return entry


def recall(connection: sqlite3.Connection, query: str, limit: int = 5) -> list[dict]:
    wanted = _words(query)
    if not wanted:
        return []
    scored = []
    for position, entry in enumerate(all_facts(connection)):
        overlap = len(wanted & _words(entry["fact"]))
        if overlap:
            scored.append((overlap, position, entry))
    scored.sort(key=lambda item: (-item[0], -item[1]))
    return [entry for _, _, entry in scored[: max(1, limit)]]


def forget(connection: sqlite3.Connection, fact_id: str) -> bool:
    facts = all_facts(connection)
    kept = [entry for entry in facts if entry["id"] != fact_id]
    if len(kept) == len(facts):
        return False
    vault.put(connection, NAME, kept)
    return True


def digest(connection: sqlite3.Connection, max_chars: int = 1200) -> str:
    """The newest facts that fit, oldest first, for the system prompt."""
    lines: list[str] = []
    used = 0
    for entry in reversed(all_facts(connection)):
        line = "- " + entry["fact"]
        if used + len(line) + 1 > max_chars:
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(reversed(lines))
