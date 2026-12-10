from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic import write_json_atomic
from .library import BookRecord
from .session import SessionStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class SessionMeta:
    id: str
    book_id: str
    title: str = "新对话"
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    pending_ask: dict[str, Any] | None = None
    message_count: int = 0
    answered_count: int = 0
    prior_id: str = ""
    corpus_fingerprint: str = ""
    active_turn_id: str = ""
    active_question: str = ""
    active_started_at: str = ""
    active_status: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SessionMeta":
        allowed = {
            "id",
            "book_id",
            "title",
            "created_at",
            "updated_at",
            "pending_ask",
            "message_count",
            "answered_count",
            "prior_id",
            "corpus_fingerprint",
            "active_turn_id",
            "active_question",
            "active_started_at",
            "active_status",
        }
        values = {
            key: value for key, value in data.items() if key in allowed
        }
        if "answered_count" not in values:
            values["answered_count"] = values.get("message_count", 0)
        return cls(**values)


class SessionManager:
    def __init__(self, record: BookRecord):
        self.record = record
        self.root = record.sessions_dir
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, session_id: str) -> Path:
        return self.root / f"{session_id}.json"

    def log_path(self, session_id: str) -> Path:
        return self.root / f"{session_id}.jsonl"

    def create(self, title: str = "") -> SessionMeta:
        session_id = uuid.uuid4().hex[:12]
        meta = SessionMeta(
            id=session_id,
            book_id=self.record.id,
            title=title.strip() or "新对话",
            corpus_fingerprint=self.record.corpus_fingerprint,
        )
        self.save(meta)
        return meta

    def get(self, session_id: str) -> SessionMeta | None:
        path = self.path(session_id)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        return SessionMeta.from_dict(data)

    def save(self, meta: SessionMeta, *, touch: bool = True) -> None:
        if touch:
            meta.updated_at = _now()
        write_json_atomic(self.path(meta.id), meta.to_dict())

    def _backfill_title(self, meta: SessionMeta) -> None:
        """Use the first question for old sessions stuck on “新对话”."""

        try:
            turns = self.store(meta).turns()
        except OSError:
            return
        for turn in turns:
            question = str(turn.get("question", "")).strip()
            if not question:
                continue
            meta.title = " ".join(question.split())[:28]
            self.save(meta, touch=False)
            return

    def list(self) -> list[SessionMeta]:
        out: list[SessionMeta] = []
        for path in self.root.glob("*.json"):
            meta = self.get(path.stem)
            if meta is not None:
                if meta.title == "新对话":
                    self._backfill_title(meta)
                out.append(meta)
        out.sort(key=lambda item: item.updated_at, reverse=True)
        return out

    def store(self, meta: SessionMeta) -> SessionStore:
        return SessionStore(self.log_path(meta.id))

    def delete(self, session_id: str) -> bool:
        paths = [
            self.path(session_id),
            self.log_path(session_id),
            self.root / f"{session_id}.harness.jsonl",
        ]
        existed = any(path.is_file() for path in paths)
        for path in paths:
            if path.is_file():
                path.unlink()
        return existed
