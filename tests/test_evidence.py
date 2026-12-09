from __future__ import annotations

from bookfriend.evidence import (
    citations_from_spans,
    mark_quoted,
    normalize_quote,
    spans_from_observation,
    spans_from_tool_trace,
)
from bookfriend.agent import BookFriendAgent


def test_normalize_quote_ignores_whitespace_and_marks() -> None:
    assert normalize_quote(' “他 说：\n你好” ') == "他说：你好"


def test_spans_from_read_and_search_observation() -> None:
    read = spans_from_observation(
        "read_chapter",
        {"chapter": 3, "start": 10},
        {"chapter": 3, "start": 10, "end": 20, "title": "第三章", "text": "原文"},
    )
    search = spans_from_observation(
        "search_text",
        {"pattern": "铁枪庙"},
        {
            "hits": [
                {"chapter": 35, "line": 12, "title": "第35章", "text": "铁枪庙"},
                {"chapter": 35, "line": 18, "title": "第35章", "text": "杨康"},
            ]
        },
    )

    assert len(read) == 1 and read[0].kind == "read"
    assert [span.start for span in search] == [12, 18]
    assert search[0].kind == "search"


def test_spans_from_tool_trace_ignores_non_text_tools() -> None:
    spans = spans_from_tool_trace(
        [
            {"tool": "list_chapters", "args": {}, "observation": {"chapters": []}},
            {
                "tool": "read_chapter",
                "args": {"chapter": 1, "start": 1},
                "observation": {"chapter": 1, "end": 2, "text": "正文"},
            },
        ]
    )

    assert len(spans) == 1


def test_mark_quoted_only_marks_spans_containing_the_quote() -> None:
    spans = spans_from_tool_trace(
        [
            {
                "tool": "read_chapter",
                "args": {"chapter": 1, "start": 1},
                "observation": {
                    "chapter": 1,
                    "end": 2,
                    "text": "他早已自恨当年太过心急躁怒。",
                },
            }
        ]
    )

    marked = mark_quoted(spans, ["自恨当年太过心急躁怒"])
    unmarked = mark_quoted(spans, ["完全不存在的句子"])

    assert marked[0].kind == "quoted"
    assert unmarked[0].kind == "read"


def test_citations_from_spans_deduplicates_and_limits() -> None:
    spans = spans_from_tool_trace(
        [
            {
                "tool": "search_text",
                "args": {"pattern": "a"},
                "observation": {
                    "hits": [
                        {"chapter": 1, "line": 1, "text": "甲"},
                        {"chapter": 1, "line": 1, "text": "甲"},
                        {"chapter": 1, "line": 2, "text": "乙"},
                    ]
                },
            }
        ]
    )

    citations = citations_from_spans(spans, limit=1)

    assert len(citations) == 1
    assert citations[0]["chapter"] == 1


def test_agent_keeps_real_but_unread_quotes() -> None:
    class FakeBook:
        def full_text(self) -> str:
            return "他早已自恨当年太过心急躁怒，重罚了四名无辜的弟子。"

    agent = BookFriendAgent.__new__(BookFriendAgent)
    agent.book = FakeBook()  # type: ignore[assignment]

    # The quote is real but was not in an observed span: keep it.
    assert agent._unverified_quotes('原文说“他早已自恨当年太过心急躁怒”。') == []
    # A fabricated quote is still removed/marked.
    assert agent._unverified_quotes('原文说“从来没有把弟子的死活放在心上”。') == [
        "从来没有把弟子的死活放在心上"
    ]
