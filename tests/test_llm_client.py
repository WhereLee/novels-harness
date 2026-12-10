from __future__ import annotations

import io
import json
import time
import urllib.error
from typing import Any

import pytest

from novel_harness.config import ModelSpec, ProviderConfig
from novel_harness.llm import (
    ChatClient,
    FallbackClient,
    LLMError,
    ResponsesClient,
    _cached_tokens,
    _headers,
    _parse_responses_output,
    _reasoning_tokens,
    _responses_input,
    _responses_tools,
    make_client,
    web_search_tools,
)


def provider(name: str = "mimo", max_retries: int = 1) -> ProviderConfig:
    return ProviderConfig(
        name=name,
        api_key="test-key",
        base_url="https://example.test/v1",
        timeout=10,
        max_retries=max_retries,
        max_output_tokens=4096,
    )


def model() -> ModelSpec:
    return ModelSpec("test", "mimo", "test-model")


class FakeHTTPResponse:
    """Minimal stand-in for the object returned by urllib.request.urlopen."""

    def __init__(
        self,
        *,
        payload: Any = None,
        lines: list[str] | None = None,
    ):
        if lines is not None:
            self._lines = [line.encode("utf-8") for line in lines]
            self._raw = b"".join(self._lines)
        else:
            self._raw = json.dumps(
                payload if payload is not None else {},
                ensure_ascii=False,
            ).encode("utf-8")
            self._lines = self._raw.splitlines(keepends=True)

    def __enter__(self) -> "FakeHTTPResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def read(self) -> bytes:
        return self._raw

    def __iter__(self):
        return iter(self._lines)


def patch_urlopen(
    monkeypatch: pytest.MonkeyPatch,
    response: FakeHTTPResponse,
    recorder: list[Any] | None = None,
) -> None:
    def fake_urlopen(request: Any, *args: Any, **kwargs: Any) -> FakeHTTPResponse:
        if recorder is not None:
            recorder.append(request)
        return response

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)


def sse(payload: dict[str, Any]) -> str:
    return "data: " + json.dumps(payload, ensure_ascii=False)


def request_headers(request: Any) -> dict[str, str]:
    return {str(key).lower(): str(value) for key, value in request.headers.items()}


# ---------------------------------------------------------------------------
# ChatClient.chat（非流式）
# ---------------------------------------------------------------------------


def test_chat_completions_parses_content_tool_calls_and_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_urlopen(
        monkeypatch,
        FakeHTTPResponse(
            payload={
                "choices": [
                    {
                        "message": {
                            "content": "他死在了铁枪庙。",
                            "reasoning_content": "先回原文核对。",
                            "annotations": [
                                {"url": "https://a.test", "title": "A"}
                            ],
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "search_text",
                                        "arguments": '{"pattern":"信"}',
                                    },
                                },
                                {
                                    "id": "call_2",
                                    "type": "function",
                                    "function": {
                                        "name": "read_chapter",
                                        "arguments": '{"chapter":3}',
                                    },
                                },
                                {
                                    "id": "call_bad",
                                    "type": "function",
                                    "function": {"name": 123},
                                },
                                "not-a-dict",
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 30,
                    "completion_tokens_details": {"reasoning_tokens": 7},
                    "prompt_cache_hit_tokens": 40,
                },
            }
        ),
    )

    response = ChatClient(provider(), model()).chat(
        [{"role": "user", "content": "谁写的信？"}]
    )

    assert response.content == "他死在了铁枪庙。"
    assert response.reasoning == "先回原文核对。"
    assert [
        (call.id, call.name, call.arguments) for call in response.tool_calls
    ] == [
        ("call_1", "search_text", '{"pattern":"信"}'),
        ("call_2", "read_chapter", '{"chapter":3}'),
    ]
    assert response.annotations == [{"url": "https://a.test", "title": "A"}]
    assert response.prompt_tokens == 120
    assert response.completion_tokens == 30
    assert response.reasoning_tokens == 7
    assert response.cached_tokens == 40
    assert response.finish_reason == "tool_calls"
    assert response.usage["prompt_tokens"] == 120


def test_chat_completions_falls_back_to_alternative_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_urlopen(
        monkeypatch,
        FakeHTTPResponse(
            payload={
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "reasoning": "换个字段名也能读到。",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "annotations": [{"url": "https://b.test"}],
                "usage": {"prompt_tokens": 5, "reasoning_tokens": 9},
            }
        ),
    )

    response = ChatClient(provider(), model()).chat(
        [{"role": "user", "content": "q"}]
    )

    assert response.content == ""
    assert response.reasoning == "换个字段名也能读到。"
    assert response.annotations == [{"url": "https://b.test"}]
    assert response.reasoning_tokens == 9
    assert response.tool_calls == []


