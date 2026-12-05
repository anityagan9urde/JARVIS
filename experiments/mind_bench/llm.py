"""One local model, timed. Every call's wall time is charged to the mind that made it."""
from __future__ import annotations

import json
import time
import urllib.request

URL = "http://127.0.0.1:11434/api/chat"


class LLM:
    def __init__(self, model: str = "gemma4:12b"):
        self.model = model
        self.calls = 0
        self.seconds = 0.0

    def ask(self, system: str, prompt: str, schema: dict, num_predict: int = 160) -> dict:
        body = {
            "model": self.model, "stream": False, "think": False, "keep_alive": "30m", "format": schema,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "options": {"temperature": 0.3, "num_predict": num_predict, "num_ctx": 4096},
        }
        started = time.perf_counter()
        try:
            request = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
            reply = json.load(urllib.request.urlopen(request, timeout=120))
            answer = json.loads(reply["message"]["content"])
        except Exception as exc:  # a broken answer is a quiet mind, not a crash
            answer = {"error": str(exc)[:80]}
        self.calls += 1
        self.seconds += time.perf_counter() - started
        return answer if isinstance(answer, dict) else {}


def obj(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props)}


def enum(*values) -> dict:
    return {"type": "string", "enum": list(values)}


STR = {"type": "string"}
NUM = {"type": "number"}
BOOL = {"type": "boolean"}
