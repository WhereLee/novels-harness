from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from bookfriend.agent import BookFriendAgent
from bookfriend.usage import Usage
from novel_harness.config import ModelSpec, ProviderConfig
from bookfriend.harness.llm.compat import LLMResponse


class FakeBook:
    name = "测试书"
    title = "测试书"

    def full_text(self) -> str:
        return "第一章\n他在铁枪庙里中了蛇毒。\n"

    def describe(self) -> dict[str, Any]:
        return {"book": self.title, "chapters": [{"seq": 1, "title": "第一章"}]}


class ScriptedClient:
    def __init__(self, responses: list[Any] | None = None):
        self._responses = list(responses or [])
        self.calls: list[list[dict[str, Any]]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResponse:
        self.calls.append(messages)
        if not self._responses:
            raise AssertionError("脚本里的回复用完了")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def answer(content: str, *, prompt_tokens: int = 12) -> LLMResponse:
    return LLMResponse(
        content=content,
        tool_calls=[],
        annotations=[],
        prompt_tokens=prompt_tokens,
        completion_tokens=4,
        finish_reason="stop",
    )


def make_agent(client: Any | None = None, **kwargs: Any) -> BookFriendAgent:
    provider = ProviderConfig(
        name="fake",
        api_key="",
        base_url="http://127.0.0.1",
        timeout=1,
        max_retries=1,
        max_output_tokens=1024,
    )
    model = ModelSpec(alias="fake", provider="fake", model="fake")
    return BookFriendAgent(
        FakeBook(),  # type: ignore[arg-type]
        provider,
        model,
        client=client if client is not None else ScriptedClient(),
        **kwargs,
    )


# ---------------------------------------------------------------------------
# _run_research
# ---------------------------------------------------------------------------


def test_run_research_refuses_when_already_at_max_depth() -> None:
    client = ScriptedClient([answer("不该被调用")])
    agent = make_agent(client, depth=1, max_depth=1)

    result = agent._run_research("他为什么留在铁枪庙？")

    assert result["available"] is False
    assert result.get("note")
    assert "brief" not in result
    assert client.calls == []


def test_run_research_returns_brief_and_folds_usage_into_parent() -> None:
    client = ScriptedClient([answer("他在铁枪庙里中了蛇毒。", prompt_tokens=25)])
    agent = make_agent(client, depth=0, max_depth=1)
    parent = Usage(prompt_tokens=5, completion_tokens=1, llm_calls=0)

    result = agent._run_research("他为什么留在铁枪庙？", "只看中毒那几行", parent)

    assert result["status"] == "ok"
    assert "铁枪庙" in result["brief"]
    assert isinstance(result["tool_trace"], list)
    assert isinstance(result["usage"], dict)
    assert result["usage"]["llm_calls"] >= 1
    assert parent.prompt_tokens == 5 + result["usage"]["prompt_tokens"]
    assert parent.completion_tokens == 1 + result["usage"]["completion_tokens"]
    assert parent.llm_calls == result["usage"]["llm_calls"]


def test_run_research_without_parent_usage_still_returns_a_brief() -> None:
    client = ScriptedClient([answer("研究简报正文")])
    agent = make_agent(client, depth=0, max_depth=1)

    result = agent._run_research("问题")

    assert result["brief"] == "研究简报正文"
    assert result["status"] == "ok"


# ---------------------------------------------------------------------------
# _summarize
# ---------------------------------------------------------------------------


def test_summarize_falls_back_when_there_is_nothing_to_compress() -> None:
    client = ScriptedClient([answer("不该被调用")])
    agent = make_agent(client)

    summary, mode, error, _ = agent._summarize(
        [{"role": "user", "content": "   "}], Usage()
    )

    assert mode == "fallback"
    assert summary
    assert error
    assert client.calls == []


def test_summarize_uses_the_model_summary_when_it_answers() -> None:
    client = ScriptedClient([answer("这是压缩后的摘要。")])
    agent = make_agent(client)
    usage = Usage()

    summary, mode, error, _ = agent._summarize(
        [{"role": "user", "content": "他为什么留在铁枪庙？"}], usage
    )

    assert mode == "model"
    assert summary == "这是压缩后的摘要。"
    assert error == ""
    assert usage.llm_calls == 1


def test_summarize_falls_back_without_raising_when_the_model_explodes() -> None:
    client = ScriptedClient([RuntimeError("连接断了")])
    agent = make_agent(client)

    summary, mode, error, _ = agent._summarize(
        [{"role": "user", "content": "他为什么留在铁枪庙？"}], Usage()
    )

    assert mode == "fallback"
    assert summary
    assert error


def test_summarize_falls_back_when_the_model_returns_nothing() -> None:
    client = ScriptedClient([answer("   ")])
    agent = make_agent(client)

    summary, mode, error, _ = agent._summarize(
        [{"role": "user", "content": "问题"}], Usage()
    )

    assert mode == "fallback"
    assert summary
    assert error


def test_summarize_falls_back_when_the_model_refuses() -> None:
    client = ScriptedClient([answer("这个请求我无法提供帮助。")])
    agent = make_agent(client)

    _, mode, _, _ = agent._summarize(
        [{"role": "user", "content": "问题"}], Usage()
    )

    assert mode == "fallback"


# ---------------------------------------------------------------------------
# _select_memory_anchors / _format_memory_anchors
# ---------------------------------------------------------------------------


def test_select_memory_anchors_keeps_only_matching_questions() -> None:
    old_messages = [
        {"role": "user", "content": "他  为什么 留在铁枪庙？"},
        {"role": "assistant", "content": "因为……"},
        {"role": "user", "content": "那他后来去了哪里？"},
    ]
    anchors = {
        "他 为什么 留在铁枪庙？": ["- 第 3 章 第 5 行：中毒"],
        "他最后去了哪里？": ["- 第 9 章 第 2 行：北上"],
    }

    selected = BookFriendAgent._select_memory_anchors(old_messages, anchors)

    assert selected == ["- 第 3 章 第 5 行：中毒"]


def test_select_memory_anchors_takes_everything_when_nothing_matches() -> None:
    old_messages = [{"role": "user", "content": "完全无关的问题"}]
    anchors = {"别的问题": ["- 第 1 章 第 1 行：A", "- 第 2 章 第 2 行：B"]}

    selected = BookFriendAgent._select_memory_anchors(old_messages, anchors)

    assert sorted(selected) == ["- 第 1 章 第 1 行：A", "- 第 2 章 第 2 行：B"]


def test_select_memory_anchors_returns_nothing_without_anchor_map() -> None:
    old_messages = [{"role": "user", "content": "问题"}]

    assert BookFriendAgent._select_memory_anchors(old_messages, None) == []
    assert BookFriendAgent._select_memory_anchors(old_messages, {}) == []


def test_format_memory_anchors_prefixes_and_truncates_lines() -> None:
    block = BookFriendAgent._format_memory_anchors(
        ["第 3 章 第 5 行：中毒", "甲" * 500]
    )

    lines = block.splitlines()
    assert lines[0] == "[记忆锚点]"
    assert lines[1].startswith("- ")
    assert all(line.startswith("- ") for line in lines[1:])
    assert all(len(line) <= 120 for line in lines[1:])


def test_format_memory_anchors_caps_at_eight_lines() -> None:
    block = BookFriendAgent._format_memory_anchors([f"锚点{i}" for i in range(20)])

    assert len(block.splitlines()) - 1 == 8


def test_format_memory_anchors_caps_total_length() -> None:
    block = BookFriendAgent._format_memory_anchors(["甲" * 500 for _ in range(20)])

    body = "\n".join(block.splitlines()[1:])
    assert body
    assert len(body) <= 800
    assert len(block.splitlines()) - 1 < 8


def test_format_memory_anchors_returns_empty_for_nothing() -> None:
    assert BookFriendAgent._format_memory_anchors(None) == ""
    assert BookFriendAgent._format_memory_anchors([]) == ""
    assert BookFriendAgent._format_memory_anchors(["   ", ""]) == ""


# ---------------------------------------------------------------------------
# _transcript
# ---------------------------------------------------------------------------


def test_transcript_keeps_head_and_tail_when_truncating() -> None:
    messages = [
        {"role": "user", "content": "甲" * 500},
        {"role": "assistant", "content": "乙" * 500},
        {"role": "user", "content": "丙" * 500},
    ]
    full = BookFriendAgent._transcript(messages, max_chars=10_000)

    trimmed = BookFriendAgent._transcript(messages, max_chars=200)

    assert len(trimmed) < len(full)
    assert trimmed.startswith(full[:50])
    assert trimmed.endswith(full[-100:])
    assert "中间省略" in trimmed


def test_transcript_truncates_each_message() -> None:
    text = BookFriendAgent._transcript(
        [{"role": "user", "content": "甲" * 100}], per_message=10
    )

    assert text.startswith("user: ")
    assert text.endswith("…")
    assert len(text) < 30


def test_transcript_includes_tool_calls_and_serializes_structured_content() -> None:
    with_tools = BookFriendAgent._transcript(
        [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": "1", "function": {"name": "search_text"}}],
            }
        ]
    )
    structured = BookFriendAgent._transcript([{"role": "user", "content": [{"a": 1}]}])
    unknown_role = BookFriendAgent._transcript([{"content": "正文"}])

    assert "tool_calls" in with_tools
    assert "search_text" in with_tools
    assert '{"a": 1}' in structured
    assert unknown_role.startswith("unknown: ")


