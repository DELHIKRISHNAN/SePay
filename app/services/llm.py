"""Small client for the local Ollama server."""
from dataclasses import dataclass, field

import httpx

from app.config import settings


class LLMError(Exception):
    """The model could not answer. The message is safe to show to the user."""


@dataclass
class ToolCall:
    name: str
    arguments: object  # chosen by the model, so it can be anything


@dataclass
class Reply:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


def make_client() -> httpx.Client:
    timeout = httpx.Timeout(settings.ollama_timeout_seconds, connect=5)
    # trust_env=False: never send chat text through a proxy.
    return httpx.Client(timeout=timeout, trust_env=False)


def chat(messages: list[dict], tools: list[dict]) -> Reply:
    body = {
        "model": settings.ollama_model,
        "messages": messages,
        "tools": tools,
        "stream": False,
        "options": {"temperature": 0.3, "num_ctx": 4096, "num_predict": 400},
    }
    try:
        with make_client() as client:
            response = client.post(f"{settings.ollama_url}/api/chat", json=body)
    except httpx.TimeoutException:
        raise LLMError("The assistant took too long to answer. Try again.") from None
    except httpx.HTTPError:
        raise LLMError("The assistant is offline. Start Ollama and try again.") from None

    if response.status_code == 404:
        raise LLMError(f"Model missing. Run: ollama pull {settings.ollama_model}")
    if response.status_code != 200:
        raise LLMError("The assistant had a problem. Try again.")
    return _parse(response)


def _parse(response: httpx.Response) -> Reply:
    """Read the answer without trusting its shape."""
    try:
        message = response.json()["message"]
        content = message.get("content") or ""
        calls = [
            ToolCall(str(call["function"]["name"]), call["function"].get("arguments"))
            for call in message.get("tool_calls") or []
        ]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise LLMError("The assistant gave an unreadable answer. Try again.") from None
    if not isinstance(content, str):
        raise LLMError("The assistant gave an unreadable answer. Try again.")
    return Reply(content.replace("\x00", "").strip(), calls)
