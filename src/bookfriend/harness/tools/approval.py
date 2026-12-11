"""Approval seam for dangerous tool calls."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Mapping, Protocol

from ..llm.cancel import CancelToken

ApprovalOutcome = Literal[
    "allow_once",
    "rejected",
    "cancelled",
    "unavailable",
]


@dataclass(frozen=True)
class ApprovalRequest:
    tool_name: str
    call_id: str
    arguments: Mapping[str, Any]
    reason: str | None = None
    cancel: CancelToken | None = None


@dataclass(frozen=True)
class PreToolDecision:
    kind: Literal["allow", "deny", "ask", "cancel"]
    reason: str | None = None
    code: str | None = None

    def __post_init__(self) -> None:
        if type(self.kind) is not str or self.kind not in {
            "allow",
            "deny",
            "ask",
            "cancel",
        }:
            raise ValueError("unsupported pre-tool decision kind")
        for field in ("reason", "code"):
            value = getattr(self, field)
            if value is not None and type(value) is not str:
                raise TypeError(f"pre-tool decision {field} must be a string")


class ApprovalProvider(Protocol):
    def request(self, request: ApprovalRequest) -> ApprovalOutcome: ...


__all__ = [
    "ApprovalOutcome",
    "ApprovalProvider",
    "ApprovalRequest",
    "PreToolDecision",
]