# ---------------------------------------------------------------------------
# ChatClient._chat_stream
# ---------------------------------------------------------------------------


def test_chat_stream_concatenates_deltas_and_extracts_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_urlopen(
        monkeypatch,
        FakeHTTPResponse(
            lines=[
                ": keep-alive\n",
                "not-a-data-line\n",
                "data: {broken json\n",
                sse({"choices": [{"delta": {"reasoning_content": "先查"}}]}),
                "\n",
                sse({"choices": [{"delta": {"reasoning_content": "原文。"}}]}),
                sse({"choices": [{"delta": {"content": "他死"}}]}),
                sse({"choices": [{"delta": {"content": "在了铁枪庙。"}}]}),
                sse(
                    {
                        "choices": [{"delta": {}, "finish_reason": "stop"}],
                        "usage": {
                            "prompt_tokens": 10,
                            "completion_tokens": 4,
                            "completion_tokens_details": {
                                "reasoning_tokens": 3
                            },
                        },
                    }
                ),
                "data: [DONE]\n",
            ]
        ),
    )
    deltas: list[str] = []
    reasoning: list[str] = []

    response = ChatClient(provider(), model()).chat(
        [{"role": "user", "content": "q"}],
        on_delta=deltas.append,
        on_reasoning=reasoning.append,
    )

    assert response.content == "他死在了铁枪庙。"
    assert response.reasoning == "先查原文。"
    assert deltas == ["他死", "在了铁枪庙。"]
    assert reasoning == ["先查", "原文。"]
    assert response.prompt_tokens == 10
    assert response.completion_tokens == 4
    assert response.reasoning_tokens == 3
    assert response.finish_reason == "stop"
    assert response.tool_calls == []


def test_chat_stream_merges_tool_calls_by_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_urlopen(
        monkeypatch,
        FakeHTTPResponse(
            lines=[
                sse(
                    {
                        "choices": [
                            {
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": 0,
                                            "id": "call_1",
                                            "function": {
                                                "name": "search_text",
                                                "arguments": '{"pattern":',
                                            },
                                        }
                                    ]
                                }
                            }
                        ]
                    }
                ),
                sse(
                    {
                        "choices": [
                            {
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": 1,
                                            "id": "call_2",
                                            "function": {
                                                "name": "read_chapter",
                                                "arguments": '{"chapter":',
                                            },
                                        }
                                    ]
                                }
                            }
                        ]
                    }
                ),
                sse(
                    {
                        "choices": [
                            {
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": 0,
                                            "function": {
                                                "arguments": '"信"}'
                                            },
                                        }
                                    ]
                                }
                            }
                        ]
                    }
                ),
                sse(
                    {
                        "choices": [
                            {
                                "delta": {
                                    "tool_calls": [
                                        {"index": 1, "function": {"arguments": "3}"}}
                                    ]
                                }
                            }
                        ]
                    }
                ),
                sse(
                    {
                        "choices": [
                            {"delta": {}, "finish_reason": "tool_calls"}
                        ],
                        "usage": {"prompt_tokens": 8, "completion_tokens": 2},
                    }
                ),
                "data: [DONE]\n",
            ]
        ),
    )

    response = ChatClient(provider(), model())._chat_stream(
        [{"role": "user", "content": "q"}],
        tools=None,
        tool_choice=None,
        max_tokens=None,
        temperature=0.2,
        extra_body=None,
        on_delta=None,
        on_reasoning=None,
    )

    assert [
        (call.id, call.name, call.arguments) for call in response.tool_calls
    ] == [
        ("call_1", "search_text", '{"pattern":"信"}'),
        ("call_2", "read_chapter", '{"chapter":3}'),
    ]
    assert response.finish_reason == "tool_calls"
    assert response.prompt_tokens == 8
    assert response.completion_tokens == 2


def test_chat_stream_defaults_missing_arguments_to_empty_object(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_urlopen(
        monkeypatch,
        FakeHTTPResponse(
            lines=[
                sse(
                    {
                        "choices": [
                            {
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": 0,
                                            "id": "call_1",
                                            "function": {"name": "list_chapters"},
                                        }
                                    ]
                                }
                            }
                        ]
                    }
                ),
                "data: [DONE]\n",
            ]
        ),
    )

    response = ChatClient(provider(), model())._chat_stream(
        [{"role": "user", "content": "q"}],
        tools=None,
        tool_choice=None,
        max_tokens=None,
        temperature=0.2,
        extra_body=None,
        on_delta=None,
        on_reasoning=None,
    )

    assert [(call.name, call.arguments) for call in response.tool_calls] == [
        ("list_chapters", "{}")
    ]


