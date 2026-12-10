from __future__ import annotations

from bookfriend.evidence import (
    EvidenceSpan,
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


def test_mark_quoted_tolerates_terminal_punctuation() -> None:
    spans = spans_from_tool_trace(
        [
            {
                "tool": "search_text",
                "args": {"pattern": "杨康"},
                "observation": {
                    "hits": [
                        {
                            "chapter": 37,
                            "line": 83,
                            "title": "第36章 大军西征",
                            "text": (
                                "杨康设毒计害死江南五怪，到头来却沾上了"
                                "南希仁的毒血，当真报应不爽，身上都感到"
                                "一阵寒意。"
                            ),
                        }
                    ]
                },
            }
        ]
    )

    marked = mark_quoted(
        spans,
        ["杨康设毒计害死江南五怪，到头来却沾上了南希仁的毒血，当真报应不爽。"],
    )

    assert marked[0].kind == "quoted"
    assert marked[0].start == 83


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


def test_mark_quoted_points_read_citation_at_numbered_quote_line() -> None:
    spans = spans_from_tool_trace(
        [
            {
                "tool": "read_chapter",
                "args": {"chapter": 1, "start": 140},
                "observation": {
                    "chapter": 1,
                    "start": 140,
                    "end": 142,
                    "text": (
                        "  140\t黄蓉哭了一阵。\n"
                        "  141\t洪七公道：“今日事急，弟子不得不卸此重担。”\n"
                        "  142\t黄蓉依言跪下。"
                    ),
                },
            }
        ]
    )

    marked = mark_quoted(spans, ["今日事急，弟子不得不卸此重担"])

    assert len(marked) == 1
    assert marked[0].kind == "quoted"
    assert marked[0].start == 141
    assert "今日事急" in marked[0].text


def test_citations_dedupe_quoted_spans_on_same_line() -> None:
    spans = [
        EvidenceSpan(1, 10, 10, "同一行的搜索片段", kind="quoted"),
        EvidenceSpan(1, 10, 10, "同一行的整段原文", kind="quoted"),
    ]

    citations = citations_from_spans(spans)

    assert len(citations) == 1
    assert citations[0]["text"] == "同一行的搜索片段"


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
