"""Pure projections over a session event log.

A projection is a synchronous fold from committed events to a read model. The
registry deliberately recomputes snapshots for Phase 1; the interface leaves
room for a cached/checkpointed implementation later.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from .events import SessionEvent, derive_messages
from .session import Session, SessionHeader


class Projection(Protocol):
    key: str

    def init(self, header: SessionHeader) -> Any: ...

    def apply(self, state: Any, event: SessionEvent) -> Any: ...

    def view(self, state: Any) -> Any: ...


@dataclass(frozen=True)
class TranscriptProjection:
    """A replayable transcript view."""

    key: str = "transcript"

    def init(self, header: SessionHeader) -> dict[str, Any]:
        return {"surface": []}

    def apply(self, state: dict[str, Any], event: SessionEvent) -> dict[str, Any]:
        if event.surface_op is None:
            return state
        surface = list(state.get("surface", []))
        if event.surface_op == "replace":
            shadowed = set(event.source_event_seqs)
            surface = [item for item in surface if int(item["seq"]) not in shadowed]
        surface.append(event.to_record())
        return {"surface": surface}

    def view(self, state: dict[str, Any]) -> dict[str, Any]:
        events = [SessionEvent.from_record(item) for item in state.get("surface", [])]
        return {"messages": derive_messages(events)}


@dataclass(frozen=True)
class SessionListProjection:
    """The sidebar/list row for one session."""

    key: str = "sessionList"

    def init(self, header: SessionHeader) -> dict[str, Any]:
        return {
            "id": header.id,
            "book_id": header.book_id,
            "title": header.title or "新对话",
            "message_count": 0,
            "answered_count": 0,
            "active_turn_id": "",
            "status": "idle",
            "updated_at": header.created_at,
        }

    def apply(self, state: dict[str, Any], event: SessionEvent) -> dict[str, Any]:
        next_state = dict(state)
        next_state["updated_at"] = event.time
        if event.type == "turn/start":
            next_state["active_turn_id"] = str(event.data.get("turn_id", ""))
            next_state["status"] = "running"
        elif event.type == "user/message":
            if str(next_state.get("title") or "") in ("", "新对话"):
                content = str(event.data.get("content", "")).strip()
                if content:
                    next_state["title"] = " ".join(content.split())[:28]
            next_state["message_count"] = int(next_state.get("message_count", 0)) + 1
        elif event.type == "assistant/message":
            next_state["answered_count"] = int(next_state.get("answered_count", 0)) + 1
            next_state["message_count"] = int(next_state.get("message_count", 0)) + 1
        elif event.type == "turn/end":
            next_state["active_turn_id"] = ""
            reason = event.data.get("reason") or {}
            next_state["status"] = str(reason.get("kind", "completed"))
        return next_state

    def view(self, state: dict[str, Any]) -> dict[str, Any]:
        return dict(state)


@dataclass(frozen=True)
class ActiveTurnProjection:
    """The currently running turn, or None when the session is idle."""

    key: str = "activeTurn"

    def init(self, header: SessionHeader) -> dict[str, Any] | None:
        return None

    def apply(
        self,
        state: dict[str, Any] | None,
        event: SessionEvent,
    ) -> dict[str, Any] | None:
        return _fold_turn(state, event, clear_on_end=True)

    def view(self, state: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if state is None else dict(state)


@dataclass(frozen=True)
class LatestTurnProjection:
    """The last turn snapshot, including its final status and partial text."""

    key: str = "latestTurn"

    def init(self, header: SessionHeader) -> dict[str, Any] | None:
        return None

    def apply(
        self,
        state: dict[str, Any] | None,
        event: SessionEvent,
    ) -> dict[str, Any] | None:
        return _fold_turn(state, event, clear_on_end=False)

    def view(self, state: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if state is None else dict(state)


def _fold_turn(
    state: dict[str, Any] | None,
    event: SessionEvent,
    *,
    clear_on_end: bool,
) -> dict[str, Any] | None:
    if event.type == "turn/start":
        return {
            "turn_id": str(event.data.get("turn_id", "")),
            "question": str(event.data.get("question", "")),
            "status": "running",
            "status_text": "在翻书",
            "text": "",
            "reasoning": "",
            "last_event_seq": event.seq,
            "started_at": event.time,
        }
    if state is None:
        return None
    next_state = dict(state)
    next_state["last_event_seq"] = event.seq
    if event.type == "user/message":
        if not next_state.get("question"):
            next_state["question"] = str(event.data.get("content", ""))
    elif event.type == "assistant/message":
        next_state["text"] = str(event.data.get("content", ""))
        next_state["status"] = str(event.data.get("status", "ok"))
        if "reasoning" in event.data:
            next_state["reasoning"] = str(event.data["reasoning"])
    elif event.type == "turn/end":
        reason = event.data.get("reason") or {}
        next_state["status"] = str(reason.get("kind", "completed"))
        if clear_on_end:
            return None
    return next_state


class ProjectionRegistry:
    """Drive registered projections over a session log."""

    def __init__(self, projections: list[Projection] | None = None):
        self.projections = list(projections or [])

    def register(self, projection: Projection) -> None:
        if any(item.key == projection.key for item in self.projections):
            raise ValueError(f"projection already registered: {projection.key}")
        self.projections.append(projection)

    def snapshot(self, session: Session) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for projection in self.projections:
            state = projection.init(session.header)
            for event in session.events:
                state = projection.apply(state, event)
            values[projection.key] = projection.view(state)
        return values

    def session_view(self, session: Session) -> dict[str, Any]:
        return {
            "session": session.header.to_record(),
            "seq": session.seq,
            "projections": self.snapshot(session),
        }


def default_registry() -> ProjectionRegistry:
    return ProjectionRegistry(
        [
            TranscriptProjection(),
            SessionListProjection(),
            ActiveTurnProjection(),
            LatestTurnProjection(),
        ]
    )


__all__ = [
    "ActiveTurnProjection",
    "LatestTurnProjection",
    "Projection",
    "ProjectionRegistry",
    "SessionListProjection",
    "TranscriptProjection",
    "default_registry",
]
