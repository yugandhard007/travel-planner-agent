"""A thin LLM interface so the agent is testable without network access.

`OpenAIChat` works with any OpenAI-compatible endpoint (OpenAI, Azure, Groq,
Ollama, vLLM, ...) via TP_LLM_BASE_URL. `ScriptedLLM` replays fixed replies
for tests.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class Reply:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=dict)

    def as_message(self) -> dict:
        msg: dict = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            msg["tool_calls"] = [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)}}
                for tc in self.tool_calls
            ]
        return msg


class LLM(Protocol):
    def complete(self, messages: list[dict], tools: list[dict] | None = None) -> Reply: ...


class OpenAIChat:
    def __init__(self, model: str, base_url: str | None = None, temperature: float | None = None):
        from openai import OpenAI

        self.client = OpenAI(base_url=base_url, api_key=os.getenv("TP_LLM_API_KEY") or os.getenv("OPENAI_API_KEY"))
        self.model = model
        t = os.getenv("TP_LLM_TEMPERATURE")
        # some reasoning models reject `temperature`, so only send it when asked
        self.temperature = temperature if temperature is not None else (float(t) if t else None)

    def complete(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        kwargs: dict = {"model": self.model, "messages": messages}
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        if tools:
            kwargs["tools"] = tools
        r = self.client.chat.completions.create(**kwargs)
        m = r.choices[0].message
        calls = []
        for tc in m.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {"_raw": tc.function.arguments}
            calls.append(ToolCall(tc.id, tc.function.name, args))
        usage = {"prompt_tokens": r.usage.prompt_tokens, "completion_tokens": r.usage.completion_tokens} if r.usage else {}
        return Reply(m.content, calls, usage)


class ScriptedLLM:
    """Returns the queued replies in order; records what it was sent."""

    def __init__(self, replies: list[Reply]):
        self.replies = list(replies)
        self.seen: list[list[dict]] = []

    def complete(self, messages, tools=None) -> Reply:
        self.seen.append(list(messages))
        return self.replies.pop(0) if self.replies else Reply("(no more scripted replies)")
