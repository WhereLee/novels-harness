"""Durable subagent projections: parent catalog and child run state."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..projection.registry import ProjectionRegistry, default_registry
from ..session.types import SessionEvent, SessionHeader


@dataclass(frozen=True)
class SubagentCatalogProjection:
    """Direct children of one parent session, from its own catalog events."""

    key: str = "subagentCatalog"
    state_version: int = 1

    def init(self, header: SessionHeader, inherited_event_count: int) -> dict[str, Any]:
        return {"inherited": inherited_event_count, "children": []}

    def apply(self, state: dict[str, Any], event: SessionEvent) -> dict[str, Any]:
        if event.seq < state["inherited"]:
            return state
        if event.type != "subagent/catalog":
            return state
        children = list(state["children"])
        children.append(
            {
                "childId": str(event.data.get("childId")),
                "name": str(event.data.get("name")),
                "label": str(event.data.get("label") or ""),
                "mode": str(event.data.get("mode")),
                "createdAt": int(event.data.get("childCreatedAt") or 0),
            }
        )
        return {"inherited": state["inherited"], "children": children}

    def view(self, state: dict[str, Any]) -> dict[str, Any]:
        return {"children": list(state["children"])}


def _run_init() -> dict[str, Any]:
    return {
        "inherited": 0,
        "name": None,
        "runId": None,
        "status": "idle",
        "provider": None,
        "parentSessionId": None,
        "startedAt": None,
        "endedAt": None,
        "stopReason": None,
        "lastAssistantMessage": None,
        "diagnostic": None,
        "interrupted": False,
    }


@dataclass(frozen=True)
class SubagentRunProjection:
    """Current residency epoch of one preserved child session."""

    key: str = "subagentRun"
    state_version: int = 1

    def init(self, header: SessionHeader, inherited_event_count: int) -> dict[str, Any]:
        state = _run_init()
        state["inherited"] = inherited_event_count
        return state

    def apply(self, state: dict[str, Any], event: SessionEvent) -> dict[str, Any]:
        if event.seq < state["inherited"]:
            return state
        if event.type == "subagent/start":
            return {
                **state,
                "runId": str(event.data.get("runId")),
                "status": "running",
                "provider": str(event.data.get("provider")),
                "parentSessionId": str(event.data.get("parentSessionId")),
                "startedAt": event.time,
                "endedAt": None,
                "stopReason": None,
                "lastAssistantMessage": None,
                "diagnostic": None,
                "interrupted": False,
            }
        if event.type == "subagent/end":
            if state.get("runId") != event.data.get("runId"):
                return state
            message = event.data.get("lastAssistantMessage")
            return {
                **state,
                "status": str(event.data.get("stopReason")),
                "stopReason": str(event.data.get("stopReason")),
                "endedAt": event.time,
                "lastAssistantMessage": (
                    list(message) if isinstance(message, list) else None
                ),
                "diagnostic": event.data.get("diagnostic"),
            }
        if event.type == "turn/end":
            reason = event.data.get("reason")
            if isinstance(reason, dict) and reason.get("kind") == "interrupted":
                return {**state, "interrupted": True}
        return state

    def view(self, state: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in state.items() if key != "inherited"}


def subagent_registry() -> ProjectionRegistry:
    registry = default_registry()
    registry.register(SubagentCatalogProjection())
    registry.register(SubagentRunProjection())
    return registry


__all__ = [
    "SubagentCatalogProjection",
    "SubagentRunProjection",
    "subagent_registry",
]
