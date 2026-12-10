from __future__ import annotations

import json
import os
import statistics
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .agent import QuestionResult
from .context import clamp_calibration


class SessionStore:
    """Append-only turn log; enough to rebuild the conversation and its state."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._records_cache: list[dict[str, Any]] | None = None
        self._records_stamp: tuple[int, int] | None = None
        self._lock = threading.RLock()

    def _stamp(self) -> tuple[int, int] | None:
        try:
            stat = self.path.stat()
        except OSError:
            return None
        return (stat.st_size, stat.st_mtime_ns)

    def _append_record(self, record: dict[str, Any]) -> None:
        with self._lock:
            with self.path.open("a", encoding="utf-8", newline="") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            self._records_cache = None

    def append(
        self,
        result: QuestionResult,
        *,
        state: dict[str, Any] | None = None,
        corpus_fingerprint: str = "",
    ) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "type": "turn",
            "turn_id": result.turn_id,
            "question": result.question,
            "answer": result.answer,
            "status": result.status,
            "elapsed_ms": result.elapsed_ms,
            "usage": result.usage,
            "tool_trace": result.tool_trace,
            "citations": result.citations,
            "observed_spans": result.observed_spans,
            "corpus_fingerprint": corpus_fingerprint,
            "trace": result.trace,
            "state": state or {},
            "ask": result.ask,
            "error": result.error,
            "reasoning": result.reasoning,
            "process": result.process,
            "timings": result.timings,
            "protocol": result.protocol,
        }
        if (
            result.status not in ("cancelled", "error")
            and result.history
            and any(
                event.get("event") == "compaction" for event in result.trace
            )
        ):
            record["history"] = result.history
        self._append_record(record)

    def append_turn_start(
        self,
        turn_id: str,
        question: str,
        *,
        narration: bool = True,
        corpus_fingerprint: str = "",
    ) -> dict[str, Any]:
        """Persist the open turn before generation starts.

        This is the recovery anchor: a reader that arrives after a refresh (or
        after a restart) can see that the turn exists and what was asked. The
        final ``turn`` record closes it.
        """

        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "type": "turn_start",
            "turn_id": turn_id,
            "question": question,
            "narration": bool(narration),
            "corpus_fingerprint": corpus_fingerprint,
        }
        self._append_record(record)
        return record

    def append_turn_snapshot(
        self,
        turn_id: str,
        *,
        status: str,
        status_text: str,
        text: str,
        narration: str,
        reasoning: str,
        process: list[dict[str, Any]],
        last_event_seq: int,
        elapsed_ms: int,
    ) -> dict[str, Any]:
        """Persist a checkpoint of the visible draft.

        Deltas stay in the live runtime; this projects the current reader-visible
        state so a refresh has something to render while it reattaches. The
        final turn remains the authoritative answer.
        """

        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "type": "turn_snapshot",
            "turn_id": turn_id,
            "status": status,
            "status_text": status_text,
            "text": text,
            "narration": narration,
            "reasoning": reasoning,
            "process": process,
            "last_event_seq": last_event_seq,
            "elapsed_ms": elapsed_ms,
        }
        self._append_record(record)
        return record

    def active_turn(self) -> dict[str, Any] | None:
        """Return the newest turn-start without a final turn record."""

        records = self.records()
        closed = {
            str(record.get("turn_id") or "")
            for record in records
            if record.get("type") == "turn"
        }
        starts = [
            record
            for record in records
            if record.get("type") == "turn_start"
            and str(record.get("turn_id") or "") not in closed
        ]
        if not starts:
            return None
        start = starts[-1]
        turn_id = str(start.get("turn_id") or "")
        snapshots = [
            record
            for record in records
            if record.get("type") == "turn_snapshot"
            and str(record.get("turn_id") or "") == turn_id
        ]
        snapshot = snapshots[-1] if snapshots else {}
        return {
            "turn_id": turn_id,
            "question": str(start.get("question", "")),
            "started_at": str(start.get("ts", "")),
            "narration_enabled": bool(start.get("narration", True)),
            "status": str(snapshot.get("status") or "running"),
            "status_text": str(snapshot.get("status_text") or "在翻书"),
            "text": str(snapshot.get("text") or ""),
            "narration": str(snapshot.get("narration") or ""),
            "reasoning": str(snapshot.get("reasoning") or ""),
            "process": snapshot.get("process") or [],
            "last_event_seq": int(snapshot.get("last_event_seq") or 0),
            "elapsed_ms": int(snapshot.get("elapsed_ms") or 0),
        }

    def pending_turn_starts(self) -> list[dict[str, Any]]:
        records = self.records()
        closed = {
            str(record.get("turn_id") or "")
            for record in records
            if record.get("type") == "turn"
        }
        return [
            record
            for record in records
            if record.get("type") == "turn_start"
            and str(record.get("turn_id") or "") not in closed
        ]

    def turn_snapshot(self, turn_id: str) -> dict[str, Any] | None:
        for record in reversed(self.records()):
            if (
                record.get("type") == "turn_snapshot"
                and str(record.get("turn_id") or "") == turn_id
            ):
                return record
        return None

    def append_compaction(self, payload: dict[str, Any]) -> dict[str, Any]:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "type": "compaction",
            "manual": bool(payload.get("manual", True)),
            **payload,
        }
        self._append_record(record)
        return record

    def records(self) -> list[dict[str, Any]]:
        with self._lock:
            stamp = self._stamp()
            if self._records_cache is not None and self._records_stamp == stamp:
                return list(self._records_cache)
            if not self.path.is_file():
                self._records_cache = []
                self._records_stamp = stamp
                return []
            out: list[dict[str, Any]] = []
            try:
                text = self.path.read_text(
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError:
                text = ""
            for line in text.splitlines():
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(record, dict):
                    out.append(record)
            self._records_cache = out
            self._records_stamp = stamp
            return list(out)

    def turns(self) -> list[dict[str, Any]]:
        return [
            record
            for record in self.records()
            if record.get("type") == "turn"
        ]

    def turn_by_id(self, turn_id: str) -> dict[str, Any] | None:
        if not turn_id:
            return None
        for record in self.turns():
            if str(record.get("turn_id") or "") == turn_id:
                return record
        return None

    def messages(
        self,
        limit: int | None = None,
        *,
        corpus_fingerprint: str | None = None,
        fallback_fingerprint: str = "",
    ) -> list[dict[str, Any]]:
        def is_current(record: dict[str, Any]) -> bool:
            if not corpus_fingerprint:
                return True
            turn_fingerprint = str(
                record.get("corpus_fingerprint") or fallback_fingerprint or ""
            )
            return bool(
                turn_fingerprint
                and turn_fingerprint == corpus_fingerprint
            )

        records = self.records()
        out: list[dict[str, Any]] = []
        start = 0
        for index, record in enumerate(records):
            if record.get("type") not in ("turn", "compaction"):
                continue
            history = record.get("history")
            if isinstance(history, list) and history and is_current(record):
                out = [item for item in history if isinstance(item, dict)]
                start = index + 1
        for record in records[start:]:
            if record.get("type") != "turn":
                continue
            if record.get("status") in ("cancelled", "error"):
                continue
            if not is_current(record):
                continue
            question = str(record.get("question", "")).strip()
            answer = str(record.get("answer", "")).strip()
            ask = record.get("ask")
            if question:
                out.append({"role": "user", "content": question})
            if answer:
                out.append({"role": "assistant", "content": answer})
            elif isinstance(ask, dict) and ask.get("question"):
                out.append(
                    {
                        "role": "assistant",
                        "content": str(ask["question"]),
                    }
                )
        if limit is None or len(out) <= limit:
            return out
        systems = [
            message for message in out if message.get("role") == "system"
        ]
        rest = [
            message for message in out if message.get("role") != "system"
        ]
        return [*systems, *rest[-limit:]]

    def last_state(self) -> dict[str, Any]:
        for record in reversed(self.turns()):
            state = record.get("state")
            if isinstance(state, dict) and state:
                return state
        return {}

    def last_compaction(self) -> dict[str, Any] | None:
        for record in reversed(self.records()):
            if record.get("type") == "compaction":
                return record
            if record.get("type") != "turn":
                continue
            trace = record.get("trace")
            if not isinstance(trace, list):
                continue
            for event in reversed(trace):
                if not isinstance(event, dict):
                    continue
                if event.get("event") != "compaction":
                    continue
                return {
                    "ts": record.get("ts"),
                    "type": "compaction",
                    "manual": False,
                    "before_tokens": event.get("before_tokens"),
                    "after_tokens": event.get("after_tokens"),
                    "covered_turns": event.get("covered_turns"),
                    "kept_messages": event.get("kept_messages"),
                    "dropped_messages": event.get("dropped_messages"),
                    "summary": event.get("summary"),
                    "summary_chars": event.get("summary_chars"),
                    "mode": event.get("mode"),
                }
        return None

    def token_calibration(self, limit: int = 8) -> float:
        """从最近几轮真实 prompt_tokens 反推估算倍率。"""
        ratios: list[float] = []
        for turn in reversed(self.turns()):
            trace = turn.get("trace")
            if not isinstance(trace, list):
                continue
            for event in reversed(trace):
                if not isinstance(event, dict):
                    continue
                if event.get("event") != "llm_end":
                    continue
                actual = int(event.get("prompt_tokens", 0) or 0)
                raw = float(event.get("prompt_estimate_raw", 0) or 0)
                if actual <= 0 or raw <= 0:
                    continue
                ratios.append(clamp_calibration(actual / raw))
                if len(ratios) >= limit:
                    break
            if len(ratios) >= limit:
                break
        if not ratios:
            return 1.0
        return round(clamp_calibration(statistics.median(ratios)), 4)

    def context(self, limit: int | None = None) -> dict[str, Any]:
        return {
            "messages": self.messages(limit=limit),
            "state": self.last_state(),
        }
