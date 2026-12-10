"""Append-only Session and interruption repair."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable

from .events import (
    SURFACE_EVENT_TYPES,
    SessionEvent,
    derive_messages,
    json_value,
    now_ms,
)

SESSION_FORMAT_VERSION = 1
AppendSink = Callable[[SessionEvent], None]


@dataclass(frozen=True)
class SessionHeader:
    """Non-replayable storage metadata for one session."""

    id: str
    created_at: int
    version: int = SESSION_FORMAT_VERSION
    book_id: str = ""
    title: str = ""
    parent_session: str | None = None
    is_seeded: bool = False
    origin: str | None = None
    delegation_depth: int = 0
    agent_preset: str = ""

    def to_record(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "id": self.id,
            "created_at": self.created_at,
            "book_id": self.book_id,
            "title": self.title,
            "parent_session": self.parent_session,
            "is_seeded": self.is_seeded,
            "origin": self.origin,
            "delegation_depth": self.delegation_depth,
            "agent_preset": self.agent_preset,
        }

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "SessionHeader":
        if not isinstance(record, dict):
            raise TypeError("session header must be an object")
        return cls(
            id=str(record["id"]),
            created_at=int(record["created_at"]),
            version=int(record.get("version", SESSION_FORMAT_VERSION)),
            book_id=str(record.get("book_id", "")),
            title=str(record.get("title", "")),
            parent_session=(
                str(record["parent_session"])
                if record.get("parent_session") is not None
                else None
            ),
            is_seeded=bool(record.get("is_seeded", False)),
            origin=(
                str(record["origin"])
                if record.get("origin") is not None
                else None
            ),
            delegation_depth=int(record.get("delegation_depth", 0)),
            agent_preset=str(record.get("agent_preset", "")),
        )


class Session:
    """An event-sourced session.

    The object owns the ordered log and the surface derivation. A persistence
    layer can attach a sink; the sink only observes accepted events.
    """

    def __init__(
        self,
        header: SessionHeader,
        events: Iterable[SessionEvent] = (),
        *,
        inherited_event_count: int = 0,
        sink: AppendSink | None = None,
    ):
        self.header = header
        self.inherited_event_count = inherited_event_count
        self._events: list[SessionEvent] = []
        self._sink = sink
        for event in events:
            self._events.append(event)
        self._assert_contiguous()

    def _assert_contiguous(self) -> None:
        for index, event in enumerate(self._events):
            if event.seq != index:
                raise ValueError(
                    f"session event seq must be contiguous from 0: "
                    f"expected {index}, got {event.seq}"
                )

    @property
    def id(self) -> str:
        return self.header.id

    @property
    def seq(self) -> int:
        return len(self._events)

    @property
    def events(self) -> tuple[SessionEvent, ...]:
        return tuple(self._events)

    @property
    def first_live_seq(self) -> int:
        return self.inherited_event_count

    def events_after(self, seq: int) -> list[SessionEvent]:
        return list(self._events[max(0, seq) :])

    def event_at(self, seq: int) -> SessionEvent | None:
        if 0 <= seq < len(self._events):
            return self._events[seq]
        return None

    def append(
        self,
        event_type: str,
        data: dict[str, Any] | None = None,
        *,
        surface_op: str | None = None,
        source_event_seqs: Iterable[int] = (),
        time: int | None = None,
    ) -> SessionEvent:
        """Append one event and notify the sink after acceptance."""

        event = SessionEvent(
            seq=len(self._events),
            time=now_ms() if time is None else int(time),
            type=event_type,
            data=json_value(data or {}),
            surface_op=surface_op,
            source_event_seqs=tuple(int(item) for item in source_event_seqs),
        )
        self._events.append(event)
        if self._sink is not None:
            try:
                self._sink(event)
            except Exception:
                self._events.pop()
                raise
        return event

    def append_surface(
        self,
        event_type: str,
        data: dict[str, Any] | None = None,
        *,
        op: str = "append",
        source_event_seqs: Iterable[int] = (),
        time: int | None = None,
    ) -> SessionEvent:
        if event_type not in SURFACE_EVENT_TYPES:
            raise ValueError(f"{event_type} is not a surface event")
        return self.append(
            event_type,
            data,
            surface_op=op,
            source_event_seqs=source_event_seqs,
            time=time,
        )

    def derive_messages(self) -> list[dict[str, Any]]:
        return derive_messages(self._events)

    def surface_events(self) -> list[SessionEvent]:
        return [event for event in self._events if event.surface_op is not None]

    def compact(
        self,
        *,
        summary: str,
        start_seq: int,
        end_seq: int,
        summary_data: dict[str, Any] | None = None,
    ) -> SessionEvent:
        """Replace a balanced surface span with one summary user message.

        The raw events stay in the log. The replacement cites the exact source
        sequence numbers so replay/fold consumers can shadow only that range.
        """

        if start_seq < 0 or end_seq < start_seq:
            raise ValueError("invalid compaction range")
        source = [
            event.seq
            for event in self._events
            if start_seq <= event.seq <= end_seq
            and event.surface_op is not None
        ]
        if not source:
            raise ValueError("compaction range contains no surface events")
        data = {
            "content": summary.strip(),
            "source": {"kind": "compaction", "start_seq": start_seq, "end_seq": end_seq},
            "summary": json_value(summary_data or {}),
        }
        return self.append_surface(
            "user/message",
            data,
            op="replace",
            source_event_seqs=source,
        )

    def to_records(self) -> list[dict[str, Any]]:
        return [event.to_record() for event in self._events]


def _pending_tool_calls(events: Iterable[SessionEvent]) -> list[dict[str, Any]]:
    """Collect assistant tool calls whose result was not committed."""

    pending: dict[str, dict[str, Any]] = {}
    for event in events:
        if event.type == "assistant/message":
            for call in event.data.get("tool_calls", []) or []:
                if isinstance(call, dict) and call.get("id"):
                    pending[str(call["id"])] = {
                        "call_id": str(call["id"]),
                        "name": str(call.get("name", "")),
                        "turn": event.data.get("turn"),
                        "step": event.data.get("step"),
                    }
        elif event.type == "tool/result":
            pending.pop(str(event.data.get("call_id", "")), None)
        elif event.type in {"turn/end"}:
            pending.clear()
    return list(pending.values())


def repair_open_tail(
    events: Iterable[SessionEvent],
    *,
    cause: str = "interrupted",
) -> list[tuple[str, dict[str, Any]]]:
    """Return synthetic closers for a crash-orphaned turn.

    The return value is a list of ``(type, data)`` pairs suitable for
    ``Session.append`` in order. Balanced logs return an empty list.
    """

    event_list = list(events)
    open_turn: int | None = None
    open_step: int | None = None
    for event in event_list:
        if event.type == "turn/start":
            open_turn = int(event.data.get("turn", 0))
            open_step = None
        elif event.type == "turn/end":
            open_turn = None
            open_step = None
        elif event.type == "step/start":
            open_step = int(event.data.get("step", 0))
        elif event.type == "step/end":
            open_step = None
    if open_turn is None:
        return []

    closers: list[dict[str, Any]] = []
    for call in _pending_tool_calls(event_list):
        closers.append(
            (
                "tool/result",
                {
                    "call_id": call["call_id"],
                    "content": (
                        "The tool call was interrupted and no result was "
                        "durably recorded. Its outcome is unknown; retry only "
                        "if the operation is read-only or idempotent."
                    ),
                    "is_error": True,
                    "error": {
                        "name": "ToolOutcomeUnknownError",
                        "code": "TOOL_OUTCOME_UNKNOWN",
                    },
                },
            )
        )
    if open_step is not None:
        closers.append(("step/end", {"turn": open_turn, "step": open_step}))
    closers.append(
        (
            "turn/end",
            {"turn": open_turn, "reason": {"kind": cause}},
        )
    )
    return closers


__all__ = [
    "SESSION_FORMAT_VERSION",
    "Session",
    "SessionHeader",
    "repair_open_tail",
]
