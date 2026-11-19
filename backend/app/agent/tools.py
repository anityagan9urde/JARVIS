"""Typed tools, a registry, and argument validation with repair.

Small models often send almost-right arguments: "3" for 3, "LEFT" for left,
an extra key. validate() fixes what is safe to fix and reports the rest as
messages the model can act on.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

TIERS = ("read", "act", "review", "client")
NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
TRUE = {"true", "yes", "on", "1"}
FALSE = {"false", "no", "off", "0"}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    tier: str
    handler: Callable[..., Awaitable[Any]] | None = None
    show_in_interface: bool = False   # also hand the call to the interface, as a client tool would

    def __post_init__(self):
        if not NAME.match(self.name):
            raise ValueError(f"Invalid tool name: {self.name!r}")
        if self.tier not in TIERS:
            raise ValueError(f"Invalid tier for {self.name}: {self.tier!r}")
        if not isinstance(self.parameters, dict) or self.parameters.get("type") != "object":
            raise ValueError(f"Parameters for {self.name} must be an object schema")

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


class Registry:
    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def add(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def schemas(self, tiers: set[str] | None = None, names: set[str] | None = None) -> list[dict]:
        return [
            self._tools[name].schema()
            for name in self.names()
            if (tiers is None or self._tools[name].tier in tiers) and (names is None or name in names)
        ]


class _Bad(Exception):
    pass


def _coerce(value, spec: dict):
    kind = spec.get("type")
    if kind == "string":
        if isinstance(value, bool):
            text = "true" if value else "false"
        elif isinstance(value, (str, int, float)):
            text = str(value)
        else:
            raise _Bad("must be text")
        options = spec.get("enum")
        if options:
            wanted = text.strip().lower()
            for option in options:
                if str(option).lower() == wanted:
                    return option
            raise _Bad("must be one of: " + ", ".join(str(option) for option in options))
        return text
    if kind == "integer":
        if isinstance(value, bool):
            raise _Bad("must be a whole number")
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str):
            try:
                number = float(value.strip())
            except ValueError:
                raise _Bad("must be a whole number") from None
            if number.is_integer():
                return int(number)
        raise _Bad("must be a whole number")
    if kind == "number":
        if isinstance(value, bool):
            raise _Bad("must be a number")
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, str):
            try:
                return float(value.strip())
            except ValueError:
                raise _Bad("must be a number") from None
        raise _Bad("must be a number")
    if kind == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in TRUE | FALSE:
            return value.strip().lower() in TRUE
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        raise _Bad("must be true or false")
    if kind == "array":
        items = value if isinstance(value, list) else [value]
        return [_coerce(item, spec.get("items") or {}) for item in items]
    if kind == "object":
        if not isinstance(value, dict):
            raise _Bad("must be an object")
        return value
    return value


def validate(tool: Tool, arguments) -> tuple[dict, list[str]]:
    """Return cleaned arguments and a list of problems the model should fix."""
    if not isinstance(arguments, dict):
        return {}, ["Arguments must be a JSON object."]
    properties = tool.parameters.get("properties") or {}
    clean: dict = {}
    errors: list[str] = []
    for key, spec in properties.items():
        if key not in arguments or arguments[key] is None:
            continue
        try:
            value = _coerce(arguments[key], spec)
        except _Bad as problem:
            errors.append(f"Argument '{key}' {problem}.")
            continue
        clean[key] = value
    for key in tool.parameters.get("required") or []:
        value = clean.get(key)
        if key not in clean or (isinstance(value, str) and not value.strip()):
            if not any(f"'{key}'" in message for message in errors):
                errors.append(f"Argument '{key}' is required.")
            clean.pop(key, None)
    return clean, errors
