"""Persistence and write-ownership seams for sessions.

V1-01 defines the interfaces and one local JSONL implementation. Multi-process
leases and alternative backends implement the same contracts later.
"""

from __future__ import annotations

from typing import Literal, Protocol, Sequence

from .session import Session
from .types import SessionEvent, SessionHeader, SessionStat

SessionAccess = Literal["read", "write"]


class SessionLease(Protocol):
    """Held write ownership for one session.

    The current implementation is process-local. A future lease may be backed by
    a kernel file lock or a distributed lock, but callers only depend on
    ``release`` being idempotent and on ownership being lost explicitly.
    """

    @property
    def session_id(self) -> str: ...

    def release(self) -> None: ...


class SessionHandle(Protocol):
    """One open channel onto a stored session."""

    @property
    def session(self) -> Session: ...

    @property
    def access(self) -> SessionAccess: ...

    @property
    def id(self) -> str: ...

    @property
    def header(self) -> SessionHeader: ...

    @property
    def inherited_event_count(self) -> int: ...

    def read(
        self,
        offset: int = 0,
        length: int | None = None,
    ) -> list[SessionEvent]: ...

    def append(self, events: Sequence[SessionEvent]) -> None: ...

    def flush(self) -> None: ...

    def close(self) -> None: ...


class SessionPersistence(Protocol):
    """Durable storage seam for sessions."""

    def create(
        self,
        header: SessionHeader,
        *,
        inherited_event_count: int = 0,
    ) -> SessionHandle: ...

    def open(
        self,
        session_id: str,
        *,
        access: SessionAccess = "read",
    ) -> SessionHandle: ...

    def stat(self, session_id: str) -> SessionStat | None: ...

    def list(self) -> list[SessionStat]: ...


__all__ = [
    "SessionAccess",
    "SessionHandle",
    "SessionLease",
    "SessionPersistence",
]
