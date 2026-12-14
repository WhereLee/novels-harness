"""Character-based token estimation mirroring the DSH heuristic."""

from __future__ import annotations

import json
from typing import Any, Mapping, Sequence


def estimate_text(text: str) -> int:
    if not text:
        return 0
    return (len(text) + 3) // 4


def _serialized_tokens(value: Any) -> int:
    """Conservative token count for a non-plain-text payload.

    Budgets must not be gated on an undercount, so price the largest of the
    canonical JSON encoding and ``str`` (which is what the old heuristic used
    for dict/list payloads) and never raise for unserializable values.
    """

    sizes: list[int] = []
    try:
        sizes.append(
            len(
                json.dumps(
                    value,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                )
            )
        )
    except (TypeError, ValueError, RecursionError):
        pass
    try:
        sizes.append(len(str(value)))
    except Exception:
        pass
    if not sizes:
        sizes.append(len(type(value).__name__))
    return estimate_text("x" * max(sizes))


def estimate_block(block: Mapping[str, Any]) -> int:
    if not isinstance(block, Mapping):
        return 4 + _serialized_tokens(block)
    kind = block.get("type")
    if kind == "tool-call":
        name = str(block.get("name") or "")
        arguments = str(block.get("arguments") or "")
        return 4 + estimate_text(name) + estimate_text(arguments)
    text = block.get("text")
    if isinstance(text, str):
        return 4 + estimate_text(text)
    if text is None:
        # Unknown or non-text block: serialize its whole payload instead of
        # pricing it as an empty text block.
        return 4 + _serialized_tokens(block)
    # Non-string text payload (for example a nested dict): serialize it
    # instead of trusting a short repr.
    return 4 + _serialized_tokens(text)


def estimate_message(message: Mapping[str, Any]) -> int:
    if not isinstance(message, Mapping):
        return 4 + _serialized_tokens(message)
    blocks = message.get("content")
    if isinstance(blocks, list):
        if message.get("role") == "system" and not blocks:
            return 0
        return 4 + sum(estimate_block(block) for block in blocks)
    if blocks is None:
        return 4
    if isinstance(blocks, str):
        return 4 + estimate_text(blocks)
    # Non-list content (mapping or other): estimate the payload instead of
    # assuming a minimal 4-token message.
    return 4 + _serialized_tokens(blocks)


def estimate_messages(messages: Sequence[Mapping[str, Any]]) -> int:
    total = 0
    for message in messages:
        try:
            total += estimate_message(message)
        except Exception:
            total += 4 + _serialized_tokens(message)
    return total


def estimate_tools(tools: Sequence[Any]) -> int:
    total = 0
    for tool in tools:
        try:
            record = tool.to_record() if hasattr(tool, "to_record") else tool
        except Exception:
            record = tool
        total += _serialized_tokens(record) + 4
    return total


__all__ = [
    "estimate_block",
    "estimate_message",
    "estimate_messages",
    "estimate_text",
    "estimate_tools",
]
