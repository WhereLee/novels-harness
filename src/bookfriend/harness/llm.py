"""LLM adapter seam for the Phase 2 agent loop.

The existing `novel_harness.llm` clients remain the concrete transport. This
module defines the shape the loop needs: a request envelope, typed stream
chunks, and a replaceable adapter. A legacy adapter can be added without
changing the loop.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Protocol

from .tools import ToolCall


@dataclass(frozen=True)
class GenerateRequest:
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]] = field(default_factory=list)
    system: str = ""
    max_tokens: int | None = None
    temperature: float = 0.2
    cancel_check: Callable[[], bool] | None = None


@dataclass(frozen=True)
class StreamChunk:
    """One typed stream item.

    ``text`` appends assistant text. ``tool_call`` carries one completed call.
    ``finish`` is terminal; ``error`` is a terminal failure.
    """

    type: str
    text: str = ""
    tool_call: ToolCall | None = None
    usage: dict[str, Any] | None = None
    finish_reason: str = ""
    error: str = ""


class LlmAdapter(Protocol):
    def stream(self, request: GenerateRequest) -> Iterable[StreamChunk]: ...


class LlmRuntime:
    """One registered adapter; swapping providers is a constructor change."""

    def __init__(self, adapter: LlmAdapter):
        self.adapter = adapter

    def stream(self, request: GenerateRequest) -> Iterable[StreamChunk]:
        yield from self.adapter.stream(request)


class LegacyChatAdapter:
    """Wrap the existing `novel_harness.llm` clients behind the adapter seam.

    The legacy client remains responsible for provider protocol, retry, circuit
    breaking, and tool-call parsing. This adapter normalizes its response into
    harness chunks. It collects text deltas and replays them after the call;
    the old SSE path remains the live-streaming path until Phase 3.
    """

    def __init__(self, client: Any):
        self.client = client

    def stream(self, request: GenerateRequest) -> Iterable[StreamChunk]:
        messages = _legacy_messages(request.messages, request.system)
        text_parts: list[str] = []

        def on_delta(text: str) -> None:
            if text:
                text_parts.append(text)

        try:
            response = self.client.chat(
                messages=messages,
                tools=request.tools or None,
                max_tokens=request.max_tokens,
                temperature=request.temperature,
                on_delta=on_delta if hasattr(self.client, "chat") else None,
                cancel_check=request.cancel_check,
            )
        except Exception as exc:  # noqa: BLE001 - normalized to a stream terminal
            yield StreamChunk(type="error", error=f"{type(exc).__name__}: {exc}")
            return

        if text_parts:
            for part in text_parts:
                yield StreamChunk(type="text", text=part)
        elif getattr(response, "content", ""):
            yield StreamChunk(type="text", text=str(response.content))

        for call in getattr(response, "tool_calls", []) or []:
            arguments = getattr(call, "arguments", "{}")
            try:
                parsed = json.loads(arguments) if isinstance(arguments, str) else arguments
            except json.JSONDecodeError:
                parsed = {}
            if not isinstance(parsed, dict):
                parsed = {}
            yield StreamChunk(
                type="tool_call",
                tool_call=ToolCall(
                    id=str(getattr(call, "id", "")),
                    name=str(getattr(call, "name", "")),
                    arguments=parsed,
                ),
            )

        usage = getattr(response, "usage", None)
        if isinstance(usage, dict) and usage:
            yield StreamChunk(type="usage", usage=dict(usage))
        yield StreamChunk(
            type="finish",
            finish_reason=str(getattr(response, "finish_reason", "") or "stop"),
        )


def _legacy_messages(
    messages: list[dict[str, Any]],
    system: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if system.strip():
        out.append({"role": "system", "content": system})
    for message in messages:
        role = str(message.get("role", "user"))
        if role == "developer":
            # The legacy clients accept user/system/tool/assistant. Developer
            # messages are folded into system context for now.
            out.append({"role": "system", "content": str(message.get("content", ""))})
            continue
        item: dict[str, Any] = {
            "role": role,
            "content": str(message.get("content", "")),
        }
        if message.get("tool_call_id"):
            item["tool_call_id"] = str(message["tool_call_id"])
        if message.get("tool_calls"):
            item["tool_calls"] = [
                {
                    "id": str(call.get("id", "")),
                    "type": "function",
                    "function": {
                        "name": str(call.get("name", "")),
                        "arguments": json.dumps(
                            call.get("arguments", {}),
                            ensure_ascii=False,
                        ),
                    },
                }
                for call in message["tool_calls"]
                if isinstance(call, dict)
            ]
        out.append(item)
    return out


__all__ = [
    "GenerateRequest",
    "LegacyChatAdapter",
    "LlmAdapter",
    "LlmRuntime",
    "StreamChunk",
]
