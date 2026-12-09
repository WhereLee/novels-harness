from __future__ import annotations

from bookfriend.agent import _NO_TOOL_REQUEST_RE


def test_no_tool_request_matches_explicit_requests() -> None:
    for text in (
        "只按前一轮已经查到的内容，不查新资料。",
        "不要查了，直接说你的判断。",
        "不用查，我记得你上一轮说过。",
        "不查新资料。",
        "别用工具。",
    ):
        assert _NO_TOOL_REQUEST_RE.search(text), text


def test_no_tool_request_ignores_rhetorical_phrases() -> None:
    for text in (
        "这里不查资料不知道。",
        "我们查一下原文吧。",
    ):
        assert not _NO_TOOL_REQUEST_RE.search(text), text
