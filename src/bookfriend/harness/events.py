"""Typed session events for the harness-aligned runtime.

This is the first slice of the target architecture described in
``docs/dsh-wiki/``. It deliberately owns only the event vocabulary and the
surface rules; persistence, projections, and the agent loop build on it.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Iterable

SURFACE_EVENT_TYPES = frozenset(
    {
        "system/message",
        "developer/message",
        "user/message",
        "assistant/message",
        "tool/result",
    }
)
SURFACE_OPS = frozenset({"append", "replace"})
TERMINAL_EVENT_TYPES = frozenset({"done", "cancelled", "error"})
KNOWN_EVENT_TYPES = frozenset(
    {
        "turn/start",
        "turn/end",
        "step/start",
        "step/end",
        "user/message",
        "developer/message",
        "system/message",
        "assistant/message",
        "assistant/attempt",
        "tool/call",
        "tool/result",
        "compaction/start",
        "compaction/summary",
        "compaction/end",
        "session/end-seed",
        "legacy/trace",
    }
)


def now_ms() -> int:
    """Return epoch milliseconds with millisecond precision."""

    return int(time.time() * 1000)


def json_value(value: Any) -> Any:
    """Return a detached, losslessly JSON-serializable copy of ``value``.

    The session log is the durable source of truth, so a value that cannot be
    losslessly represented as JSON must fail at the append site rather than
    later during persistence.
    """

    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as exc:
        raise TypeError(f"session event data must be lossless JSON: {exc}") from exc
    return json.loads(encoded)


@dataclass(frozen=True)
class SessionEvent:
    """One immutable entry in an append-only session log."""

    seq: int
    time: int
    type: str
    data: dict[str, Any]
    surface_op: str | None = None
    source_event_seqs: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.seq < 0:
            raise ValueError("seq must be non-negative")
        if self.time < 0:
            raise ValueError("time must be non-negative")
        if not isinstance(self.type, str) or not self.type:
            raise ValueError("event type must be a non-empty string")
        if self.surface_op is not None and self.surface_op not in SURFACE_OPS:
            raise ValueError(f"unsupported surface_op: {self.surface_op!r}")
        if self.type in SURFACE_EVENT_TYPES and self.surface_op is None:
            raise ValueError(f"{self.type} requires a surface_op")
        if self.type not in SURFACE_EVENT_TYPES and self.surface_op is not None:
            raise ValueError(f"{self.type} must not carry a surface_op")
        if self.surface_op == "replace" and not self.source_event_seqs:
            raise ValueError("replace requires source_event_seqs")

    def to_record(self) -> dict[str, Any]:
        record: dict[str, Any] = {
            "seq": self.seq,
            "time": self.time,
            "type": self.type,
            "data": self.data,
        }
        if self.surface_op is not None:
            record["surface_op"] = self.surface_op
        if self.source_event_seqs:
            record["source_event_seqs"] = list(self.source_event_seqs)
        return record

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "SessionEvent":
        if not isinstance(record, dict):
            raise TypeError("session event record must be an object")
        source = record.get("source_event_seqs") or ()
        if not isinstance(source, list | tuple):
            raise TypeError("source_event_seqs must be an array")
        return cls(
            seq=int(record["seq"]),
            time=int(record["time"]),
            type=str(record["type"]),
            data=json_value(record.get("data") or {}),
            surface_op=str(record["surface_op"])
            if record.get("surface_op") is not None
            else None,
            source_event_seqs=tuple(int(item) for item in source),
        )


def event_message(event: SessionEvent) -> dict[str, Any] | None:
    """Project one surface event to a model-visible message."""

    if event.type not in SURFACE_EVENT_TYPES:
        return None
    data = event.data
    content = str(data.get("content", ""))
    if event.type == "user/message":
        return {
            "role": "user",
            "content": content,
            **({"source": data["source"]} if "source" in data else {}),
            **({"turn_id": data["turn_id"]} if "turn_id" in data else {}),
        }
    if event.type == "system/message":
        return {
            "role": "system",
            "content": content,
            **({"source": data["source"]} if "source" in data else {}),
        }
    if event.type == "developer/message":
        return {
            "role": "developer",
            "content": content,
            **({"source": data["source"]} if "source" in data else {}),
        }
    if event.type == "assistant/message":
        message: dict[str, Any] = {"role": "assistant", "content": content}
        for key in ("tool_calls", "status", "usage", "citations", "turn_id"):
            if key in data:
                message[key] = data[key]
        return message
    if event.type == "tool/result":
        message = {
            "role": "tool",
            "content": content,
            "tool_call_id": str(data.get("call_id", "")),
        }
        if data.get("is_error"):
            message["is_error"] = True
        return message
    return None


def derive_messages(events: Iterable[SessionEvent]) -> list[dict[str, Any]]:
    """Derive model history from the ordered surface.

    ``append`` adds a node; ``replace`` first removes every node whose seq is
    listed in ``source_event_seqs``, then adds its own node. Raw log events stay
    untouched, so replay and audit remain possible after compaction.
    """

    nodes: list[tuple[int, dict[str, Any]]] = []
    for event in events:
        if event.surface_op is None:
            continue
        if event.surface_op == "replace":
            shadowed = set(event.source_event_seqs)
            nodes = [node for node in nodes if node[0] not in shadowed]
        message = event_message(event)
        if message is not None:
            nodes.append((event.seq, message))
    return [message for _, message in nodes]


def event_to_dict(event: SessionEvent) -> dict[str, Any]:
    """Compatibility helper for code that prefers plain dictionaries."""

    return event.to_record()


__all__ = [
    "SURFACE_EVENT_TYPES",
    "SURFACE_OPS",
    "KNOWN_EVENT_TYPES",
    "SessionEvent",
    "derive_messages",
    "event_message",
    "event_to_dict",
    "json_value",
    "now_ms",
]
