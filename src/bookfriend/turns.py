from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TurnEvent:
    seq: int
    kind: str
    data: Any


class TurnRuntime:
    """In-memory event log for one resumable turn.

    The worker writes here; SSE readers attach/detach independently.  A client
    disconnect must not cancel the work or lose events.
    """

    TERMINAL = frozenset({"done", "cancelled", "error"})

    def __init__(self, turn_id: str, session_id: str, question: str):
        self.turn_id = turn_id
        self.session_id = session_id
        self.question = question
        self.created = time.monotonic()
        self.finished_at: float | None = None
        self.status = "running"
        self.cancel_event = threading.Event()
        self.done_event = threading.Event()
        self._condition = threading.Condition()
        self._events: list[TurnEvent] = []
        self._closed = False

    def publish(self, kind: str, data: Any) -> int:
        with self._condition:
            if self._closed:
                return self._events[-1].seq if self._events else 0
            seq = len(self._events) + 1
            self._events.append(TurnEvent(seq, kind, data))
            if kind in self.TERMINAL:
                self._closed = True
                self.status = kind
                self.finished_at = time.monotonic()
                self.done_event.set()
            self._condition.notify_all()
            return seq

    def events_after(self, seq: int) -> list[TurnEvent]:
        with self._condition:
            return list(self._events[max(0, seq) :])

    def wait_after(self, seq: int, timeout: float) -> list[TurnEvent]:
        with self._condition:
            if len(self._events) <= seq and not self._closed:
                self._condition.wait(timeout)
            return list(self._events[max(0, seq) :])

    @property
    def closed(self) -> bool:
        with self._condition:
            return self._closed

    @property
    def terminal_event(self) -> TurnEvent | None:
        with self._condition:
            for event in reversed(self._events):
                if event.kind in self.TERMINAL:
                    return event
        return None

    def snapshot(self) -> dict[str, Any]:
        """Fold the live event log into the draft a fresh client can render."""

        with self._condition:
            text: list[str] = []
            narration: list[str] = []
            reasoning: list[str] = []
            process: list[dict[str, Any]] = []
            status_text = ""
            lifecycle = "running"
            for event in self._events:
                if event.kind == "delta":
                    text.append(str(event.data.get("text", "")))
                elif event.kind == "narration_commit":
                    part = "".join(text).strip()
                    if part:
                        narration.append(part)
                    text = []
                elif event.kind == "delta_reset":
                    text = []
                elif event.kind == "status":
                    status_text = str(event.data.get("message", ""))
                elif event.kind == "reasoning":
                    reasoning.append(str(event.data.get("text", "")))
                elif event.kind == "process":
                    step = event.data.get("step")
                    if isinstance(step, dict):
                        index = next(
                            (
                                i
                                for i, item in enumerate(process)
                                if item.get("id") == step.get("id")
                            ),
                            -1,
                        )
                        if index < 0:
                            process.append(dict(step))
                        else:
                            process[index] = dict(step)
                elif event.kind in self.TERMINAL:
                    lifecycle = event.kind
            finished = self.finished_at or time.monotonic()
            return {
                "status": lifecycle,
                "status_text": status_text or "在翻书",
                "text": "".join(text),
                "narration": "\n\n".join(narration),
                "reasoning": "".join(reasoning),
                "process": process,
                "last_event_seq": self._events[-1].seq if self._events else 0,
                "elapsed_ms": max(0, int((finished - self.created) * 1000)),
            }
