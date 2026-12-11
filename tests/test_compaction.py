from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from bookfriend.agent import BookFriendAgent
from bookfriend.context import ContextBudget, TokenEstimator
from bookfriend.usage import Usage
from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from bookfriend.harness.llm.compat import LLMResponse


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
    agent.budget = ContextBudget(
        context_tokens=10_000,
        output_reserve_tokens=1_000,
        compact_at_tokens=200,
        keep_recent_tokens=90,
        tool_result_tokens=5_000,
        compaction_summary_tokens=100,
    )
    agent.estimator = TokenEstimator()
    agent.tool_schemas = []
    return agent


def long_messages() -> list[dict[str, Any]]:
    return [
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

    compacted, meta = agent._maybe_compact(
        messages,
        usage,
        system_prompt="SYS",
    )

    assert meta is not None
    assert meta["mode"] == "model"
    assert meta["summary"] == "MODEL SUMMARY"
    assert meta["after_tokens"] < meta["before_tokens"]
    assert meta["manual"] is False
    assert agent._is_summary_message(compacted[0])
    assert "MODEL SUMMARY" in compacted[0]["content"]
    assert compacted[-1] == messages[-1]
    assert compacted[1]["role"] == "user"
    assert len(compacted) >= 3
    assert client.calls[0]["max_tokens"] == 100
    assert usage.llm_calls == 1
    assert usage.prompt_tokens == 100
    assert usage.completion_tokens == 20


def test_compaction_includes_memory_anchors() -> None:
    client = FakeClient(content="MODEL SUMMARY")
    agent = make_agent(client)
    messages = long_messages()
    anchors = {
        messages[0]["content"]: ["- 第 34 章 115 行：一阳指"],
        messages[2]["content"]: ["- 第 17 章 331 行：华山论剑"],
        messages[6]["content"]: ["- 第 99 章 1 行：这段还在保留窗口里"],
    }

    compacted, meta = agent._maybe_compact(
        messages,
        Usage(),
        system_prompt="SYS",
        memory_anchors=anchors,
    )

    assert meta is not None
    assert meta["memory_anchor_lines"] == 2
    assert meta["memory_anchor_chars"] > 0
    assert "MODEL SUMMARY" in compacted[0]["content"]
    assert "[记忆锚点]" in compacted[0]["content"]
    assert "第 34 章 115 行" in compacted[0]["content"]
    assert "第 17 章 331 行" in compacted[0]["content"]
    assert "第 99 章" not in compacted[0]["content"]


def test_memory_anchor_block_is_capped() -> None:
    anchors = [f"- 第 {index} 章 第 {index} 行：锚点" for index in range(20)]

    block = BookFriendAgent._format_memory_anchors(anchors)

    assert block
    assert block.count("\n") <= 8
    assert len(block) <= 900


def test_compaction_falls_back_when_summary_call_fails() -> None:
    client = FakeClient(error=RuntimeError("boom"))
    agent = make_agent(client)
    usage = Usage()

    compacted, meta = agent._maybe_compact(
        long_messages(),
        usage,
        system_prompt="SYS",
    )

    assert meta is not None
    assert meta["mode"] == "fallback"
    assert "规则压缩" in meta["summary"]
    assert "boom" in meta["error"]
    assert "规则压缩" in compacted[0]["content"]
    assert usage.llm_calls == 0


def test_compaction_falls_back_when_summary_is_refused() -> None:
    client = FakeClient(content="无法提供")
    agent = make_agent(client)
    usage = Usage()

    compacted, meta = agent._maybe_compact(
        long_messages(),
        usage,
        system_prompt="SYS",
    )

    assert meta is not None
    assert meta["mode"] == "fallback"
    assert "规则压缩" in compacted[0]["content"]
    assert usage.llm_calls == 1


def test_compaction_skips_below_threshold() -> None:
    client = FakeClient(content="MODEL SUMMARY")
    agent = make_agent(client)
    agent.budget = ContextBudget(
        context_tokens=20_000,
        output_reserve_tokens=1_000,
        compact_at_tokens=10_000,
        keep_recent_tokens=90,
        tool_result_tokens=5_000,
        compaction_summary_tokens=100,
    )
    messages = long_messages()

    compacted, meta = agent._maybe_compact(
        messages,
        Usage(),
        system_prompt="SYS",
    )

    assert meta is None
    assert compacted == messages
    assert client.calls == []


def test_compaction_skips_when_recent_window_covers_history() -> None:
    client = FakeClient(content="MODEL SUMMARY")
    agent = make_agent(client)
    agent.budget = ContextBudget(
        context_tokens=50_000,
        output_reserve_tokens=1_000,
        compact_at_tokens=20_000,
        keep_recent_tokens=10_000,
        tool_result_tokens=5_000,
        compaction_summary_tokens=100,
    )
    messages = long_messages()

    compacted, meta = agent._maybe_compact(
        messages,
        Usage(),
        system_prompt="SYS",
    )

    assert meta is None
    assert compacted == messages
    assert client.calls == []


def test_dedupe_paragraphs_removes_exact_repeats() -> None:
    first = "甲" * 100
    second = "乙" * 100
    text = f"{first}\n\n{second}\n\n{first}\n\n{second}"

    assert BookFriendAgent._dedupe_paragraphs(text) == f"{first}\n\n{second}"


def make_temp_book(tmp_path: Path) -> Book:
    raw = tmp_path / "测试书" / "raw"
    raw.mkdir(parents=True)
    text = "杨康在铁枪庙中了蛇毒，死在铁枪庙。\n"
    (raw / "001_第一章.txt").write_text(text, encoding="utf-8")
    manifest = {
        "sections": [
            {
                "seq": 1,
                "kind": "chapter",
                "title": "第一章",
                "file": "001_第一章.txt",
                "chars": len(text),
            }
        ]
    }
    (raw / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )
    return Book(tmp_path, "测试书")


class SummaryThenAnswerClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResponse:
        self.calls.append({"messages": messages, **kwargs})
        if kwargs.get("tools"):
            content = "最终回答"
        else:
            content = "MODEL SUMMARY"
        return LLMResponse(
            content=content,
            tool_calls=[],
            annotations=[],
            prompt_tokens=50,
            completion_tokens=10,
            finish_reason="stop",
        )


def test_run_question_auto_compacts_with_token_budget(tmp_path: Path) -> None:
    provider = ProviderConfig(
        name="fake",
        api_key="",
        base_url="http://127.0.0.1",
        timeout=1,
        max_retries=1,
        max_output_tokens=1024,
    )
    model = ModelSpec(alias="fake", provider="fake", model="fake")
    agent = BookFriendAgent(
        make_temp_book(tmp_path),
        provider,
        model,
        max_steps=2,
        max_tool_calls=1,
        time_budget_s=10,
        budget=ContextBudget(
            context_tokens=10_000,
            output_reserve_tokens=1_000,
            compact_at_tokens=200,
            keep_recent_tokens=90,
            tool_result_tokens=5_000,
            compaction_summary_tokens=100,
        ),
    )
    client = SummaryThenAnswerClient()
    agent.client = client  # type: ignore[assignment]

    result = agent.run_question("杨康怎么死的？", history=long_messages())

    assert result.status == "ok"
    assert result.answer == "最终回答"
    assert any(event.get("event") == "compaction" for event in result.trace)
    assert result.history[0]["content"].startswith("[早期对话摘要")
    assert result.history[-2] == {
        "role": "user",
        "content": "杨康怎么死的？",
    }
    assert result.history[-1] == {"role": "assistant", "content": "最终回答"}
    assert len(client.calls) == 2
    assert client.calls[0].get("tools") is None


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
