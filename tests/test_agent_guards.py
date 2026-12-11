from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bookfriend.agent import BookFriendAgent
from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from bookfriend.harness.llm.compat import LLMResponse, ToolCall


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


class RawToolThenAnswerClient:
    def __init__(self) -> None:
        self.calls = 0

    def chat(
        self,
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResponse:
        self.calls += 1
        if self.calls == 1:
            content = (
                "<tool_call><function=search_text>"
                "<parameter=pattern>杨康</parameter></function></tool_call>"
            )
        else:
            content = "杨康在铁枪庙中了蛇毒，死在铁枪庙。"
        return LLMResponse(
            content=content,
            tool_calls=[],
            annotations=[],
            prompt_tokens=10,
            completion_tokens=5,
            finish_reason="stop",
        )


class HalfThenAnswerClient:
    def __init__(self) -> None:
        self.calls = 0

    def chat(
        self,
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResponse:
        self.calls += 1
        content = (
            "你这个反驳我接受一半：杨康死在铁枪庙。"
            if self.calls == 1
            else "杨康确实死在铁枪庙，这一点原文写得很清楚。"
        )
        return LLMResponse(
            content=content,
            tool_calls=[],
            annotations=[],
            prompt_tokens=10,
            completion_tokens=5,
            finish_reason="stop",
        )


class AskClient:
    def chat(
        self,
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResponse:
        return LLMResponse(
            content="",
            tool_calls=[
                ToolCall(
                    id="ask1",
                    name="ask_user",
                    arguments=json.dumps(
                        {
                            "question": "你读到哪了？",
                            "options": ["刚开始", "读完了"],
                        },
                        ensure_ascii=False,
                    ),
                )
            ],
            annotations=[],
            prompt_tokens=10,
            completion_tokens=5,
            finish_reason="tool_calls",
        )


def test_agent_pauses_on_ask_user(tmp_path: Path) -> None:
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
        max_steps=5,
        max_tool_calls=3,
        time_budget_s=10,
    )
    agent.client = AskClient()  # type: ignore[assignment]

    result = agent.run_question("我想聊这本书。")

    assert result.status == "ask"
    assert result.ask is not None
    assert result.ask["question"] == "你读到哪了？"
    assert result.ask["options"] == ["刚开始", "读完了"]


def test_agent_retries_raw_tool_call_text(tmp_path: Path) -> None:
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
        max_steps=5,
        max_tool_calls=1,
        time_budget_s=10,
    )
    agent.client = RawToolThenAnswerClient()  # type: ignore[assignment]

    result = agent.run_question("杨康怎么死的？")

    assert result.status == "ok"
    assert "铁枪庙" in result.answer
    assert result.usage["llm_calls"] == 2
    assert any(
        event.get("event") == "raw_tool_retry" for event in result.trace
    )


def test_agent_rewrites_generic_half_phrase(tmp_path: Path) -> None:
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
        max_steps=5,
        max_tool_calls=1,
        time_budget_s=10,
    )
    client = HalfThenAnswerClient()
    agent.client = client  # type: ignore[assignment]

    result = agent.run_question("杨康怎么死的？")

    assert result.status == "ok"
    assert "一半" not in result.answer
    assert client.calls == 2
    assert any(event.get("event") == "half_retry" for event in result.trace)
