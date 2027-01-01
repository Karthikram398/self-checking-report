"""Client for a model served on this machine through an OpenAI-compatible API.

llama.cpp, LM Studio and similar servers all accept this request. Standard library only.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass


MODEL_URL = os.environ.get("REPORT_MODEL_URL", "http://127.0.0.1:8001/v1")
MODEL_NAME = os.environ.get("REPORT_MODEL", "local")

_THINK = re.compile(r"<think>.*?</think>\s*", re.DOTALL)
_STRAY_CLOSE = re.compile(r"^\s*</think>\s*", re.DOTALL)


def strip_reasoning(text: str) -> str:
    """Remove <think>...</think> blocks.

    Reasoning models can write these before the answer. They must not reach the reader or
    the JSON parser. A stray closing tag from a cut-off block is removed too.
    """
    text = _THINK.sub("", text)
    text = _STRAY_CLOSE.sub("", text)
    return text.strip()


class ModelError(RuntimeError):
    pass


@dataclass
class Completion:
    text: str
    latency_s: float
    prompt_tokens: int
    completion_tokens: int
    finish_reason: str

    @property
    def truncated(self) -> bool:
        return self.finish_reason == "length"


_PASSTHROUGH = ("reasoning_effort", "thinking_budget_tokens", "chat_template_kwargs",
                "top_p", "top_k", "repeat_penalty", "stop")


def complete(
    system: str,
    user: str,
    *,
    temperature: float = 0.6,
    max_tokens: int = 4096,
    timeout: int = 300,
    base_url: str | None = None,
    model: str | None = None,
    **extra,
) -> Completion:
    """One chat completion against the local server.

    Reasoning-control fields (reasoning_effort, thinking_budget_tokens,
    chat_template_kwargs) are passed straight through to the server.
    """
    payload = {
        "model": model or MODEL_NAME,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    for key in _PASSTHROUGH:
        if key in extra and extra[key] is not None:
            payload[key] = extra[key]
    url = (base_url or MODEL_URL).rstrip("/") + "/chat/completions"
    started = time.monotonic()
    try:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read())
    except json.JSONDecodeError as exc:
        raise ModelError(f"the server at {url} did not reply with JSON") from exc
    except TimeoutError as exc:
        raise ModelError(f"no reply from {url} within {timeout} seconds") from exc
    except urllib.error.HTTPError as exc:
        raise ModelError(f"the server at {url} said {exc.code}. Is REPORT_MODEL set to a model it has? "
                         f"It was asked for {payload['model']!r}") from exc
    except (OSError, ValueError, http.client.HTTPException) as exc:  # includes URLError and a dropped connection
        raise ModelError(
            f"local model unreachable at {url}: {exc}. "
            "Start your local server, or set REPORT_MODEL_URL."
        ) from exc
    elapsed = time.monotonic() - started

    try:
        choice = body["choices"][0]
        content = str(choice["message"]["content"] or "")
    except (KeyError, IndexError, TypeError) as exc:
        raise ModelError(f"malformed response: {body}") from exc
    usage = body.get("usage") or {}
    return Completion(
        text=strip_reasoning(content),
        latency_s=elapsed,
        prompt_tokens=usage.get("prompt_tokens", 0),
        completion_tokens=usage.get("completion_tokens", 0),
        finish_reason=choice.get("finish_reason", "stop"),
    )


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def complete_json(system: str, user: str, **kwargs) -> tuple[dict, Completion]:
    """Chat completion whose body must parse as a JSON object.

    Small local models slip on formatting more often than large cloud models, so accept
    a fenced block or an embedded object rather than failing on formatting alone. The
    caller still validates the parsed shape.
    """
    completion = complete(system, user, **kwargs)
    text = completion.text
    match = _FENCE.search(text)
    if match:
        text = match.group(1)
    text = text.strip()
    if not text.startswith("{"):
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ModelError(f"no JSON object in response: {completion.text[:200]!r}")
        text = text[start : end + 1]
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ModelError(f"invalid JSON: {exc}; got {completion.text[:200]!r}") from exc
    if not isinstance(parsed, dict):
        raise ModelError(f"expected a JSON object, got {type(parsed).__name__}")
    return parsed, completion
