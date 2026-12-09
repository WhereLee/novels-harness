from __future__ import annotations

from bookfriend.agent import (
    _NO_ORIGINAL_RE,
    _NO_TOOL_REQUEST_RE,
    _requested_char_limit,
)


def test_no_tool_request_matches_full_disable_requests() -> None:
    for text in (
        "不要用工具，直接说你的判断。",
        "只按前一轮已经查到的内容回答。",
        "不查新资料。",
    ):
        assert _NO_TOOL_REQUEST_RE.search(text), text


def test_no_tool_request_does_not_disable_map_lookup() -> None:
    for text in (
        "不要查了，直接说你的判断。",
        "用阅读地图查这一章，不要查原文。",
        "这里不查资料不知道。",
        "我们查一下原文吧。",
    ):
        assert not _NO_TOOL_REQUEST_RE.search(text), text


def test_no_original_request_is_detected() -> None:
    for text in (
        "用阅读地图查这一章，不要查原文。",
        "不要读原文，只看卡片。",
    ):
        assert _NO_ORIGINAL_RE.search(text), text


def test_requested_char_limit() -> None:
    assert _requested_char_limit("控制在 600 字内") == 600
    assert _requested_char_limit("回答 1500 字以内") == 1500
    assert _requested_char_limit("用两三句话给判断") == 250
    assert _requested_char_limit("只回答一句话") == 100
    assert _requested_char_limit("第19章讲了什么") is None



