"""Unattended knowledge-run tool policy (D-93).

Knowledge probes run without a user in the loop, so tools that wait for the
user, mutate the reader profile, or spawn subagent trees are denied even
though the novel pack registers them.
"""

from __future__ import annotations

from typing import Iterable

KNOWLEDGE_DENY: tuple[str, ...] = (
    "ask_user",
    "update_reading_profile",
    "research",
)


def knowledge_tool_filter(names: Iterable[str]) -> tuple[str, ...]:
    """Allow every mounted tool except the unattended-run deny set."""

    denied = set(KNOWLEDGE_DENY)
    return tuple(name for name in names if name not in denied)


__all__ = ["KNOWLEDGE_DENY", "knowledge_tool_filter"]
