"""Client-side projection stream state machine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class StreamProtocolError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ProjectionStream:
    """Applies mux frames with generation, accept, repair, and seq ordering."""

    stream_id: str
    generation: int = 0
    state: str = "idle"
    last_seq: int = 0
    applied: dict[str, Any] = field(default_factory=dict)
    pending_snapshot: dict[str, Any] | None = None
    pending_generation: int = 0
    gap_after: int | None = None

    def _check_stream(self, frame: dict[str, Any]) -> None:
        if frame.get("streamId") != self.stream_id:
            raise StreamProtocolError(
                "PROTOCOL_ERROR", "frame belongs to another stream"
            )

    def open(self, frame: dict[str, Any]) -> None:
        self._check_stream(frame)
        generation = int(frame["generation"])
        if generation < self.generation:
            raise StreamProtocolError(
                "STALE_GENERATION", "open generation is older than current"
            )
        if generation == self.generation and self.state in {
            "awaiting_accept",
            "live",
            "gap",
        }:
            raise StreamProtocolError(
                "PROTOCOL_ERROR", "duplicate open for the current generation"
            )
        self.pending_snapshot = frame["snapshot"]
        self.pending_generation = generation
        self.gap_after = None
        self.state = "awaiting_accept"

    def accept(self, frame: dict[str, Any]) -> None:
        self._check_stream(frame)
        if self.state != "awaiting_accept" or self.pending_snapshot is None:
            raise StreamProtocolError(
                "PROTOCOL_ERROR", "accept without a pending baseline"
            )
        generation = int(frame["generation"])
        if generation != self.pending_generation:
            raise StreamProtocolError(
                "PROTOCOL_ERROR", "accept generation does not match baseline"
            )
        snapshot = self.pending_snapshot
        seq = int(snapshot["seq"])
        if int(frame["seq"]) != seq:
            raise StreamProtocolError(
                "PROTOCOL_ERROR", "accept seq does not match baseline seq"
            )
        self.applied = {
            key: entry["value"]
            for key, entry in snapshot["projections"].items()
        }
        self.generation = generation
        self.last_seq = seq
        self.pending_snapshot = None
        self.pending_generation = 0
        self.state = "live"

    def item(self, frame: dict[str, Any]) -> str:
        self._check_stream(frame)
        generation = int(frame["generation"])
        known_generation = max(self.generation, self.pending_generation)
        if generation < known_generation:
            return "stale_generation"
        if generation > known_generation:
            raise StreamProtocolError(
                "PROTOCOL_ERROR", "item arrived before its baseline"
            )
        if self.state == "awaiting_accept":
            raise StreamProtocolError(
                "PROTOCOL_ERROR", "item arrived before baseline accept"
            )
        if self.state == "gap":
            raise StreamProtocolError(
                "SEQ_GAP", "stream must be repaired before applying items"
            )
        if self.state in {"ended", "error"}:
            raise StreamProtocolError(
                "PROTOCOL_ERROR", "stream is already closed"
            )
        seq = int(frame["seq"])
        if seq <= self.last_seq:
            return "stale"
        if seq > self.last_seq + 1:
            self.state = "gap"
            self.gap_after = self.last_seq
            return f"repair:{self.last_seq}"
        self._apply(frame["patches"])
        self.last_seq = seq
        return "applied"

    def repair(self, frame: dict[str, Any]) -> None:
        self._check_stream(frame)
        if int(frame["generation"]) != self.generation:
            raise StreamProtocolError(
                "STALE_GENERATION", "repair page generation mismatch"
            )
        seq = int(frame["seq"])
        if seq < self.last_seq:
            raise StreamProtocolError(
                "STALE_CURSOR", "repair page is older than applied state"
            )
        self._apply(frame["patches"])
        self.last_seq = seq
        self.gap_after = None
        self.state = "live"

    def end(self, frame: dict[str, Any]) -> None:
        self._check_stream(frame)
        if int(frame["generation"]) < self.generation:
            return
        self.state = "ended"

    def error(self, frame: dict[str, Any]) -> None:
        self._check_stream(frame)
        if int(frame.get("generation") or 0) < self.generation:
            return
        self.state = "error"
        raise StreamProtocolError(
            frame["error"]["code"], frame["error"]["message"]
        )

    def _apply(self, patches: list[dict[str, Any]]) -> None:
        allowed = {
            "transcript",
            "sessionList",
            "activeTurn",
            "latestTurn",
            "pendingAsk",
        }
        for patch in patches:
            key = patch.get("key")
            if not isinstance(key, str) or key not in allowed:
                raise StreamProtocolError(
                    "PROTOCOL_ERROR", "patch key is outside the contract"
                )
            if "value" not in patch:
                raise StreamProtocolError(
                    "PROTOCOL_ERROR", "patch is missing its value"
                )
            self.applied[key] = patch["value"]


__all__ = ["ProjectionStream", "StreamProtocolError"]
