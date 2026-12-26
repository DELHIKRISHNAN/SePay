"""A fake Ollama. Tests give it a script of answers, so no model is needed.

It replaces only the network layer, so the real client code is still tested.
"""
import json

import httpx


def say(text: str) -> dict:
    return {"message": {"role": "assistant", "content": text}}


def call(name: str, arguments: object) -> dict:
    function = {"name": name, "arguments": arguments}
    return {"message": {"content": "", "tool_calls": [{"function": function}]}}


class MockOllama:
    def __init__(self):
        self.script: list = []
        self.requests: list[dict] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        step = self.script.pop(0) if self.script else say("Done.")
        if isinstance(step, Exception):
            raise step
        if isinstance(step, httpx.Response):
            return step
        return httpx.Response(200, json=step)

    def tools_offered(self, index: int) -> set[str]:
        return {t["function"]["name"] for t in self.requests[index]["tools"]}

    def tool_results(self) -> str:
        """Everything the tools told the model."""
        last = self.requests[-1]["messages"]
        return "\n".join(m["content"] for m in last if m["role"] == "tool")
