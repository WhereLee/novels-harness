from __future__ import annotations

import time
from typing import Any

import pytest

from novel_harness.llm import (
    LLMError,
    LLMResponse,
    ResilientClient,
    _CircuitBreaker,
    llm_counters,
    make_resilient_client,
)
from novel_harness.config import ModelSpec, ProviderConfig


def response(text: str = "ok") -> LLMResponse:
    return LLMResponse(
        content=text,
        tool_calls=[],
        annotations=[],
        prompt_tokens=1,
        completion_tokens=1,
        finish_reason="stop",
    )


class FakeClient:
    protocol = "fake"

    def __init__(
        self,
        *,
        result: LLMResponse | None = None,
        error: LLMError | None = None,
    ):
        self.result = result or response()
        self.error = error
        self.calls = 0

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResponse:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.result


def test_primary_failure_uses_fallback() -> None:
    primary = FakeClient(error=LLMError("timeout", kind="timeout"))
    fallback = FakeClient(result=response("fallback"))
    client = ResilientClient(
        primary,
        fallback,
        primary_key="p/m",
        fallback_key="f/m",
        breaker=_CircuitBreaker(threshold=3, cooldown_s=60),
    )

    result = client.chat([{"role": "user", "content": "hi"}])

    assert result.content == "fallback"
    assert primary.calls == 1
    assert fallback.calls == 1
    assert client.last_protocol == "fake"
    assert "timeout" in client.last_fallback_reason
    assert llm_counters()["fallback_success"] >= 1


def test_emitted_primary_error_does_not_fallback() -> None:
    primary = FakeClient(error=LLMError("cut", emitted=True, kind="network"))
    fallback = FakeClient()
    client = ResilientClient(
        primary,
        fallback,
        primary_key="p/emitted",
        fallback_key="f/m",
        breaker=_CircuitBreaker(threshold=1, cooldown_s=60),
    )

    with pytest.raises(LLMError):
        client.chat([{"role": "user", "content": "hi"}])
    assert fallback.calls == 0


def test_open_circuit_skips_primary() -> None:
    primary = FakeClient(error=LLMError("down", kind="unavailable"))
    fallback = FakeClient(result=response("fallback"))
    breaker = _CircuitBreaker(threshold=1, cooldown_s=60)
    client = ResilientClient(
        primary,
        fallback,
        primary_key="p/open",
        fallback_key="f/m",
        breaker=breaker,
    )

    first = client.chat([{"role": "user", "content": "hi"}])
    second = client.chat([{"role": "user", "content": "hi"}])

    assert first.content == "fallback"
    assert second.content == "fallback"
    assert primary.calls == 1
    assert fallback.calls == 2
    assert "circuit_open" in client.last_fallback_reason


def test_circuit_allows_probe_after_cooldown() -> None:
    breaker = _CircuitBreaker(threshold=1, cooldown_s=0.01)
    assert breaker.allow() is True
    breaker.failure()
    assert breaker.allow() is False
    time.sleep(0.02)
    assert breaker.allow() is True
    breaker.success()
    assert breaker.allow() is True


def test_make_resilient_client_without_alias_returns_primary() -> None:
    provider = ProviderConfig(
        name="fake",
        api_key="x",
        base_url="https://example.test/v1",
        timeout=10,
        max_retries=1,
        max_output_tokens=100,
    )
    model = ModelSpec("fake", "fake", "fake")
    client = make_resilient_client(provider, model, "")
    assert not isinstance(client, ResilientClient)
