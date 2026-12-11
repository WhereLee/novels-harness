"""Host-side session service: projection snapshots, patches, and repair pages."""

from __future__ import annotations

import threading
from typing import Any, Callable

from ..projection.registry import ProjectionRegistry, default_registry
from ..session.session import Session
from .contract import (
    patch_entries,
    projection_entries,
    snapshot_contract,
)

Authorizer = Callable[[str, str, str], bool]


class ServiceError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class HarnessSessionService:
    """Read model owner. One instance owns one process's sessions."""

    def __init__(
        self,
        registry: ProjectionRegistry | None = None,
        authorizer: Authorizer | None = None,
    ) -> None:
        self.registry = registry or default_registry()
        self.authorizer = authorizer
        self._sessions: dict[str, Session] = {}
        self._generation = 0
        self._lock = threading.RLock()

    def register(self, session: Session) -> None:
        with self._lock:
            self._sessions[session.id] = session

    def unregister(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def session(self, session_id: str) -> Session:
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None:
            raise ServiceError("NOT_FOUND", f"unknown session: {session_id}")
        return session

    def authorize(self, principal: str, session_id: str, action: str) -> bool:
        if self.authorizer is None:
            return principal == "owner"
        return bool(
            self.authorizer(principal, f"session:{session_id}", action)
        )

    def next_generation(self) -> int:
        with self._lock:
            self._generation += 1
            return self._generation

    def _views(self, session: Session) -> tuple[int, dict[str, Any]]:
        with session.lock:
            seq = session.seq
            views = self.registry.snapshot(session)
        return seq, views

    def snapshot(self, session_id: str) -> dict[str, Any]:
        session = self.session(session_id)
        seq, views = self._views(session)
        return snapshot_contract(
            session_id=session.id,
            seq=seq,
            header=session.header.to_record(),
            registry=self.registry,
            views=views,
        )

    def patches(
        self,
        session_id: str,
        previous: dict[str, dict[str, Any]],
        keys: tuple[str, ...] | None = None,
    ) -> tuple[int, list[dict[str, Any]]]:
        session = self.session(session_id)
        seq, views = self._views(session)
        return seq, patch_entries(
            self.registry, views, previous, keys=keys
        )

    def read_page(
        self,
        session_id: str,
        after_seq: int,
        keys: tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        if after_seq < 0:
            raise ServiceError("PROTOCOL_ERROR", "after_seq must be non-negative")
        session = self.session(session_id)
        seq, views = self._views(session)
        if after_seq > seq:
            raise ServiceError(
                "STALE_CURSOR",
                f"after_seq {after_seq} is ahead of session seq {seq}",
            )
        entries = projection_entries(self.registry, views)
        if keys is not None:
            entries = {
                key: entry for key, entry in entries.items() if key in keys
            }
        return {
            "type": "item",
            "seq": seq,
            "patches": list(entries.values()),
            "repair": True,
        }

    def session_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._sessions)

    def session_list(self) -> dict[str, Any]:
        with self._lock:
            sessions = list(self._sessions.values())
        return {
            "sessions": [
                {"id": session.id, "seq": session.seq}
                for session in sessions
            ],
        }


__all__ = ["Authorizer", "HarnessSessionService", "ServiceError"]
