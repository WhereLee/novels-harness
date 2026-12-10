"""Append-only Session over a typed event log."""

from __future__ import annotations

import time
from typing import Any, Iterable, Protocol, Sequence

from .events import derive_event_message, json_value, validate_event
from .surface import SessionSurface
from .types import (
    SURFACE_EVENT_TYPES,
    EventInput,
    SessionClosedError,
    SessionEvent,
    SessionHeader,
    SessionReadOnlyError,
    SessionValidationError,
    SurfaceOp,
)


class SessionSink(Protocol):
    """Persistence side of a Session, if one is attached."""

    def append(self, events: Sequence[SessionEvent]) -> None: ...

    def flush(self) -> None: ...

    def close(self) -> None: ...


def now_ms() -> int:
    return int(time.time() * 1000)


class Session:
    """An event-sourced session.

    ``append`` validates the complete batch, writes it through the optional
    sink, and only then commits it to memory. This local JSONL implementation
    chooses a transactional append instead of DSH's asynchronous best-effort
    observer; durability still belongs to ``flush``.
    """

    def __init__(
        self,
        header: SessionHeader,
        events: Iterable[SessionEvent] = (),
        *,
        inherited_event_count: int = 0,
        sink: SessionSink | None = None,
        read_only: bool = False,
    ):
        if inherited_event_count < 0:
            raise SessionValidationError("inherited_event_count must be non-negative")
        self.header = header
        self.inherited_event_count = inherited_event_count
        self._events: list[SessionEvent] = []
        self._surface = SessionSurface()
        self._sink = sink
        self._read_only = read_only
        self._closed = False
        for event in events:
            if event.seq != len(self._events):
                raise SessionValidationError(
                    f"session events must be contiguous: expected {len(self._events)}, got {event.seq}"
                )
            validate_event(event)
            self._events.append(event)
            self._surface.apply(event)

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
    def surface_nodes(self) -> tuple[int, ...]:
        return self._surface.nodes

    @property
    def read_only(self) -> bool:
        return self._read_only

    @property
    def closed(self) -> bool:
        return self._closed

    def _assert_open(self) -> None:
        if self._closed:
            raise SessionClosedError(f"session {self.id!r} is closed")

    def _assert_writable(self) -> None:
        self._assert_open()
        if self._read_only:
            raise SessionReadOnlyError(f"session {self.id!r} is read-only")

    def event_at(self, seq: int) -> SessionEvent | None:
        if 0 <= seq < len(self._events):
            return self._events[seq]
        return None

    def read_events(
        self,
        offset: int = 0,
        length: int | None = None,
    ) -> list[SessionEvent]:
        if offset < 0:
            raise SessionValidationError("offset must be non-negative")
        end = len(self._events) if length is None else offset + max(0, length)
        return self._events[offset:end]

    def _event_map(self) -> dict[int, SessionEvent]:
        return {event.seq: event for event in self._events}

    def derive_messages(self) -> list[dict[str, Any]]:
        """Model-visible history: the surface after replace shadowing."""

        self._assert_open()
        return self._surface.derive_messages(self._event_map())

    def derive_event_message(self, event: SessionEvent) -> dict[str, Any] | None:
        return derive_event_message(event)

    def append(
        self,
        event_type: str,
        data: dict[str, Any],
        *,
        surface_op: SurfaceOp | None = None,
        source_event_seqs: Iterable[int] = (),
        ignorable: bool = False,
        time: int | None = None,
    ) -> SessionEvent:
        """Append one event.

        Surface events default to append; passing source_event_seqs creates a
        replacement. Non-surface events must not pass a surface operation.
        """

        sources = tuple(int(seq) for seq in source_event_seqs)
        if event_type in SURFACE_EVENT_TYPES:
            if surface_op is None:
                op = "replace" if sources else "append"
                surface_op = SurfaceOp(op, sources)
            elif sources and surface_op.op == "append":
                surface_op = SurfaceOp("append", sources)
            elif sources and surface_op.op == "replace" and not surface_op.source_event_seqs:
                surface_op = SurfaceOp("replace", sources)
        elif surface_op is not None or sources:
            raise SessionValidationError(
                f"non-surface event {event_type!r} must not carry surface metadata"
            )
        committed = self.append_events(
            [
                EventInput(
                    type=event_type,
                    data=data,
                    surface_op=surface_op,
                    ignorable=ignorable,
                    time=time,
                )
            ]
        )
        return committed[0]

    def append_events(self, inputs: Sequence[EventInput]) -> list[SessionEvent]:
        """Validate and append a contiguous batch atomically."""

        self._assert_writable()
        if not inputs:
            return []
        stamp = now_ms()
        candidates: list[SessionEvent] = []
        for index, item in enumerate(inputs):
            data = json_value(item.data)
            event = SessionEvent(
                seq=len(self._events) + index,
                time=stamp if item.time is None else int(item.time),
                type=item.type,
                data=data,
                surface_op=item.surface_op,
                ignorable=item.ignorable,
            )
            validate_event(event)
            candidates.append(event)

        probe = SessionSurface(list(self._surface.nodes))
        for event in candidates:
            probe.apply(event)

        if self._sink is not None:
            self._sink.append(candidates)
        self._events.extend(candidates)
        for event in candidates:
            self._surface.apply(event)
        return candidates

    def append_committed(self, events: Sequence[SessionEvent]) -> None:
        """Append already-assigned events through the same sink contract."""

        self._assert_writable()
        if not events:
            return
        for index, event in enumerate(events):
            if event.seq != len(self._events) + index:
                raise SessionValidationError(
                    f"committed batch is not contiguous at {event.seq}"
                )
            validate_event(event)
        if self._sink is not None:
            self._sink.append(events)
        self._events.extend(events)
        for event in events:
            self._surface.apply(event)

    def compact(
        self,
        *,
        message: dict[str, Any],
        start_seq: int,
        end_seq: int,
        event_type: str = "user/message",
    ) -> SessionEvent:
        """Replace a surface range with one message, preserving the raw log."""

        if start_seq < 0 or end_seq < start_seq:
            raise SessionValidationError("invalid compaction range")
        source = [
            seq
            for seq in self._surface.nodes
            if start_seq <= seq <= end_seq
        ]
        if not source:
            raise SessionValidationError("compaction range contains no surface events")
        return self.append(
            event_type,
            message,
            surface_op=SurfaceOp("replace", tuple(source)),
        )

    def flush(self) -> None:
        self._assert_open()
        if self._sink is not None:
            self._sink.flush()

    def close(self) -> None:
        if self._closed:
            return
        try:
            if self._sink is not None:
                self._sink.flush()
                self._sink.close()
        finally:
            self._closed = True

    def __repr__(self) -> str:
        return f"Session(id={self.id!r}, seq={self.seq})"


__all__ = ["Session", "SessionSink", "now_ms"]
