from __future__ import annotations

from bookfriend.agent import (
    _NO_ORIGINAL_RE,
    _NO_TOOL_REQUEST_RE,
    _requested_char_limit,
    _step_budget_exceeded,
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
    assert _requested_char_limit("1500 字内") == 1500
    assert _requested_char_limit("用 80 字") == 80
    assert _requested_char_limit("300 字左右") == 300
    assert _requested_char_limit("10000 字内") == 10000
    assert _requested_char_limit("回答 2万字以内") == 20000
    assert _requested_char_limit("1.5 万字内") == 15000
    assert _requested_char_limit("用两三句话给判断") == 250
    assert _requested_char_limit("只回答一句话") == 100
    assert _requested_char_limit("一句话判断：这章讲了什么") == 100
    assert _requested_char_limit("第19章讲了什么") is None
    assert _requested_char_limit("第300字附近") is None
    assert _requested_char_limit("他一句话也没说") is None
    assert _requested_char_limit("这本书有 300 字") is None


def test_step_budget_exceeded() -> None:
    assert not _step_budget_exceeded(0.0, 45.0, now=44.9)
    assert _step_budget_exceeded(0.0, 45.0, now=45.0)
    assert not _step_budget_exceeded(0.0, 0.0, now=999.0)




