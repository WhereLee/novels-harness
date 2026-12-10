"""Harness-aligned session runtime.

The package is intentionally small for Phase 1: event vocabulary, append-only
Session, JSONL persistence, repair, projections, and legacy import. The current
FastAPI/agent code is not wired to it yet; that is a later migration phase.
"""

from .events import SessionEvent, derive_messages, event_message
from .legacy import import_legacy_session
from .projections import ProjectionRegistry, default_registry
from .session import Session, SessionHeader
from .store import JsonlSessionStore, load_session

__all__ = [
    "JsonlSessionStore",
    "ProjectionRegistry",
    "Session",
    "SessionEvent",
    "SessionHeader",
    "default_registry",
    "derive_messages",
    "event_message",
    "import_legacy_session",
    "load_session",
]