# ---------------------------------------------------------------------------
# make_client / web_search_tools
# ---------------------------------------------------------------------------


def test_make_client_selects_protocol_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BOOKFRIEND_PROTOCOL", raising=False)
    monkeypatch.delenv("BOOKFRIEND_PROTOCOL_FALLBACK", raising=False)

    chat = make_client(provider(), model(), "chat_completions")
    assert isinstance(chat, ChatClient)
    assert chat.protocol == "chat_completions"

    responses = make_client(provider(), model(), "responses", fallback=False)
    assert isinstance(responses, ResponsesClient)

    wrapped = make_client(provider(), model(), "responses", fallback=True)
    assert isinstance(wrapped, FallbackClient)
    assert isinstance(wrapped.primary, ResponsesClient)
    assert isinstance(wrapped.fallback, ChatClient)

    # 没有显式开关时，Responses 主协议默认带 Chat Completions 兜底。
    default = make_client(provider(), model(), "responses")
    assert isinstance(default, FallbackClient)


def test_make_client_reads_protocol_and_fallback_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BOOKFRIEND_PROTOCOL", "chat_completions")
    monkeypatch.delenv("BOOKFRIEND_PROTOCOL_FALLBACK", raising=False)
    assert isinstance(make_client(provider(), model()), ChatClient)

    monkeypatch.setenv("BOOKFRIEND_PROTOCOL", "responses")
    monkeypatch.setenv("BOOKFRIEND_PROTOCOL_FALLBACK", "off")
    assert isinstance(make_client(provider(), model()), ResponsesClient)


def test_make_client_rejects_unknown_protocol(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BOOKFRIEND_PROTOCOL", raising=False)
    with pytest.raises(ValueError):
        make_client(provider(), model(), "grpc")


def test_web_search_tools_are_provider_specific() -> None:
    mimo = web_search_tools("mimo")
    assert [tool["type"] for tool in mimo] == ["web_search"]

    deepseek = web_search_tools("deepseek")
    assert [tool["type"] for tool in deepseek] == [
        "deepseek_web_search",
        "deepseek_read_url",
    ]

    with pytest.raises(ValueError):
        web_search_tools("openai")


# ---------------------------------------------------------------------------
# _parse_responses_output
# ---------------------------------------------------------------------------


def test_parse_responses_output_reads_every_item_type() -> None:
    text, reasoning, calls, finish = _parse_responses_output(
        {
            "status": "completed",
            "output": [
                {
                    "type": "reasoning",
                    "summary": [{"text": "先查"}],
                    "content": [{"text": "原文"}],
                },
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": "他死了。"}],
                },
                {
                    "type": "function_call",
                    "call_id": "call_1",
                    "name": "search_text",
                    "arguments": "{}",
                },
                {
                    "type": "function_call",
                    "id": "call_2",
                    "name": "read_chapter",
                    "arguments": '{"chapter":3}',
                },
                {"type": "function_call", "name": "", "arguments": "{}"},
                "not-a-dict",
            ],
        }
    )

    assert text == "他死了。"
    assert reasoning == "先查原文"
    assert [(call.id, call.name, call.arguments) for call in calls] == [
        ("call_1", "search_text", "{}"),
        ("call_2", "read_chapter", '{"chapter":3}'),
    ]
    assert finish == "stop"


def test_parse_responses_output_falls_back_to_output_text() -> None:
    text, _, _, _ = _parse_responses_output(
        {"status": "completed", "output": [], "output_text": "兜底正文"}
    )
    assert text == "兜底正文"

    text, _, _, _ = _parse_responses_output(
        {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "text", "text": "结构化正文"}],
                }
            ],
            "output_text": "兜底正文",
        }
    )
    assert text == "结构化正文"


def test_parse_responses_output_maps_status_to_finish_reason() -> None:
    def finish_for(status: str) -> str:
        return _parse_responses_output({"status": status, "output": []})[3]

    assert finish_for("completed") == "stop"
    assert finish_for("") == "stop"
    assert finish_for("incomplete") == "incomplete"
    assert finish_for("failed") == "failed"


# ---------------------------------------------------------------------------
# _responses_tools / _responses_input
# ---------------------------------------------------------------------------


