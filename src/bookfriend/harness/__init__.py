"""Harness-aligned session runtime.

The package is intentionally small for Phase 1: event vocabulary, append-only
Session, JSONL persistence, repair, projections, and legacy import. The current
FastAPI/agent code is not wired to it yet; that is a later migration phase.
"""

from .agent import AgentLoop, Inbox
from .book_tools import register_book_tools
from .events import SessionEvent, derive_messages, event_message
from .legacy import import_legacy_session, materialize_legacy_session
from .llm import GenerateRequest, LegacyChatAdapter, LlmRuntime, StreamChunk
from .projections import ProjectionRegistry, default_registry
from .session import Session, SessionHeader
from .shadow import ShadowTurn
from .store import JsonlSessionStore, load_session
from .tools import ToolCall, ToolDefinition, ToolPipeline, ToolRegistry, ToolResult

__all__ = [
    "AgentLoop",
    "GenerateRequest",
    "Inbox",
    "JsonlSessionStore",
    "LegacyChatAdapter",
    "LlmRuntime",
    "ProjectionRegistry",
    "Session",
    "SessionEvent",
    "SessionHeader",
    "ShadowTurn",
    "StreamChunk",
    "ToolCall",
    "ToolDefinition",
    "ToolPipeline",
    "ToolRegistry",
    "ToolResult",
    "default_registry",
    "derive_messages",
    "event_message",
    "import_legacy_session",
    "load_session",
    "materialize_legacy_session",
    "register_book_tools",
]
