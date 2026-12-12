"""Evidence span helpers remain covered after agent-only tests were removed."""

from __future__ import annotations

from bookfriend.evidence import (
    citations_from_spans,
    mark_quoted,
    spans_from_observation,
    spans_from_tool_trace,
)


def test_read_and_search_observations_produce_spans() -> None:
    read = spans_from_observation(
        "read_chapter",
        {"chapter": 3, "start": 10},
        {"start": 12, "end": 20, "text": "原文段落", "title": "第三章"},
    )
    assert len(read) == 1
    assert read[0].chapter == 3
    assert read[0].start == 12
    assert read[0].end == 20
    assert read[0].kind == "read"
    assert read[0].title == "第三章"

    search = spans_from_observation(
        "search_text",
        {"query": "x"},
        {
            "hits": [
                {"chapter": 1, "line": 5, "text": "命中"},
                {"chapter": 0, "line": 2, "text": "缺章"},
                {"chapter": 2, "line": 3, "text": ""},
            ]
        },
    )
    assert [(span.chapter, span.start, span.kind) for span in search] == [
        (1, 5, "search")
    ]

    assert spans_from_observation("web_search", {}, {"hits": []}) == []


def test_tool_trace_flattens_only_original_text_tools() -> None:
    spans = spans_from_tool_trace(
        [
            {
                "tool": "read_chapter",
                "args": {"chapter": 1, "start": 1},
                "observation": {"text": "第一行", "start": 1},
            },
            {"tool": "ask_user", "args": {}, "observation": {"ok": True}},
            {
                "tool": "search_text",
                "args": {},
                "observation": {"hits": [{"chapter": 2, "line": 7, "text": "命中"}]},
            },
        ]
    )
    assert [(span.chapter, span.kind) for span in spans] == [
        (1, "read"),
        (2, "search"),
    ]


def test_mark_quoted_marks_contained_quote_and_keeps_others() -> None:
    spans = spans_from_observation(
        "read_chapter",
        {"chapter": 1},
        {"text": "张三走进房间。李四离开。", "start": 1, "end": 2},
    )

    marked = mark_quoted(spans, ["张三走进房间。"])
    assert len(marked) == 1
    assert marked[0].kind == "quoted"

    untouched = mark_quoted(spans, ["王五没有出现。"])
    assert untouched[0].kind == "read"


def test_citations_dedup_and_truncate() -> None:
    span = spans_from_observation(
        "read_chapter",
        {"chapter": 1},
        {"text": "很长的一段原文文字", "start": 1, "end": 1},
    )[0]

    citations = citations_from_spans([span, span])
    assert len(citations) == 1
    assert citations[0]["quote_hash"]

    limited = citations_from_spans([span], text_limit=5, limit=1)
    assert len(limited[0]["text"]) == 5
    assert limited[0]["text"].endswith("…")
