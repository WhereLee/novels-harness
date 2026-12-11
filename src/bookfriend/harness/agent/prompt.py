"""Prompt assembly seam owned by V1-05; V1-04 only calls it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

from ..llm.types import ToolSchema
from ..session.session import Session


@dataclass(frozen=True)
class PromptAssembly:
    """System messages admitted before a step's model request."""

    system_messages: tuple[dict, ...] = ()


class PromptAssembler(Protocol):
    def assemble(
        self,
        *,
        session: Session,
        turn: int,
        step: int,
        tools: Sequence[ToolSchema],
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


__all__ = ["PromptAssembler", "PromptAssembly", "StaticSystemPrompt"]
