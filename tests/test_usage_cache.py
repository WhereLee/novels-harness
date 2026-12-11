from __future__ import annotations

from bookfriend.usage import Usage
from bookfriend.harness.llm.compat import LLMResponse


def test_usage_accumulates_cached_tokens_and_miss() -> None:
    usage = Usage()
    usage.add(
        LLMResponse(
            content="",
            tool_calls=[],
            annotations=[],
            prompt_tokens=1000,
            completion_tokens=10,
            finish_reason="stop",
            cached_tokens=768,
        )
    )
    usage.add(
        LLMResponse(
            content="",
            tool_calls=[],
            annotations=[],
            prompt_tokens=500,
            completion_tokens=5,
            finish_reason="stop",
            cached_tokens=0,
        )
    )

    data = usage.as_dict()
    assert data["prompt_tokens"] == 1500
    assert data["cached_tokens"] == 768
    assert data["cache_miss_tokens"] == 732
