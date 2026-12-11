"""Agent loop errors."""

from __future__ import annotations

from .types import AgentCancelCause


class AgentError(Exception):
    """Base class for agent driver failures."""


class AgentCancelled(AgentError):
    """The driver stopped because its abort token was cancelled."""

    def __init__(self, cause: AgentCancelCause):
        super().__init__(f"agent cancelled: {cause.kind}")
        self.cause = cause


class AgentDisposed(AgentError):
    """The agent handle was disposed and can no longer accept work."""


class AgentBudgetExceeded(AgentError):
    """A named turn budget was exhausted."""


__all__ = [
    "AgentBudgetExceeded",
    "AgentCancelled",
    "AgentDisposed",
    "AgentError",
]
