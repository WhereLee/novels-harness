from __future__ import annotations

import time

import pytest

from novel_harness.llm import LLMError, _request_timeout, _retry_sleep


def test_request_timeout_rejects_expired_deadline() -> None:
    with pytest.raises(LLMError) as exc_info:
        _request_timeout(time.monotonic() - 1.0, 10.0)
    assert exc_info.value.kind == "deadline"


def test_request_timeout_caps_at_remaining_deadline() -> None:
    timeout = _request_timeout(time.monotonic() + 1.0, 30.0)
    assert timeout <= 1.0
    assert timeout >= 0.5


def test_retry_sleep_is_jittered_and_bounded() -> None:
    for attempt in range(3):
        assert 0.0 <= _retry_sleep(attempt, None) <= 30.0 * 1.5
    assert _retry_sleep(10, time.monotonic() + 0.05) <= 0.05


def test_llm_error_keeps_kind() -> None:
    error = LLMError("timeout", emitted=True, kind="timeout")
    assert error.kind == "timeout"
    assert error.emitted is True
