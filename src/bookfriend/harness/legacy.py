"""Import the pre-harness turn-level JSONL into the event-sourced format.

The old log is a sequence of ``turn_start`` / ``turn_snapshot`` / ``turn`` /
``compaction`` records. The import is intentionally conservative:

* final turns become turn/start + user/message + assistant/message + turn/end;
* an open turn becomes turn/start + user/message + an interrupted partial
  assistant message, then a synthetic turn/end;
* old trace/tool_trace/usage/citations remain attached to the assistant event
  as opaque metadata, so nothing is silently discarded;
* a compaction record is preserved as a log-only ``compaction/summary``.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .events import json_value, now_ms
from .session import SessionHeader
from .store import JsonlSessionStore, load_session


def _timestamp(value: Any, default: int) -> int:
    if isinstance(value, int | float):
        return int(value)
    if not isinstance(value, str) or not value:
        return default
    text = value.replace("Z", "+00:00")
    try:
        return int(datetime.fromisoformat(text).timestamp() * 1000)
    except ValueError:
        return default


def _turn_reason(status: str) -> dict[str, Any]:
    if status == "cancelled":
        return {"kind": "aborted", "reason": {"kind": "user"}}
    if status in {"error", "failed"}:
        return {
            "kind": "error",
            "error": {"message": "legacy turn failed", "code": "UNKNOWN"},
        }
    if status == "interrupted":
        return {"kind": "interrupted"}
    return {"kind": "completed"}


def _read_records(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def import_legacy_session(
    source: Path,
    destination: Path,
    *,
    session_id: str | None = None,
    book_id: str = "",
    title: str = "",
) -> Any:
    """Import one old session JSONL and return the new ``Session``."""

    source = Path(source)
    records = _read_records(source)
    if not records:
        raise ValueError(f"legacy session is empty: {source}")
    first_ts = _timestamp(records[0].get("ts"), now_ms())
    header = SessionHeader(
        id=session_id or source.stem,
        created_at=first_ts,
        book_id=book_id,
        title=title,
    )
    session = JsonlSessionStore.create(Path(destination), header)

    starts: dict[str, dict[str, Any]] = {}
    snapshots: dict[str, dict[str, Any]] = {}
    finals: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    anonymous = 0
    anonymous_starts: dict[str, str] = {}
    for record in records:
        record_type = record.get("type")
        turn_id = str(record.get("turn_id") or "")
        if not turn_id and record_type in {"turn_start", "turn_snapshot", "turn"}:
            question = str(record.get("question") or "")
            if record_type == "turn_start":
                turn_id = f"legacy-{anonymous}"
                anonymous += 1
                anonymous_starts[question] = turn_id
            elif record_type == "turn" and question in anonymous_starts:
                turn_id = anonymous_starts.pop(question)
            elif record_type == "turn_snapshot" and question in anonymous_starts:
                turn_id = anonymous_starts[question]
            else:
                turn_id = f"legacy-{anonymous}"
                anonymous += 1
        if record_type == "turn_start" and turn_id:
            starts[turn_id] = record
            if turn_id not in order:
                order.append(turn_id)
        elif record_type == "turn_snapshot" and turn_id:
            snapshots[turn_id] = record
        elif record_type == "turn" and turn_id:
            finals[turn_id] = record
            if turn_id not in order:
                order.append(turn_id)
        elif record_type == "compaction":
            session.append("compaction/summary", json_value(record))

    for index, turn_id in enumerate(order):
        start = starts.get(turn_id, {})
        final = finals.get(turn_id)
        snapshot = snapshots.get(turn_id, {})
        created = _timestamp(
            (final or start or snapshot).get("ts"),
            first_ts,
        )
        question = str(
            (final or start or {}).get("question")
            or snapshot.get("question")
            or ""
        )
        session.append(
            "turn/start",
            {"turn": index, "turn_id": turn_id, "question": question},
            time=created,
        )
        if question:
            session.append_surface(
                "user/message",
                {
                    "content": question,
                    "source": {"kind": "user"},
                    "turn_id": turn_id,
                },
                time=created,
            )

        if final is not None:
            answer = str(final.get("answer", ""))
            status = str(final.get("status", "ok"))
            data: dict[str, Any] = {
                "content": answer,
                "status": status,
                "turn_id": turn_id,
                "elapsed_ms": int(final.get("elapsed_ms", 0) or 0),
            }
            for key in (
                "usage",
                "citations",
                "tool_trace",
                "timings",
                "protocol",
                "observed_spans",
                "ask",
                "error",
                "corpus_fingerprint",
                "process",
            ):
                if key in final:
                    data[key] = final[key]
            if final.get("reasoning"):
                data["reasoning"] = final["reasoning"]
            session.append(
                "assistant/message",
                data,
                surface_op="append",
                time=_timestamp(final.get("ts"), created + 1),
            )
            session.append(
                "turn/end",
                {"turn": index, "turn_id": turn_id, "reason": _turn_reason(status)},
                time=_timestamp(final.get("ts"), created + 1),
            )
            continue

        # Open turn: preserve the last visible draft and close it as
        # interrupted, rather than inventing a completed answer.
        partial = str(snapshot.get("text", "")).strip()
        if partial:
            session.append(
                "assistant/message",
                {
                    "content": partial,
                    "status": "interrupted",
                    "turn_id": turn_id,
                    "interrupted": True,
                    "reasoning": str(snapshot.get("reasoning", "")),
                },
                surface_op="append",
                time=_timestamp(snapshot.get("ts"), created + 1),
            )
        session.append(
            "turn/end",
            {
                "turn": index,
                "turn_id": turn_id,
                "reason": {"kind": "interrupted"},
            },
            time=_timestamp(snapshot.get("ts"), created + 1),
        )

    return session


def materialize_legacy_session(
    source: Path,
    destination: Path,
    *,
    session_id: str,
    book_id: str = "",
    title: str = "",
) -> Any:
    """Ensure a harness JSONL exists for an old turn-level session.

    Empty sessions still get a header-only file so the read model has a stable
    identity. An existing destination is never overwritten.
    """

    destination = Path(destination)
    if destination.is_file():
        return load_session(destination)
    source = Path(source)
    records = _read_records(source) if source.is_file() else []
    if not records:
        return JsonlSessionStore.create(
            destination,
            SessionHeader(
                id=session_id,
                created_at=now_ms(),
                book_id=book_id,
                title=title,
            ),
        )
    return import_legacy_session(
        source,
        destination,
        session_id=session_id,
        book_id=book_id,
        title=title,
    )


__all__ = ["import_legacy_session", "materialize_legacy_session"]