def test_transcript_skips_messages_without_text() -> None:
    assert BookFriendAgent._transcript([{"role": "user", "content": "  "}]) == ""


# ---------------------------------------------------------------------------
# _tool_label / _tool_detail / _tool_result
# ---------------------------------------------------------------------------


def test_tool_label_covers_every_tool_branch() -> None:
    label = BookFriendAgent._tool_label

    assert "信" in label("search_text", {"pattern": "信"})
    assert label("search_text", {}) != label("search_text", {"pattern": "信"})
    assert "7" in label("read_chapter", {"chapter": 7})
    assert label("read_chapter", {}) != label("read_chapter", {"chapter": 7})
    assert label("list_chapters", {})
    assert label("stats", {})
    assert label("book_memory", {})
    assert "线索" in label("wiki_search", {"query": "线索"})
    assert label("wiki_search", {}) != label("wiki_search", {"query": "线索"})
    assert label("wiki_get", {})
    assert label("web_search", {})
    assert label("research", {})
    assert label("ask_user", {})
    assert label("update_reading_profile", {})
    assert "mystery_tool" in label("mystery_tool", {})


def test_tool_detail_only_describes_search_and_read() -> None:
    detail = BookFriendAgent._tool_detail

    assert "12" in detail("search_text", {"chapter": 12})
    assert detail("search_text", {}) != detail("search_text", {"chapter": 12})
    assert "3" in detail("read_chapter", {"start": 3, "end": 9})
    assert "9" in detail("read_chapter", {"start": 3, "end": 9})
    assert "3" in detail("read_chapter", {"start": 3})
    assert detail("read_chapter", {}) == ""
    assert detail("list_chapters", {}) == ""
    assert detail("book_memory", {"kind": "all"}) == ""


