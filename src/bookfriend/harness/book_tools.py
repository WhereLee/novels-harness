"""Adapters from the existing book tools to the harness ToolRegistry.

The domain implementation stays in ``bookfriend.tools.BookTools``. This module
only turns its static schemas into ``ToolDefinition`` rows, so the loop can
discover and execute them without an if/else in the agent.
"""

from __future__ import annotations

from typing import Any

from ..tools import BOOK_TOOL_SCHEMAS
from .tools import ToolDefinition, ToolRegistry


def register_book_tools(registry: ToolRegistry, tools: Any) -> None:
    """Register every schema from ``BookTools`` against one executor.

    ``tools`` is intentionally duck-typed: it only needs ``execute(name, args)``.
    That keeps the adapter testable without constructing a real book database.
    """

    for schema in BOOK_TOOL_SCHEMAS:
        function = schema.get("function") or {}
        name = str(function.get("name", "")).strip()
        if not name:
            continue

        def execute(args: dict[str, Any], _ctx: Any, tool_name: str = name) -> Any:
            return tools.execute(tool_name, args)

        registry.register(
            ToolDefinition(
                name=name,
                description=str(function.get("description", "")),
                parameters=function.get("parameters") or {"type": "object"},
                execute=execute,
            )
        )


__all__ = ["register_book_tools"]
