"""Tool definitions, registry, and the guarded execution pipeline.

This is the Phase 2 slice: a small but explicit tool contract. It deliberately
does not port the book tools yet; the interface is what the agent loop and the
existing `BookTools` will meet at.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, Protocol


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    content: str
    is_error: bool = False
    error: dict[str, Any] | None = None
    meta: dict[str, Any] | None = None

    def to_event_data(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "call_id": self.call_id,
            "content": self.content,
            "is_error": self.is_error,
        }
        if self.error is not None:
            data["error"] = self.error
        if self.meta is not None:
            data["meta"] = self.meta
        return data


class ToolContext(Protocol):
    """Execution context handed to a tool."""

    @property
    def cancelled(self) -> bool: ...


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]
    execute: Callable[[dict[str, Any], ToolContext], Any]
    output_schema: dict[str, Any] | None = None
    timeout_s: float | None = None
    concurrency_safe: bool = False
    present_call: Callable[[dict[str, Any]], dict[str, Any]] | None = None

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    """A scope-free registry for Phase 2.

    Scope restrictions and shadowing arrive with the preset/multi-agent phase.
    """

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def all(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def schemas(self) -> list[dict[str, Any]]:
        return [tool.schema() for tool in self._tools.values()]


class ToolArgsError(ValueError):
    """Invalid model-supplied tool arguments."""


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "null":
        return value is None
    return True


def validate_arguments(schema: dict[str, Any], args: dict[str, Any]) -> None:
    """Validate the JSON-Schema subset used by the book tools."""

    if not isinstance(args, dict):
        raise ToolArgsError("tool arguments must be an object")
    properties = schema.get("properties") or {}
    required = schema.get("required") or []
    for name in required:
        if name not in args:
            raise ToolArgsError(f"missing required argument: {name}")
    for name, value in args.items():
        spec = properties.get(name)
        if not isinstance(spec, dict):
            continue
        expected = spec.get("type")
        if isinstance(expected, str) and not _type_ok(value, expected):
            raise ToolArgsError(f"argument {name} must be {expected}")
        enum = spec.get("enum")
        if isinstance(enum, list) and value not in enum:
            raise ToolArgsError(f"argument {name} must be one of {enum!r}")


def _render_result(value: Any) -> str:
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise TypeError(f"tool result must be JSON-serializable: {exc}") from exc


class ToolPipeline:
    """Lookup, validate, execute, normalize, and convert to a session result."""

    def __init__(self, registry: ToolRegistry):
        self.registry = registry

    def run(self, call: ToolCall, context: ToolContext) -> ToolResult:
        tool = self.registry.get(call.name)
        if tool is None:
            return ToolResult(
                call_id=call.id,
                content=f"未知工具：{call.name}",
                is_error=True,
                error={"name": "ToolNotFoundError", "code": "UNKNOWN_TOOL"},
            )
        try:
            validate_arguments(tool.parameters, call.arguments)
        except ToolArgsError as exc:
            return ToolResult(
                call_id=call.id,
                content=f"工具参数错误：{exc}",
                is_error=True,
                error={"name": "ToolArgsError", "code": "INVALID_ARGS"},
            )
        if context.cancelled:
            return ToolResult(
                call_id=call.id,
                content="工具调用已取消",
                is_error=True,
                error={"name": "AbortError", "code": "ABORTED"},
            )
        try:
            value = tool.execute(call.arguments, context)
        except Exception as exc:  # noqa: BLE001 - tool failures are model-visible
            return ToolResult(
                call_id=call.id,
                content=f"{type(exc).__name__}: {exc}",
                is_error=True,
                error={"name": type(exc).__name__, "code": "TOOL_ERROR"},
            )
        try:
            content = _render_result(value)
        except TypeError as exc:
            return ToolResult(
                call_id=call.id,
                content=f"工具输出无法序列化：{exc}",
                is_error=True,
                error={"name": "ToolOutputError", "code": "INVALID_TOOL_OUTPUT"},
            )
        return ToolResult(call_id=call.id, content=content)


__all__ = [
    "ToolArgsError",
    "ToolCall",
    "ToolContext",
    "ToolDefinition",
    "ToolPipeline",
    "ToolRegistry",
    "ToolResult",
    "validate_arguments",
]
