"""Prompt assembly seam owned by V1-05; V1-04/V1-05 only call it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol, Sequence

from ..llm.types import ToolSchema
from ..session.session import Session


@dataclass(frozen=True)
class SystemUpdate:
    """One admission decision.

    ``system_messages`` are ready event payloads carrying ``turn``/``step``
    and ``message``. When ``replace_seq`` is set the caller replaces that
    single current system head instead of appending.
    """

    system_messages: tuple[dict, ...] = ()
    replace_seq: int | None = None


@dataclass(frozen=True)
class PromptAssembly:
    """System messages and runtime contexts admitted before a step.

    ``system_updates`` re-evaluates admission for an attempt; retries may only
    rebuild when a compaction invalidated the head.
    """

    system_messages: tuple[dict, ...] = ()
    contexts: tuple[tuple[str, str], ...] = ()
    sections: tuple[dict, ...] = ()
    tools: tuple[ToolSchema, ...] = ()
    complete: bool = False
    system_updates: Callable[[bool], SystemUpdate] | None = field(
        default=None, compare=False
    )


class PromptAssembler(Protocol):
    def assemble(
        self,
        *,
        session: Session,
        turn: int,
        step: int,
        tools: Sequence[ToolSchema],
        known_names: Sequence[str] | None = None,
    ) -> PromptAssembly: ...


@dataclass(frozen=True)
class StaticSystemPrompt:
    """V1-04 stand-in: one static system message, admitted when it changes."""

    text: str = ""

    def assemble(
        self,
        *,
        session: Session,
        turn: int,
        step: int,
        tools: Sequence[ToolSchema],
        known_names: Sequence[str] | None = None,
    ) -> PromptAssembly:
        if not self.text:
            return PromptAssembly()
        return PromptAssembly(
            (
                {
                    "role": "system",
                    "content": [{"type": "text", "text": self.text}],
                },
            )
        )


__all__ = [
    "PromptAssembler",
    "PromptAssembly",
    "StaticSystemPrompt",
    "SystemUpdate",
]
