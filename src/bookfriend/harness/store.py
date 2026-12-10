"""JSONL persistence for harness sessions.

The file layout is:

    line 0: {"type":"session/header","header":{...},"inherited_event_count":0}
    line 1..N: one SessionEvent record per line

``append`` writes and flushes the Python buffer; ``flush`` is the durability
barrier (fsync). A torn last line is ignored on read, matching the DSH rule that
readers only accept a committed prefix.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .events import SURFACE_EVENT_TYPES, SessionEvent
from .session import Session, SessionHeader, repair_open_tail

HEADER_TYPE = "session/header"


class JsonlSessionStore:
    """A small handle-based JSONL store for one session file."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()

    @classmethod
    def create(cls, path: Path, header: SessionHeader) -> Session:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "type": HEADER_TYPE,
            "header": header.to_record(),
            "inherited_event_count": 0,
        }
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        store = cls(path)
        return Session(header, sink=store._append_event)

    @classmethod
    def open(cls, path: Path) -> Session:
        path = Path(path)
        store = cls(path)
        header, inherited, events, torn = store._read()
        if torn:
            store._rewrite(header, inherited, events)
        session = Session(
            header,
            events,
            inherited_event_count=inherited,
            sink=store._append_event,
        )
        for event_type, data in repair_open_tail(session.events):
            if event_type in SURFACE_EVENT_TYPES:
                session.append_surface(event_type, data)
            else:
                session.append(event_type, data)
        if session.seq != len(events):
            store.flush()
        return session

    def _read(self) -> tuple[SessionHeader, int, list[SessionEvent], bool]:
        with self._lock:
            if not self.path.is_file():
                raise FileNotFoundError(self.path)
            lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        if not lines:
            raise ValueError(f"empty session file: {self.path}")
        try:
            header_record = json.loads(lines[0])
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid session header: {self.path}") from exc
        if header_record.get("type") != HEADER_TYPE:
            raise ValueError(f"not a harness session file: {self.path}")
        header = SessionHeader.from_record(header_record["header"])
        inherited = int(header_record.get("inherited_event_count", 0))
        events: list[SessionEvent] = []
        torn = False
        for line in lines[1:]:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                events.append(SessionEvent.from_record(record))
            except (json.JSONDecodeError, TypeError, ValueError, KeyError):
                # A torn tail is not a committed event. Readers keep the
                # longest valid prefix; the writer starts from that prefix.
                torn = True
                break
        return header, inherited, events, torn

    def _rewrite(
        self,
        header: SessionHeader,
        inherited: int,
        events: list[SessionEvent],
    ) -> None:
        """Drop a torn tail and replace the file with the committed prefix."""

        header_record = {
            "type": HEADER_TYPE,
            "header": header.to_record(),
            "inherited_event_count": inherited,
        }
        with self._lock:
            with self.path.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(header_record, ensure_ascii=False) + "\n")
                for event in events:
                    handle.write(
                        json.dumps(
                            event.to_record(),
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                        + "\n"
                    )
                handle.flush()
                os.fsync(handle.fileno())

    def _append_event(self, event: SessionEvent) -> None:
        line = json.dumps(event.to_record(), ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(line + "\n")
                handle.flush()

    def flush(self) -> None:
        """Make every prior append durable."""

        with self._lock:
            if not self.path.is_file():
                return
            with self.path.open("rb+") as handle:
                os.fsync(handle.fileno())

    def close(self) -> None:
        # Appends are opened/closed per event; nothing is held.
        return None


def load_session(path: Path) -> Session:
    """Open one JSONL session and repair an interrupted tail."""

    return JsonlSessionStore.open(Path(path))


def load_session_readonly(path: Path) -> Session:
    """Read the committed prefix without writing repair events.

    Use this for projections over a session that may still have a live writer.
    The repair-on-open path is only for the writer taking ownership.
    """

    store = JsonlSessionStore(Path(path))
    header, inherited, events, _torn = store._read()
    return Session(
        header,
        events,
        inherited_event_count=inherited,
        sink=None,
    )


__all__ = [
    "HEADER_TYPE",
    "JsonlSessionStore",
    "load_session",
    "load_session_readonly",
]
