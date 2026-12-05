from __future__ import annotations

from bookfriend.webtest import WEB_QUESTIONS


def test_webtest_questions() -> None:
    assert len(WEB_QUESTIONS) == 2
    assert "新修版" in WEB_QUESTIONS[0]
    assert "降龙十八掌" in WEB_QUESTIONS[0]
    assert "左右互搏" in WEB_QUESTIONS[1]
