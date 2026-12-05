from __future__ import annotations

import time
from typing import Any

from bookfriend.agent import BookFriendAgent
from bookfriend.usage import Usage
from novel_harness.llm import LLMResponse


class FakeClient:
    def __init__(self, content: str = "", error: Exception | None = None):
        self.content = content
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResponse:
        self.calls.append({"messages": messages, **kwargs})
        if self.error is not None:
            raise self.error
        return LLMResponse(
            content=self.content,
            tool_calls=[],
            annotations=[],
            prompt_tokens=100,
            completion_tokens=20,
            finish_reason="stop",
        )


def make_agent(client: FakeClient) -> BookFriendAgent:
    agent = BookFriendAgent.__new__(BookFriendAgent)
    agent.client = client  # type: ignore[assignment]
    agent.compact_at_chars = 300
    agent.compact_keep_last = 4
    return agent


def long_messages() -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "u1" + "x" * 120},
        {"role": "assistant", "content": "a1" + "y" * 120},
        {"role": "user", "content": "u2" + "x" * 120},
        {"role": "assistant", "content": "a2" + "y" * 120},
        {"role": "user", "content": "u3" + "x" * 120},
        {"role": "assistant", "content": "a3" + "y" * 120},
        {"role": "user", "content": "u4" + "x" * 120},
    ]


def test_compaction_uses_model_summary_and_keeps_recent() -> None:
    client = FakeClient(content="MODEL SUMMARY")
    agent = make_agent(client)
    usage = Usage()
    messages = long_messages()

    compacted, meta, prefix = agent._maybe_compact(messages, usage, history=[])

    assert meta is not None
    assert meta["mode"] == "model"
    assert meta["summary"] == "MODEL SUMMARY"
    assert meta["after_chars"] < meta["before_chars"]
    assert compacted[0] == {"role": "system", "content": "SYS"}
    assert agent._is_summary_message(compacted[1])
    assert "MODEL SUMMARY" in compacted[1]["content"]
    assert compacted[-1] == messages[-1]
    assert prefix[0] is compacted[1]
    assert prefix[1]["role"] == "user"
    assert prefix[-1]["role"] == "assistant"
    assert len(prefix) >= 4
    assert client.calls[0]["extra_body"] == {"thinking": {"type": "disabled"}}
    assert usage.llm_calls == 1
    assert usage.prompt_tokens == 100
    assert usage.completion_tokens == 20


def test_compaction_falls_back_when_summary_call_fails() -> None:
    client = FakeClient(error=RuntimeError("boom"))
    agent = make_agent(client)
    usage = Usage()

    compacted, meta, _ = agent._maybe_compact(
        long_messages(), usage, history=[]
    )

    assert meta is not None
    assert meta["mode"] == "fallback"
    assert "规则压缩" in meta["summary"]
    assert "boom" in meta["error"]
    assert "规则压缩" in compacted[1]["content"]
    assert usage.llm_calls == 0


def test_compaction_falls_back_when_summary_is_refused() -> None:
    client = FakeClient(content="无法提供")
    agent = make_agent(client)
    usage = Usage()

    compacted, meta, _ = agent._maybe_compact(
        long_messages(), usage, history=[]
    )

    assert meta is not None
    assert meta["mode"] == "fallback"
    assert "规则压缩" in compacted[1]["content"]
    assert usage.llm_calls == 1


def test_compaction_skips_below_threshold() -> None:
    client = FakeClient(content="MODEL SUMMARY")
    agent = make_agent(client)
    agent.compact_at_chars = 10_000
    messages = long_messages()
    history = [{"role": "user", "content": "old"}]

    compacted, meta, prefix = agent._maybe_compact(messages, Usage(), history=history)

    assert meta is None
    assert compacted is messages
    assert prefix == history
    assert client.calls == []


def test_compaction_skips_when_recent_window_covers_history() -> None:
    client = FakeClient(content="MODEL SUMMARY")
    agent = make_agent(client)
    agent.compact_keep_last = 10
    messages = long_messages()

    compacted, meta, prefix = agent._maybe_compact(messages, Usage(), history=[])

    assert meta is None
    assert compacted is messages
    assert prefix == []
    assert client.calls == []


def test_dedupe_paragraphs_removes_exact_repeats() -> None:
    first = "甲" * 100
    second = "乙" * 100
    text = f"{first}\n\n{second}\n\n{first}\n\n{second}"

    assert BookFriendAgent._dedupe_paragraphs(text) == f"{first}\n\n{second}"


def test_finalize_appends_turn_to_resumable_history() -> None:
    agent = BookFriendAgent.__new__(BookFriendAgent)
    result = agent._finalize(
        "新问题",
        "新回答",
        "ok",
        time.monotonic(),
        Usage(),
        [],
        None,  # type: ignore[arg-type]
        False,
        history=[
            {"role": "user", "content": "旧问题"},
            {"role": "assistant", "content": "旧回答"},
        ],
    )

    assert result.history == [
        {"role": "user", "content": "旧问题"},
        {"role": "assistant", "content": "旧回答"},
        {"role": "user", "content": "新问题"},
        {"role": "assistant", "content": "新回答"},
    ]
