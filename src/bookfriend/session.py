from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .agent import QuestionResult


class SessionStore:
    """Append-only turn log; enough to rebuild the conversation and its state."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def append(
        self,
        result: QuestionResult,
        *,
        state: dict[str, Any] | None = None,
    ) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "type": "turn",
            "question": result.question,
            "answer": result.answer,
            "status": result.status,
            "elapsed_ms": result.elapsed_ms,
            "usage": result.usage,
            "tool_trace": result.tool_trace,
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
        with self.path.open("a", encoding="utf-8", newline="") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            fh.flush()

    def records(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        out: list[dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict):
                out.append(record)
        return out

    def turns(self) -> list[dict[str, Any]]:
        return [
            record
            for record in self.records()
            if record.get("type") == "turn"
        ]

    def messages(self, limit: int | None = None) -> list[dict[str, Any]]:
        turns = self.turns()
        out: list[dict[str, Any]] = []
        start = 0
        for index in range(len(turns) - 1, -1, -1):
            if turns[index].get("status") in ("cancelled", "error"):
                continue
            history = turns[index].get("history")
            if isinstance(history, list) and history:
                out = [item for item in history if isinstance(item, dict)]
                start = index + 1
                break
        for record in turns[start:]:
            if record.get("status") in ("cancelled", "error"):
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

    def context(self, limit: int | None = None) -> dict[str, Any]:
        return {
            "messages": self.messages(limit=limit),
            "state": self.last_state(),
        }
