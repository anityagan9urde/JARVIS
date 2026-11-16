"""One call to the local model, with tool calls normalised."""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

import httpx

from . import egress

OLLAMA_URL = os.environ.get("JARVIS_OLLAMA_URL", "http://127.0.0.1:11434")
DEFAULT_MODEL = os.environ.get("JARVIS_MODEL", "gemma4:12b")


CONTEXT_TOKENS = 8192
PARSE_ERRORS = ("syntax error", "unexpected end", "invalid character", "cannot unmarshal", "failed to parse")
_no_thinking: set[str] = set()


class ModelUnavailable(Exception):
    pass


class MalformedToolCall(ModelUnavailable):
    """The model produced a tool call the server could not parse. Worth a retry."""


@dataclass
class ChatResult:
    text: str
    tool_calls: list[dict] = field(default_factory=list)
    eval_tokens: int = 0
    seconds: float = 0.0
    model: str = ""
    prompt_tokens: int = 0


def _arguments(value) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def normalise_tool_calls(raw) -> list[dict]:
    calls = []
    for item in raw if isinstance(raw, list) else []:
        function = item.get("function") if isinstance(item, dict) else None
        if not isinstance(function, dict) or not isinstance(function.get("name"), str) or not function["name"]:
            continue
        calls.append({"name": function["name"], "arguments": _arguments(function.get("arguments"))})
    return calls


async def chat(
    messages: list[dict],
    *,
    model: str | None = None,
    tools: list[dict] | None = None,
    images: list[str] | None = None,
    timeout: float = 90.0,
    options: dict | None = None,
    think: bool = False,
) -> ChatResult:
    chosen = model or DEFAULT_MODEL
    outgoing = [dict(message) for message in messages]
    if images:
        for message in reversed(outgoing):
            if message.get("role") == "user":
                message["images"] = list(images)
                break
    body: dict = {"model": chosen, "stream": False, "messages": outgoing}
    if tools:
        body["tools"] = tools
    body["options"] = {"num_ctx": CONTEXT_TOKENS, **(options or {})}
    if chosen not in _no_thinking:
        body["think"] = think
    started = time.perf_counter()
    try:
        async with egress.client(timeout=timeout) as client:
            response = await client.post(f"{OLLAMA_URL}/api/chat", json=body)
            if response.status_code == 400 and "think" in body and "thinking" in response.text.lower():
                _no_thinking.add(chosen)
                del body["think"]
                response = await client.post(f"{OLLAMA_URL}/api/chat", json=body)
            if response.status_code == 500 and any(marker in response.text.lower() for marker in PARSE_ERRORS):
                raise MalformedToolCall(response.text[:300])
            response.raise_for_status()
            data = response.json()
        message = data["message"]
        text = message.get("content") or ""
        if not isinstance(text, str):
            raise TypeError("content is not text")
    except MalformedToolCall:
        raise
    except (httpx.HTTPError, egress.EgressBlocked, KeyError, TypeError, ValueError) as exc:
        raise ModelUnavailable(str(exc) or type(exc).__name__) from exc
    return ChatResult(
        text=text,
        tool_calls=normalise_tool_calls(message.get("tool_calls")),
        eval_tokens=int(data.get("eval_count") or 0),
        seconds=time.perf_counter() - started,
        model=chosen,
        prompt_tokens=int(data.get("prompt_eval_count") or 0),
    )
