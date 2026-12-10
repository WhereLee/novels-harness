"""Shadow-write a completed legacy turn into the harness event log.

Phase 2 keeps the existing agent loop and SSE path as the source of truth. The
shadow log is an independent, read-only-by-humans event stream used to compare
derived transcripts before switching the API.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from ..agent import QuestionResult
from .events import now_ms
from .session import Session, SessionHeader
from .store import JsonlSessionStore, load_session


def _turn_reason(status: str, error: str) -> dict[str, Any]:
    if status == "cancelled":
        return {"kind": "aborted", "reason": {"kind": "user"}}
    if status in {"error", "failed"}:
        return {
            "kind": "error",
            "error": {"message": error or "turn failed", "code": "UNKNOWN"},
        }
    if status == "interrupted":
        return {"kind": "interrupted"}
    return {"kind": "completed"}


class ShadowTurn:
    """One turn appended to a parallel harness JSONL."""

    def __init__(
        self,
        path: Path,
        *,
        session_id: str,
        book_id: str,
        title: str,
        turn_id: str,
        question: str,
        corpus_fingerprint: str = "",
    ):
        self.path = Path(path)
        if self.path.is_file():
            self.session = load_session(self.path)
        else:
            self.session = JsonlSessionStore.create(
                self.path,
                SessionHeader(
                    id=session_id,
                    created_at=now_ms(),
                    book_id=book_id,
                    title=title,
                ),
            )
        self.turn = sum(
            1 for event in self.session.events if event.type == "turn/start"
        )
        self.turn_id = turn_id
        self.corpus_fingerprint = corpus_fingerprint
        self._finished = False
        self._lock = threading.RLock()
        self.session.append(
            "turn/start",
            {"turn": self.turn, "turn_id": turn_id, "question": question},
        )
        self.session.append_surface(
            "user/message",
            {
                "content": question,
                "source": {"kind": "user"},
                "turn_id": turn_id,
            },
        )

    def attempt(
        self,
        *,
        text: str,
        reasoning: str,
        process: list[dict[str, Any]],
        status_text: str,
        elapsed_ms: int,
        last_event_seq: int,
    ) -> None:
        """Persist a live draft without adding it to the surface transcript."""

        with self._lock:
            if self._finished:
                return
            self.session.append(
                "assistant/attempt",
                {
                    "turn_id": self.turn_id,
                    "text": text,
                    "reasoning": reasoning,
                    "process": process,
                    "status_text": status_text,
                    "elapsed_ms": int(elapsed_ms),
                    "last_event_seq": int(last_event_seq),
                },
            )

    def finish(self, result: QuestionResult) -> None:
        with self._lock:
            if self._finished:
                return
            self._finished = True
            self._finish_locked(result)

    def _finish_locked(self, result: QuestionResult) -> None:
        answer = str(result.answer or "")
        if not answer and isinstance(result.ask, dict):
            answer = str(result.ask.get("question") or "")
        data: dict[str, Any] = {
            "content": answer,
            "status": result.status,
            "turn_id": self.turn_id,
            "elapsed_ms": int(result.elapsed_ms or 0),
        }
        for key in (
            "usage",
            "citations",
            "tool_trace",
            "process",
            "reasoning",
            "timings",
            "protocol",
            "ask",
        ):
            value = getattr(result, key, None)
            if value:
                data[key] = value
        data["observed_spans"] = int(result.observed_spans or 0)
        if result.error:
            data["error"] = str(result.error)
        if self.corpus_fingerprint:
            data["corpus_fingerprint"] = self.corpus_fingerprint
        if result.status == "cancelled":
            data["interrupted"] = True
        self.session.append_surface("assistant/message", data)
        self.session.append(
            "turn/end",
            {
                "turn": self.turn,
                "turn_id": self.turn_id,
                "reason": _turn_reason(result.status, result.error),
            },
        )
        store = JsonlSessionStore(self.path)
        store.flush()


def shadow_path(sessions_dir: Path, session_id: str) -> Path:
    return Path(sessions_dir) / f"{session_id}.harness.jsonl"


def diff_legacy_messages(
    legacy_messages: list[dict[str, Any]],
    shadow_session: Session,
) -> dict[str, Any]:
    """Compare the legacy transcript with the shadow transcript.

    Only user/assistant text is compared. System prompts, tool results, and
    source metadata are intentionally excluded: Phase 3 will compare those
    through projections, not by treating them as chat messages.
    """

    legacy = [
        {"role": str(message.get("role")), "content": str(message.get("content", ""))}
        for message in legacy_messages
        if message.get("role") in {"user", "assistant"}
    ]
    shadow = [
        {"role": str(message.get("role")), "content": str(message.get("content", ""))}
        for message in shadow_session.derive_messages()
        if message.get("role") in {"user", "assistant"}
    ]
    mismatches: list[str] = []
    if len(legacy) != len(shadow):
        mismatches.append(f"message count: legacy={len(legacy)} shadow={len(shadow)}")
    for index, (left, right) in enumerate(zip(legacy, shadow, strict=False)):
        if left["role"] != right["role"]:
            mismatches.append(f"message {index} role: {left['role']} != {right['role']}")
        if left["content"].strip() != right["content"].strip():
            mismatches.append(
                f"message {index} content differs: "
                f"{left['content'][:60]!r} != {right['content'][:60]!r}"
            )
    return {
        "ok": not mismatches,
        "legacy_messages": len(legacy),
        "shadow_messages": len(shadow),
        "mismatches": mismatches,
    }


__all__ = ["ShadowTurn", "diff_legacy_messages", "shadow_path"]
