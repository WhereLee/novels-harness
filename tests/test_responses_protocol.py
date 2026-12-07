from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from novel_harness.config import ModelSpec, ProviderConfig
from novel_harness.llm import (
    FallbackClient,
    LLMError,
    ResponsesClient,
    _cached_tokens,
    _responses_input,
    _responses_tools,
)


def provider() -> ProviderConfig:
    return ProviderConfig(
        name="mimo",
        api_key="test-key",
        base_url="https://example.test/v1",
        timeout=10,
        max_retries=1,
        max_output_tokens=4096,
    )


def model() -> ModelSpec:
    return ModelSpec("test", "mimo", "test-model")


class FakeHTTPResponse:
    def __init__(self, lines: list[str]):
        self._lines = [line.encode("utf-8") for line in lines]

    def __enter__(self) -> "FakeHTTPResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def __iter__(self):
        return iter(self._lines)


def test_chat_history_is_converted_to_stateless_responses_input() -> None:
    instructions, items = _responses_input(
        [
            {"role": "system", "content": "你是书友。"},
            {"role": "user", "content": "谁写的？"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "search_text",
                            "arguments": '{"pattern":"信"}',
                        },
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call_1",
                "name": "search_text",
                "content": '{"hits":[]}',
            },
        ]
    )

    assert instructions == "你是书友。"
    assert items == [
        {"role": "user", "content": "谁写的？"},
        {
            "type": "function_call",
            "call_id": "call_1",
            "name": "search_text",
            "arguments": '{"pattern":"信"}',
            "id": "call_1",
        },
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"hits":[]}',
        },
    ]


def test_tool_schema_is_flattened_for_responses() -> None:
    tools = _responses_tools(
        [
            {
                "type": "function",
                "function": {
                    "name": "read_chapter",
                    "description": "读一章",
                    "parameters": {
                        "type": "object",
                        "properties": {"chapter": {"type": "integer"}},
                    },
                },
            }
        ]
    )

    assert tools == [
        {
            "type": "function",
            "name": "read_chapter",
            "description": "读一章",
            "parameters": {
                "type": "object",
                "properties": {"chapter": {"type": "integer"}},
            },
        }
    ]


def test_responses_stream_maps_reasoning_text_and_tool_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = (
        Path(__file__).parent / "fixtures" / "responses_mimo_stream.sse"
    )
    lines = fixture.read_text(encoding="utf-8").splitlines(keepends=True)
    lines.append("data: [DONE]\n")

    def fake_urlopen(*args: Any, **kwargs: Any) -> FakeHTTPResponse:
        return FakeHTTPResponse(lines)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    reasoning: list[str] = []
    text: list[str] = []

    response = ResponsesClient(provider(), model()).chat(
        [{"role": "user", "content": "信是谁写的？"}],
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "search_text",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ],
        on_delta=text.append,
        on_reasoning=reasoning.append,
    )

    assert reasoning == ["先查信。"]
    assert text == ["我先翻一下。"]
    assert response.content == "我先翻一下。"
    assert response.reasoning == "先查信。"
    assert [(call.id, call.name, call.arguments) for call in response.tool_calls] == [
        ("call_1", "search_text", '{"pattern":"信"}')
    ]
    assert response.prompt_tokens == 20
    assert response.completion_tokens == 12
    assert response.reasoning_tokens == 7
    assert response.cached_tokens == 7


def test_cached_tokens_reads_both_provider_usage_shapes() -> None:
    assert (
        _cached_tokens(
            {"input_tokens": 100, "input_tokens_details": {"cached_tokens": 64}}
        )
        == 64
    )
    assert (
        _cached_tokens(
            {
                "prompt_tokens": 100,
                "prompt_tokens_details": {"cached_tokens": 64},
            }
        )
        == 64
    )
    assert (
        _cached_tokens(
            {
                "prompt_tokens": 100,
                "prompt_cache_hit_tokens": 64,
            }
        )
        == 64
    )
    assert _cached_tokens({"prompt_tokens": 100}) == 0


def test_fallback_is_not_used_after_reasoning_was_emitted() -> None:
    class Primary:
        protocol = "responses"

        def chat(self, messages: list[dict[str, Any]], **kwargs: Any):
            callback = kwargs.get("on_reasoning")
            if callback:
                callback("已经开始了。")
            raise LLMError("断流", emitted=True)

    class Fallback:
        protocol = "chat_completions"

        def chat(self, messages: list[dict[str, Any]], **kwargs: Any):
            raise AssertionError("不应回退")

    client = FallbackClient(Primary(), Fallback())  # type: ignore[arg-type]
    with pytest.raises(LLMError):
        client.chat([{"role": "user", "content": "q"}], on_reasoning=lambda _: None)