def test_responses_tools_flattens_functions_and_drops_hosted_tools() -> None:
    converted = _responses_tools(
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
            },
            {
                "type": "function",
                "function": {"name": "   ", "description": "没有名字"},
            },
            {
                "type": "function",
                "name": "already_flat",
                "parameters": {"type": "object", "properties": {}},
            },
            {"type": "web_search", "max_keyword": 5},
            {"type": "deepseek_web_search", "name": "deepseek_web_search"},
            "not-a-dict",
        ]
    )

    assert converted == [
        {
            "type": "function",
            "name": "read_chapter",
            "description": "读一章",
            "parameters": {
                "type": "object",
                "properties": {"chapter": {"type": "integer"}},
            },
        },
        {
            "type": "function",
            "name": "already_flat",
            "parameters": {"type": "object", "properties": {}},
        },
    ]
    assert _responses_tools(None) == []


def test_responses_tools_defaults_missing_parameters() -> None:
    converted = _responses_tools(
        [{"type": "function", "function": {"name": "list_chapters"}}]
    )

    assert converted == [
        {
            "type": "function",
            "name": "list_chapters",
            "description": "",
            "parameters": {"type": "object", "properties": {}},
        }
    ]


def test_responses_input_converts_roles_and_dedupes_call_ids() -> None:
    instructions, items = _responses_input(
        [
            {"role": "system", "content": "你是书友。"},
            {"role": "system", "content": "  只查原文。  "},
            {"role": "system", "content": "   "},
            {"role": "user", "content": "谁写的？"},
            {
                "role": "assistant",
                "content": "我先查。",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "search_text",
                            "arguments": '{"pattern":"信"}',
                        },
                    },
                    {"id": "call_x", "function": {"name": "  "}},
                ],
            },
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
                    },
                    {
                        "id": "call_2",
                        "type": "function",
                        "function": {
                            "name": "read_chapter",
                            "arguments": "{}",
                        },
                    },
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call_1",
                "name": "search_text",
                "content": '{"hits":[]}',
            },
            {"role": "tool", "name": "search_text", "content": "没有 id"},
            {"role": "tool", "tool_call_id": "call_3", "content": {"ok": True}},
            "not-a-dict",
        ]
    )

    assert instructions == "你是书友。\n\n只查原文。"
    assert items == [
        {"role": "user", "content": "谁写的？"},
        {"role": "assistant", "content": "我先查。"},
        {
            "type": "function_call",
            "call_id": "call_1",
            "name": "search_text",
            "arguments": '{"pattern":"信"}',
            "id": "call_1",
        },
        {
            "type": "function_call",
            "call_id": "call_2",
            "name": "read_chapter",
            "arguments": "{}",
            "id": "call_2",
        },
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"hits":[]}',
        },
        {
            "type": "function_call_output",
            "call_id": "call_3",
            "output": '{"ok": true}',
        },
    ]


# ---------------------------------------------------------------------------
# _reasoning_tokens / _cached_tokens / _headers
# ---------------------------------------------------------------------------


def test_reasoning_tokens_reads_every_provider_field_name() -> None:
    assert _reasoning_tokens({"output_tokens_details": {"reasoning_tokens": 5}}) == 5
    assert (
        _reasoning_tokens({"completion_tokens_details": {"reasoning_tokens": 6}})
        == 6
    )
    assert _reasoning_tokens({"reasoning_tokens": 7}) == 7
    assert _reasoning_tokens({"output_tokens_details": "不是对象"}) == 0
    assert _reasoning_tokens({}) == 0


def test_cached_tokens_reads_every_provider_field_name() -> None:
    assert _cached_tokens({"input_tokens_details": {"cached_tokens": 1}}) == 1
    assert _cached_tokens({"prompt_tokens_details": {"cached_tokens": 2}}) == 2
    assert _cached_tokens({"prompt_cache_hit_tokens": 3}) == 3
    assert _cached_tokens({"cached_tokens": 4}) == 4
    assert _cached_tokens({"cache_read_input_tokens": 5}) == 5
    assert _cached_tokens({"input_tokens_details": "不是对象"}) == 0
    assert _cached_tokens({"prompt_tokens": 100}) == 0


def test_headers_carry_api_key_only_for_mimo() -> None:
    mimo = _headers(provider("mimo"))
    assert mimo["api-key"] == "test-key"
    assert mimo["Authorization"] == "Bearer test-key"

    deepseek = _headers(provider("deepseek"))
    assert "api-key" not in deepseek
    assert deepseek["Authorization"] == "Bearer test-key"


