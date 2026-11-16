"""One call to the local model, with tool calls normalised."""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Callable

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


def _is_parse_error(text: str) -> bool:
    return any(marker in text.lower() for marker in PARSE_ERRORS)


async def _whole(client: httpx.AsyncClient, body: dict) -> dict:
    """One request, one JSON reply."""
    response = await client.post(f"{OLLAMA_URL}/api/chat", json=body)
    if response.status_code == 400 and "think" in body and "thinking" in response.text.lower():
        _no_thinking.add(body["model"])
        del body["think"]
        response = await client.post(f"{OLLAMA_URL}/api/chat", json=body)
    if response.status_code == 500 and _is_parse_error(response.text):
        raise MalformedToolCall(response.text[:300])
    response.raise_for_status()
    data = response.json()
    message = data["message"]
    if not isinstance(message.get("content") or "", str):
        raise TypeError("content is not text")
    return data


async def _streamed(client: httpx.AsyncClient, body: dict, on_text: Callable[[str], None]) -> dict:
    """One request, the reply arriving in fragments. Returns the same shape as _whole."""
    for attempt in range(2):
        async with client.stream("POST", f"{OLLAMA_URL}/api/chat", json=body) as response:
            if response.status_code != 200:
                detail = (await response.aread()).decode(errors="replace")
                if response.status_code == 400 and "think" in body and "thinking" in detail.lower() and attempt == 0:
                    _no_thinking.add(body["model"])
                    del body["think"]
                    continue
                if response.status_code == 500 and _is_parse_error(detail):
                    raise MalformedToolCall(detail[:300])
                raise httpx.HTTPStatusError(f"model server returned {response.status_code}", request=response.request, response=response)
            text: list[str] = []
            calls: list = []
            last: dict = {}
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    if _is_parse_error(str(chunk["error"])):
                        raise MalformedToolCall(str(chunk["error"])[:300])
                    raise ValueError(str(chunk["error"]))
                message = chunk.get("message") or {}
                piece = message.get("content") or ""
                if not isinstance(piece, str):
                    raise TypeError("content is not text")
                if piece:
                    text.append(piece)
                    on_text(piece)
                if message.get("tool_calls"):
                    calls.extend(message["tool_calls"])
                last = chunk
            if not last:
                raise ValueError("the model server sent nothing")
            return {**last, "message": {"content": "".join(text), "tool_calls": calls}}
    raise ValueError("the model server refused the request")


async def chat(
    messages: list[dict],
    *,
    model: str | None = None,
    tools: list[dict] | None = None,
    images: list[str] | None = None,
    timeout: float = 90.0,
    options: dict | None = None,
    think: bool = False,
    on_text: Callable[[str], None] | None = None,
) -> ChatResult:
    chosen = model or DEFAULT_MODEL
    outgoing = [dict(message) for message in messages]
    if images:
        for message in reversed(outgoing):
            if message.get("role") == "user":
                message["images"] = list(images)
                break
    body: dict = {"model": chosen, "stream": on_text is not None, "messages": outgoing}
    if tools:
        body["tools"] = tools
    body["options"] = {"num_ctx": CONTEXT_TOKENS, **(options or {})}
    if chosen not in _no_thinking:
        body["think"] = think
    started = time.perf_counter()
    try:
        async with egress.client(timeout=timeout) as client:
            data = await (_streamed(client, body, on_text) if on_text is not None else _whole(client, body))
        message = data["message"]
        text = message.get("content") or ""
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