def test_tool_result_reports_errors_and_non_dict_observations() -> None:
    detail, status = BookFriendAgent._tool_result("search_text", "不是字典")
    assert status == "done"
    assert detail

    detail, status = BookFriendAgent._tool_result(
        "search_text", {"error": "pattern 不能为空"}
    )
    assert status == "error"
    assert "pattern 不能为空" in detail


def test_tool_result_describes_search_read_and_listing() -> None:
    search_detail, search_status = BookFriendAgent._tool_result(
        "search_text", {"total": 5, "hits": [{"chapter": 1}, {"chapter": 2}]}
    )
    assert search_status == "done"
    assert "5" in search_detail
    assert "2" in search_detail

    read_detail, _ = BookFriendAgent._tool_result(
        "read_chapter", {"chapter": 4, "start": 10, "end": 20}
    )
    assert "4" in read_detail and "10" in read_detail and "20" in read_detail
    assert (
        BookFriendAgent._tool_result("read_chapter", {})[0]
        != read_detail
    )

    list_detail, _ = BookFriendAgent._tool_result(
        "list_chapters", {"chapters": [{"seq": 1}, {"seq": 2}, {"seq": 3}]}
    )
    assert "3" in list_detail
    assert (
        BookFriendAgent._tool_result("list_chapters", {})[0] != list_detail
    )

    stats_detail, _ = BookFriendAgent._tool_result(
        "stats", {"total": 9, "by_chapter": [{"chapter": 1}]}
    )
    assert "9" in stats_detail and "1" in stats_detail


def test_tool_result_describes_memory_wiki_and_research() -> None:
    unavailable, _ = BookFriendAgent._tool_result(
        "book_memory", {"available": False}
    )
    assert unavailable
    assert (
        BookFriendAgent._tool_result("book_memory", {"results": [1, 2]})[0]
        != unavailable
    )
    assert BookFriendAgent._tool_result("book_memory", {})[0] != unavailable

    assert BookFriendAgent._tool_result("wiki_search", {"available": False})[0]
    assert "2" in BookFriendAgent._tool_result(
        "wiki_search", {"results": [1, 2]}
    )[0]
    assert BookFriendAgent._tool_result("wiki_search", {})[0]
    assert BookFriendAgent._tool_result("wiki_get", {"available": False})[0]
    assert BookFriendAgent._tool_result("wiki_get", {"available": True})[0]

    research_detail, _ = BookFriendAgent._tool_result("research", {"status": "ok"})
    assert "ok" in research_detail
    assert BookFriendAgent._tool_result("research", {})[0] != research_detail