def test_chat_client_sends_api_key_header_only_for_mimo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[Any] = []
    patch_urlopen(
        monkeypatch,
        FakeHTTPResponse(
            payload={
                "choices": [{"message": {"content": "好。"}, "finish_reason": "stop"}]
            }
        ),
        requests,
    )

    ChatClient(provider("mimo"), model()).chat([{"role": "user", "content": "q"}])
    ChatClient(provider("deepseek"), model()).chat(
        [{"role": "user", "content": "q"}]
    )

    mimo_headers = request_headers(requests[0])
    deepseek_headers = request_headers(requests[1])
    assert mimo_headers["api-key"] == "test-key"
    assert "api-key" not in deepseek_headers
    assert deepseek_headers["authorization"] == "Bearer test-key"

def test_stream_cancel_check_stops_after_partial_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = [
        sse({"type": "response.output_text.delta", "delta": "a"}) + "\n",
        sse({"type": "response.output_text.delta", "delta": "b"}) + "\n",
    ]
    patch_urlopen(monkeypatch, FakeHTTPResponse(lines=lines))
    client = ResponsesClient(provider(), model())
    state = {"stop": False}

    def on_delta(text: str) -> None:
        state["stop"] = True

    with pytest.raises(LLMError) as exc_info:
        client.chat(
            [{"role": "user", "content": "q"}],
            on_delta=on_delta,
            cancel_check=lambda: state["stop"],
        )

    assert exc_info.value.kind == "cancelled"
    assert exc_info.value.emitted is True


def _http_error(code: int, detail: str = "boom") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://example.test/v1/responses",
        code,
        "error",
        {},
        io.BytesIO(detail.encode("utf-8")),
    )


def test_http_429_retries_and_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Any] = []

    def fake_urlopen(request: Any, *args: Any, **kwargs: Any) -> Any:
        calls.append(request)
        if len(calls) == 1:
            raise _http_error(429, "slow down")
        return FakeHTTPResponse(
            payload={
                "choices": [
                    {
                        "message": {"content": "ok"},
                        "finish_reason": "stop",
                    }
                ]
            }
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr("novel_harness.llm.time.sleep", lambda *_: None)

    result = ChatClient(provider(max_retries=2), model()).chat(
        [{"role": "user", "content": "q"}]
    )

    assert result.content == "ok"
    assert len(calls) == 2


def test_http_400_does_not_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Any] = []

    def fake_urlopen(request: Any, *args: Any, **kwargs: Any) -> Any:
        calls.append(request)
        raise _http_error(400, "bad request")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    with pytest.raises(LLMError) as exc_info:
        ChatClient(provider(max_retries=3), model()).chat(
            [{"role": "user", "content": "q"}]
        )

    assert exc_info.value.kind == "request_error"
    assert len(calls) == 1


def test_stream_skips_malformed_sse_and_keeps_valid_deltas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = [
        "data: {not json\n",
        sse(
            {
                "choices": [
                    {"delta": {"content": "好"}, "finish_reason": None}
                ]
            }
        )
        + "\n",
        sse(
            {
                "choices": [{"delta": {}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1},
            }
        )
        + "\n",
        "data: [DONE]\n",
    ]
    patch_urlopen(monkeypatch, FakeHTTPResponse(lines=lines))
    emitted: list[str] = []

    result = ChatClient(provider(), model()).chat(
        [{"role": "user", "content": "q"}],
        on_delta=emitted.append,
    )

    assert emitted == ["好"]
    assert result.content == "好"
    assert result.finish_reason == "stop"


class SilentHTTPResponse:
    """A stream that sends no bytes until the watchdog closes the socket."""

    def __init__(self) -> None:
        self._closed = False

    def __enter__(self) -> "SilentHTTPResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        self._closed = True

    def isclosed(self) -> bool:
        return self._closed

    def close(self) -> None:
        self._closed = True

    def __iter__(self):
        while not self._closed:
            time.sleep(0.01)
        raise OSError("socket closed")


def test_silent_stream_cancel_closes_the_socket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_urlopen(monkeypatch, SilentHTTPResponse())
    started = time.monotonic()

    with pytest.raises(LLMError) as exc_info:
        ChatClient(provider(), model()).chat(
            [{"role": "user", "content": "q"}],
            on_delta=lambda _: None,
            cancel_check=lambda: time.monotonic() - started > 0.2,
        )

    assert exc_info.value.kind == "cancelled"
    assert exc_info.value.emitted is False
    assert time.monotonic() - started < 3
