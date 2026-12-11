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
    _generation: int = 0

    @property
    def nodes(self) -> tuple[int, ...]:
        return tuple(self._nodes)

    @property
    def generation(self) -> int:
        """Number of ``replace`` operations applied to this surface."""

        return self._generation

    def apply(self, event: SessionEvent) -> None:
        if event.surface_op is None:
            return
        if event.surface_op.op == "append":
            self._nodes.append(event.seq)
            return
        start = event.surface_op.start_seq
        end = event.surface_op.end_seq
        if start is None or end is None:
            raise SessionValidationError("replace requires a surface range")
        current = set(self._nodes)
        if start not in current or end not in current:
            raise SessionValidationError(
                "replace range endpoints must exist on the current surface"
            )
        shadowed = [seq for seq in self._nodes if start <= seq <= end]
        if not shadowed:
            raise SessionValidationError("replace range contains no surface nodes")
        missing_sources = set(shadowed) - set(event.source_event_seqs)
        if missing_sources:
            raise SessionValidationError(
                "replace source_event_seqs must include every shadowed node: "
                + ", ".join(str(seq) for seq in sorted(missing_sources))
            )
        if any(seq >= event.seq for seq in event.source_event_seqs):
            raise SessionValidationError(
                "replace source_event_seqs must refer to earlier events"
            )
        position = next(
            index for index, seq in enumerate(self._nodes) if start <= seq <= end
        )
        self._nodes = [seq for seq in self._nodes if not (start <= seq <= end)]
        self._nodes.insert(position, event.seq)
        self._generation += 1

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
