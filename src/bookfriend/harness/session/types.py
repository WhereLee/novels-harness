"""Core session types for the harness V1 session kernel.

This module deliberately owns only the durable vocabulary: storage headers,
event envelopes, surface operations, and typed errors. Higher layers (agent
loop, tools, API) build on these types and must not add fields by guesswork.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SESSION_FORMAT_VERSION = 1


class FrozenDict(dict):
    """A JSON-shaped dict that rejects mutation after construction."""

    def _immutable(self, *args: object, **kwargs: object) -> None:
        raise TypeError("session event data is immutable")

    __setitem__ = _immutable
    __delitem__ = _immutable
    clear = _immutable
    pop = _immutable
    popitem = _immutable
    setdefault = _immutable
    update = _immutable


class FrozenList(list):
    """A JSON-shaped list that rejects mutation after construction."""

    def _immutable(self, *args: object, **kwargs: object) -> None:
        raise TypeError("session event data is immutable")

    __setitem__ = _immutable
    __delitem__ = _immutable
    append = _immutable
    clear = _immutable
    extend = _immutable
    insert = _immutable
    pop = _immutable
    remove = _immutable
    reverse = _immutable
    sort = _immutable
    __iadd__ = _immutable
    __imul__ = _immutable


def freeze_json(value: Any) -> Any:
    """Recursively freeze dict/list JSON values without changing JSON shape."""

    if isinstance(value, FrozenDict | FrozenList):
        return value
    if isinstance(value, dict):
        frozen: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("JSON object keys must be strings")
            frozen[key] = freeze_json(item)
        return FrozenDict(frozen)
    if isinstance(value, (list, tuple)):
        return FrozenList(freeze_json(item) for item in value)
    return value

# Event vocabulary understood by this build. The persistence reader refuses an
# unknown event unless the envelope marks it ``ignorable``. New event types must
# be added here together with validation and tests.
KNOWN_SESSION_EVENT_TYPES = frozenset(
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
        "request/header",
        "request/context",
        "session/end-seed",
        # Project extension: a generic agent-to-user clarification request.
        "ask/request",
        "ask/resolved",
    }
)

SURFACE_EVENT_TYPES = frozenset(
    {
        "system/message",
        "developer/message",
        "user/message",
        "assistant/message",
        "tool/result",
    }
)

TURN_END_KINDS = frozenset(
    {"completed", "aborted", "blocked", "error", "max-tokens", "interrupted", "forked"}
)

SURFACE_OPS = frozenset({"append", "replace"})


class SessionError(Exception):
    """Base class for harness session errors."""


class SessionValidationError(SessionError, ValueError):
    """The caller supplied an invalid session value."""


class UnknownSessionEventTypeError(SessionValidationError):
    """A required event type is not understood by this build."""


class CorruptSessionError(SessionError):
    """A stored session cannot be interpreted as a valid committed prefix."""


class UnsupportedSessionVersionError(CorruptSessionError):
    """The stored header uses a format version this build does not support."""


class SessionNotFoundError(SessionError, FileNotFoundError):
    """No stored session exists for the requested id."""


class SessionAlreadyExistsError(SessionError, FileExistsError):
    """A session with the requested id already exists."""


class SessionAlreadyOwnedError(SessionError):
    """Another write handle currently owns the session."""


class SessionReadOnlyError(SessionError):
    """A read handle was asked to mutate the session."""


class SessionClosedError(SessionError):
    """A handle was used after close."""


@dataclass(frozen=True)
class SurfaceOp:
    """How one surface event joins or replaces the ordered surface."""

    op: str
    source_event_seqs: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.op not in SURFACE_OPS:
            raise SessionValidationError(f"unsupported surface op: {self.op!r}")
        if self.op == "replace" and not self.source_event_seqs:
            raise SessionValidationError("replace requires source_event_seqs")
        if any(seq < 0 for seq in self.source_event_seqs):
            raise SessionValidationError("source_event_seqs must be non-negative")
        if len(set(self.source_event_seqs)) != len(self.source_event_seqs):
            raise SessionValidationError("source_event_seqs must be unique")

    def to_record(self) -> dict[str, Any]:
        record: dict[str, Any] = {"op": self.op}
        if self.source_event_seqs:
            record["sourceEventSeqs"] = list(self.source_event_seqs)
        return record

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "SurfaceOp":
        if not isinstance(record, dict):
            raise SessionValidationError("surfaceOp must be an object")
        source = record.get("sourceEventSeqs") or ()
        if not isinstance(source, list | tuple):
            raise SessionValidationError("sourceEventSeqs must be an array")
        return cls(
            op=str(record.get("op", "")),
            source_event_seqs=tuple(int(item) for item in source),
        )


@dataclass(frozen=True)
class SessionHeader:
    """Immutable storage metadata, kept outside the replayable event log."""

    id: str
    created_at: int
    version: int = SESSION_FORMAT_VERSION
    cwd: str | None = None
    parent_session: str | None = None
    is_seeded: bool = False
    origin: str | None = None
    delegation_depth: int = 0
    agent_preset: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id:
            raise SessionValidationError("session id must not be empty")
        if self.created_at < 0:
            raise SessionValidationError("created_at must be non-negative")
        if self.version != SESSION_FORMAT_VERSION:
            raise UnsupportedSessionVersionError(
                f"unsupported session version: {self.version}"
            )
        if self.origin not in (None, "subagent", "side"):
            raise SessionValidationError(f"unsupported origin: {self.origin!r}")
        if self.delegation_depth < 0:
            raise SessionValidationError("delegation_depth must be non-negative")
        if not isinstance(self.metadata, dict):
            raise SessionValidationError("header metadata must be an object")
        object.__setattr__(self, "metadata", freeze_json(self.metadata))

    def to_record(self) -> dict[str, Any]:
        record: dict[str, Any] = {
            "version": self.version,
            "id": self.id,
            "createdAt": self.created_at,
            "isSeeded": self.is_seeded,
            "delegationDepth": self.delegation_depth,
            "agentPreset": self.agent_preset,
            "metadata": self.metadata,
        }
        if self.cwd is not None:
            record["cwd"] = self.cwd
        if self.parent_session is not None:
            record["parentSession"] = self.parent_session
        if self.origin is not None:
            record["origin"] = self.origin
        return record

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "SessionHeader":
        if not isinstance(record, dict):
            raise SessionValidationError("session header must be an object")
        origin = record.get("origin")
        return cls(
            id=str(record["id"]),
            created_at=int(record["createdAt"]),
            version=int(record.get("version", SESSION_FORMAT_VERSION)),
            cwd=str(record["cwd"]) if record.get("cwd") is not None else None,
            parent_session=(
                str(record["parentSession"])
                if record.get("parentSession") is not None
                else None
            ),
            is_seeded=bool(record.get("isSeeded", False)),
            origin=str(origin) if origin is not None else None,
            delegation_depth=int(record.get("delegationDepth", 0)),
            agent_preset=str(record.get("agentPreset", "")),
            metadata=dict(record.get("metadata") or {}),
        )


@dataclass(frozen=True)
class SessionEvent:
    """One immutable committed entry in the append-only session log."""

    seq: int
    time: int
    type: str
    data: dict[str, Any]
    surface_op: SurfaceOp | None = None
    ignorable: bool = False

    def __post_init__(self) -> None:
        if self.seq < 0:
            raise SessionValidationError("seq must be non-negative")
        if self.time < 0:
            raise SessionValidationError("time must be non-negative")
        if not self.type:
            raise SessionValidationError("event type must not be empty")
        if self.type in SURFACE_EVENT_TYPES and self.surface_op is None:
            raise SessionValidationError(
                f"{self.type} requires a surface operation"
            )
        if self.type not in SURFACE_EVENT_TYPES and self.surface_op is not None:
            raise SessionValidationError(
                f"{self.type} must not carry a surface operation"
            )
        if not isinstance(self.data, dict):
            raise SessionValidationError("event data must be an object")
        object.__setattr__(self, "data", freeze_json(self.data))

    def to_record(self) -> dict[str, Any]:
        record: dict[str, Any] = {
            "seq": self.seq,
            "time": self.time,
            "type": self.type,
            "data": self.data,
        }
        if self.surface_op is not None:
            record["surfaceOp"] = self.surface_op.to_record()
        if self.ignorable:
            record["ignorable"] = True
        return record

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "SessionEvent":
        if not isinstance(record, dict):
            raise SessionValidationError("session event must be an object")
        surface = record.get("surfaceOp")
        return cls(
            seq=int(record["seq"]),
            time=int(record["time"]),
            type=str(record["type"]),
            data=dict(record.get("data") or {}),
            surface_op=SurfaceOp.from_record(surface)
            if surface is not None
            else None,
            ignorable=bool(record.get("ignorable", False)),
        )


@dataclass(frozen=True)
class EventInput:
    """A caller-supplied event before seq/time assignment."""

    type: str
    data: dict[str, Any]
    surface_op: SurfaceOp | None = None
    ignorable: bool = False
    time: int | None = None


@dataclass(frozen=True)
class SessionStat:
    """Lightweight listing/stat view over one stored session."""

    id: str
    header: SessionHeader
    event_count: int
    updated_at: int

    def to_record(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "header": self.header.to_record(),
            "eventCount": self.event_count,
            "updatedAt": self.updated_at,
        }


__all__ = [
    "FrozenDict",
    "FrozenList",
    "KNOWN_SESSION_EVENT_TYPES",
    "SESSION_FORMAT_VERSION",
    "SURFACE_EVENT_TYPES",
    "SURFACE_OPS",
    "TURN_END_KINDS",
    "CorruptSessionError",
    "EventInput",
    "freeze_json",
    "SessionAlreadyExistsError",
    "SessionAlreadyOwnedError",
    "SessionClosedError",
    "SessionError",
    "SessionEvent",
    "SessionHeader",
    "SessionNotFoundError",
    "SessionReadOnlyError",
    "SessionStat",
    "SessionValidationError",
    "SurfaceOp",
    "UnknownSessionEventTypeError",
    "UnsupportedSessionVersionError",
]
