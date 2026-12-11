from __future__ import annotations

import json
from typing import Any

from bookfriend.usage import Usage
from bookfriend.verify import AnswerVerifier
from bookfriend.harness.llm.compat import LLMResponse, ToolCall


class ScriptedClient:
    """Returns one scripted response per chat call and records every request."""

    def __init__(self, responses: list[LLMResponse]):
        self._responses = list(responses)
        self.calls: list[tuple[list[dict[str, Any]], dict[str, Any]]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResponse:
        self.calls.append(([dict(message) for message in messages], dict(kwargs)))
        if not self._responses:
            raise AssertionError("脚本里的回复用完了")
        return self._responses.pop(0)

    @property
    def last_kwargs(self) -> dict[str, Any]:
        return self.calls[-1][1]

    @property
    def last_messages(self) -> list[dict[str, Any]]:
        return self.calls[-1][0]


class RecordingTools:
    def __init__(self, observation: dict[str, Any] | None = None):
        self.observation = observation or {"total": 0, "hits": []}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, args))
        return dict(self.observation)


def answer(content: str) -> LLMResponse:
    return LLMResponse(
        content=content,
        tool_calls=[],
        annotations=[],
        prompt_tokens=10,
        completion_tokens=4,
        finish_reason="stop",
    )


def tool_call(name: str, arguments: str, call_id: str = "call_1") -> LLMResponse:
    return LLMResponse(
        content="",
        tool_calls=[ToolCall(id=call_id, name=name, arguments=arguments)],
        annotations=[],
        prompt_tokens=10,
        completion_tokens=4,
        finish_reason="tool_calls",
    )


def make_verifier(
    responses: list[LLMResponse],
    tools: RecordingTools | None = None,
) -> tuple[AnswerVerifier, ScriptedClient, RecordingTools, Usage]:
    client = ScriptedClient(responses)
    recording_tools = tools or RecordingTools()
    usage = Usage()
    verifier = AnswerVerifier(client, recording_tools, usage)  # type: ignore[arg-type]
    return verifier, client, recording_tools, usage


def test_verify_returns_corrected_answer_and_issues_from_first_json() -> None:
    payload = {
        "issues": [
            {"claim": "信是他写的", "status": "contradicted", "evidence": "第3章"}
        ],
        "corrected_answer": "信是华筝写的。",
    }
    verifier, client, tools, usage = make_verifier(
        [answer(json.dumps(payload, ensure_ascii=False))]
    )

    result = verifier.verify("谁写的信？", "信是他写的。")

    assert result["corrected_answer"] == "信是华筝写的。"
    assert result["issues"] == payload["issues"]
    assert "error" not in result
    assert tools.calls == []
    assert usage.llm_calls == 1


def test_verify_keeps_original_answer_when_correction_is_empty() -> None:
    verifier, _, _, _ = make_verifier(
        [answer('{"issues": [], "corrected_answer": "   "}')]
    )

    result = verifier.verify("q", "原答案")

    assert result["corrected_answer"] == "原答案"
    assert result["issues"] == []


def test_verify_normalizes_non_list_issues() -> None:
    verifier, _, _, _ = make_verifier(
        [answer('{"issues": "不是数组", "corrected_answer": "改过"}')]
    )

    result = verifier.verify("q", "原答案")

    assert result["issues"] == []
    assert result["corrected_answer"] == "改过"


def test_verify_runs_tools_before_reading_the_final_json() -> None:
    verifier, client, tools, _ = make_verifier(
        [
            tool_call("search_text", '{"pattern":"信"}'),
            answer('{"issues": [], "corrected_answer": "核对过的答案"}'),
        ],
        RecordingTools({"total": 2, "hits": [{"chapter": 3, "line": 5}]}),
    )

    result = verifier.verify("谁写的信？", "原答案")

    assert tools.calls == [("search_text", {"pattern": "信"})]
    assert result["corrected_answer"] == "核对过的答案"
    roles = [message.get("role") for message in client.last_messages]
    assert "tool" in roles
    tool_message = next(
        message for message in client.last_messages if message.get("role") == "tool"
    )
    assert tool_message["tool_call_id"] == "call_1"
    assert json.loads(tool_message["content"])["total"] == 2


def test_verify_rejects_tools_outside_whitelist() -> None:
    verifier, client, tools, _ = make_verifier(
        [
            tool_call("web_search", '{"query":"信"}'),
            answer('{"issues": [], "corrected_answer": "原答案"}'),
        ],
        RecordingTools({}),
    )

    verifier.verify("谁写的信？", "原答案")

    assert tools.calls == []
    tool_message = next(
        message
        for message in client.last_messages
        if message.get("role") == "tool"
    )
    assert "不允许" in json.loads(tool_message["content"])["error"]


def test_verify_retries_after_non_json_output() -> None:
    verifier, client, tools, _ = make_verifier(
        [
            answer("我觉得没什么问题。"),
            answer('{"issues": [], "corrected_answer": "改过的答案"}'),
        ]
    )

    result = verifier.verify("q", "原答案")

    assert result["corrected_answer"] == "改过的答案"
    assert tools.calls == []
    first_messages, _ = client.calls[0]
    second_messages, _ = client.calls[1]
    assert len(second_messages) > len(first_messages)
    assert second_messages[-1]["role"] == "user"
    assert second_messages[-1]["content"] != first_messages[-1]["content"]


def test_verify_falls_back_to_a_closing_call_after_max_steps() -> None:
    verifier, client, _, _ = make_verifier(
        [
            tool_call("search_text", '{"pattern":"信"}'),
            answer('{"issues": [], "corrected_answer": "收尾时给出的答案"}'),
        ]
    )

    result = verifier.verify("q", "原答案", max_steps=1)

    assert client.last_kwargs["tools"] is None
    assert result["corrected_answer"] == "收尾时给出的答案"
    assert "error" not in result


def test_verify_reports_max_steps_when_closing_call_is_not_json() -> None:
    verifier, client, _, _ = make_verifier(
        [tool_call("search_text", '{"pattern":"信"}'), answer("还是没有 JSON")]
    )

    result = verifier.verify("q", "原答案", max_steps=1)

    assert client.last_kwargs["tools"] is None
    assert result["error"] == "max_steps"
    assert result["corrected_answer"] == "原答案"
    assert result["issues"] == []


def test_verify_stops_executing_tools_past_the_tool_budget() -> None:
    verifier, _, tools, _ = make_verifier(
        [
            tool_call("search_text", '{"pattern":"信"}'),
            answer('{"issues": [], "corrected_answer": "改过"}'),
        ]
    )

    result = verifier.verify("q", "原答案", max_steps=3, max_tool_calls=0)

    assert tools.calls == []
    assert result["corrected_answer"] == "改过"


def test_verify_accumulates_usage_for_every_call() -> None:
    verifier, _, _, usage = make_verifier(
        [
            tool_call("search_text", '{"pattern":"信"}'),
            answer('{"issues": [], "corrected_answer": "改过"}'),
        ]
    )

    verifier.verify("q", "原答案")

    assert usage.llm_calls == 2
    assert usage.prompt_tokens == 20
    assert usage.completion_tokens == 8


def test_verify_parse_returns_none_for_broken_payloads() -> None:
    assert AnswerVerifier._parse("没有大括号") is None
    assert AnswerVerifier._parse("{不是合法 JSON}") is None
    assert AnswerVerifier._parse("[1, 2, 3]") is None
    assert AnswerVerifier._parse('前缀 {"a": 1} 后缀') == {"a": 1}
