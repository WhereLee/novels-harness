"""LLM adapter seam for the Phase 2 agent loop.

The existing `novel_harness.llm` clients remain the concrete transport. This
module defines the shape the loop needs: a request envelope, typed stream
chunks, and a replaceable adapter. A legacy adapter can be added without
changing the loop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Protocol

from .tools import ToolCall


@dataclass(frozen=True)
class GenerateRequest:
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]] = field(default_factory=list)
    system: str = ""
    max_tokens: int | None = None
    temperature: float = 0.2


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


__all__ = [
    "GenerateRequest",
    "LlmAdapter",
    "LlmRuntime",
    "StreamChunk",
]
