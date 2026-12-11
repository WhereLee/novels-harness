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


class AgentStepRecoveryError(AgentError):
    """A step failed and its synthetic recovery results could not be recorded."""

    def __init__(self, step_error: BaseException, recovery_error: BaseException):
        super().__init__(
            f"step failed ({step_error}); "
            f"pending tool results could not be recorded ({recovery_error})"
        )
        self.step_error = step_error
        self.recovery_error = recovery_error


__all__ = [
    "AgentBudgetExceeded",
    "AgentCancelled",
    "AgentDisposed",
    "AgentError",
    "AgentStepRecoveryError",
]