def test_tool_result_describes_profile_ask_and_web() -> None:
    updated, _ = BookFriendAgent._tool_result(
        "update_reading_profile", {"updated": True, "version": 3}
    )
    assert "3" in updated
    skipped, _ = BookFriendAgent._tool_result(
        "update_reading_profile", {"updated": False, "note": "当前模式只读"}
    )
    assert "当前模式只读" in skipped
    assert (
        BookFriendAgent._tool_result("update_reading_profile", {"updated": False})[0]
        != skipped
    )

    assert BookFriendAgent._tool_result("ask_user", {"ask": {}})[0]
    assert "4" in BookFriendAgent._tool_result(
        "web_search", {"sources": [1, 2, 3, 4]}
    )[0]
    assert BookFriendAgent._tool_result("unknown_tool", {})[0]


# ---------------------------------------------------------------------------
# _observe_usage / _context_chars / _dedupe_paragraphs / _strip_sycophantic_opener
# ---------------------------------------------------------------------------


def test_observe_usage_ignores_responses_without_prompt_tokens() -> None:
    agent = make_agent()
    before = agent.estimator.calibration

    value = agent._observe_usage(100.0, SimpleNamespace(prompt_tokens=0))

    assert agent.estimator.calibration == before
    assert value == round(before, 4)


def test_observe_usage_calibrates_the_estimator_upwards() -> None:
    agent = make_agent()
    before = agent.estimator.calibration

    value = agent._observe_usage(100.0, SimpleNamespace(prompt_tokens=160))

    assert agent.estimator.calibration > before
    assert value == round(agent.estimator.calibration, 4)


def test_observe_usage_ignores_empty_estimates() -> None:
    agent = make_agent()
    before = agent.estimator.calibration

    agent._observe_usage(0.0, SimpleNamespace(prompt_tokens=500))

    assert agent.estimator.calibration == before


def test_context_chars_counts_content_and_tool_calls() -> None:
    messages = [
        {"role": "user", "content": "abc"},
        {"role": "assistant", "content": [{"a": 1}]},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1"}]},
        {"role": "assistant"},
    ]
    expected = (
        len("abc")
        + len(json.dumps([{"a": 1}], ensure_ascii=False))
        + len(json.dumps([{"id": "1"}], ensure_ascii=False))
    )

    assert BookFriendAgent._context_chars(messages) == expected
    assert BookFriendAgent._context_chars([]) == 0


def test_dedupe_paragraphs_removes_repeated_long_paragraphs() -> None:
    long_paragraph = "甲" * 100
    short = "短段落"

    result = BookFriendAgent._dedupe_paragraphs(
        f"{long_paragraph}\n\n{long_paragraph}\n\n{short}\n\n{short}"
    )

    assert result == f"{long_paragraph}\n\n{short}\n\n{short}"


def test_dedupe_paragraphs_ignores_whitespace_runs() -> None:
    base = "甲" * 50 + " " + "乙" * 50

    result = BookFriendAgent._dedupe_paragraphs(
        f"{base}\n\n{'甲' * 50}   \t  {'乙' * 50}"
    )

    assert result == base


def test_dedupe_paragraphs_strips_surrounding_blank_lines() -> None:
    assert BookFriendAgent._dedupe_paragraphs("\n\n只有一段\n\n") == "只有一段"


def test_strip_sycophantic_opener_removes_the_leading_agreement() -> None:
    strip = BookFriendAgent._strip_sycophantic_opener

    assert strip("你说得对，我改一下。") == "我改一下。"
    assert strip("你说得没错：确实如此。") == "确实如此。"
    assert strip("**你说得对**，我改一下。") == "我改一下。"
    assert strip("你说得对 我改一下。") == "我改一下。"


def test_strip_sycophantic_opener_keeps_text_it_would_empty_out() -> None:
    strip = BookFriendAgent._strip_sycophantic_opener

    assert strip("你说得对") == "你说得对"
    assert strip("你说得对，") == "你说得对，"


def test_strip_sycophantic_opener_leaves_normal_answers_alone() -> None:
    text = "他在铁枪庙里中了蛇毒，这一点原文写得很清楚。"

    assert BookFriendAgent._strip_sycophantic_opener(text) == text
