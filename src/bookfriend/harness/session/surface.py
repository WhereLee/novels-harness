"""The ordered surface over a session event log."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping

from .events import derive_event_message, is_append_surface_event
from .types import SessionEvent, SessionValidationError


@dataclass
class SessionSurface:
    """Ordered message-producing nodes.

    The raw log remains the source of truth. ``replace`` removes shadowed nodes
    from this ordered view only; the events stay in the log.
    """

    _nodes: list[int] = field(default_factory=list)

    @property
    def nodes(self) -> tuple[int, ...]:
        return tuple(self._nodes)

    def apply(self, event: SessionEvent) -> None:
        if event.surface_op is None:
            return
        if event.surface_op.op == "append":
            self._nodes.append(event.seq)
            return
        source = set(event.surface_op.source_event_seqs)
        current = set(self._nodes)
        missing = source - current
        if missing:
            raise SessionValidationError(
                "replace references nodes outside the current surface: "
                + ", ".join(str(seq) for seq in sorted(missing))
            )
        self._nodes = [seq for seq in self._nodes if seq not in source]
        self._nodes.append(event.seq)

    def apply_all(self, events: Iterable[SessionEvent]) -> None:
        for event in events:
            self.apply(event)

    def append_origin_nodes(self, events: Mapping[int, SessionEvent]) -> tuple[int, ...]:
        return tuple(
            seq
            for seq in self._nodes
            if seq in events and is_append_surface_event(events[seq])
        )

    def derive_messages(
        self,
        events: Mapping[int, SessionEvent],
    ) -> list[dict]:
        messages: list[dict] = []
        for seq in self._nodes:
            event = events.get(seq)
            if event is None:
                raise SessionValidationError(
                    f"surface references missing event seq {seq}"
                )
            message = derive_event_message(event)
            if message is not None:
                messages.append(message)
        return messages


__all__ = ["SessionSurface"]
