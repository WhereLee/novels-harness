"""Character-based token estimation mirroring the DSH heuristic."""

from __future__ import annotations

import json
from typing import Any, Mapping, Sequence


def estimate_text(text: str) -> int:
    if not text:
        return 0
    return (len(text) + 3) // 4


def estimate_block(block: Mapping[str, Any]) -> int:
    kind = block.get("type")
    if kind == "tool-call":
        name = str(block.get("name") or "")
        arguments = str(block.get("arguments") or "")
        return 4 + estimate_text(name) + estimate_text(arguments)
    text = str(block.get("text") or "")
    return 4 + estimate_text(text)


def estimate_message(message: Mapping[str, Any]) -> int:
    blocks = message.get("content")
    if not isinstance(blocks, list):
        return 4
    if message.get("role") == "system" and not blocks:
        return 0
    return 4 + sum(
        estimate_block(block) for block in blocks if isinstance(block, dict)
    )


def estimate_messages(messages: Sequence[Mapping[str, Any]]) -> int:
    return sum(estimate_message(message) for message in messages)


def estimate_tools(tools: Sequence[Any]) -> int:
    total = 0
    for tool in tools:
        record = tool.to_record() if hasattr(tool, "to_record") else tool
        encoded = json.dumps(
            record,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        total += estimate_text(encoded) + 4
    return total


__all__ = [
    "estimate_block",
    "estimate_message",
    "estimate_messages",
    "estimate_text",
    "estimate_tools",
]
