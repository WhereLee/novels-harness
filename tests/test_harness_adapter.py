from __future__ import annotations

from types import SimpleNamespace

from bookfriend.harness.llm import GenerateRequest, LegacyChatAdapter


class FakeLegacyClient:
    def __init__(self, *, error: Exception | None = None):
        self.error = error
        self.messages = None
        self.cancel_check = None

    def chat(self, messages, **kwargs):
        self.messages = messages
        self.cancel_check = kwargs.get("cancel_check")
        if self.error is not None:
            raise self.error
        on_delta = kwargs.get("on_delta")
        if on_delta is not None:
            on_delta("你")
            on_delta("好")
        return SimpleNamespace(
            content="你好",
            tool_calls=[
                SimpleNamespace(
                    id="call-1",
                    name="read_chapter",
                    arguments='{"chapter": 7}',
                )
            ],
            usage={"prompt_tokens": 10, "completion_tokens": 2},
            finish_reason="tool_calls",
        )


def test_legacy_adapter_normalizes_text_tool_usage_finish() -> None:
    client = FakeLegacyClient()
    adapter = LegacyChatAdapter(client)
    chunks = list(
        adapter.stream(
            GenerateRequest(
                messages=[{"role": "user", "content": "q"}],
                tools=[{"type": "function", "function": {"name": "read_chapter"}}],
                system="你是书友。",
                cancel_check=lambda: False,
            )
        )
    )
    assert [chunk.type for chunk in chunks] == [
        "text",
        "text",
        "tool_call",
        "usage",
        "finish",
    ]
    assert "".join(chunk.text for chunk in chunks if chunk.type == "text") == "你好"
    assert chunks[2].tool_call is not None
    assert chunks[2].tool_call.arguments == {"chapter": 7}
    assert chunks[-1].finish_reason == "tool_calls"
    assert client.messages[0] == {"role": "system", "content": "你是书友。"}
    assert callable(client.cancel_check)


def test_legacy_adapter_turns_exception_into_error_chunk() -> None:
    adapter = LegacyChatAdapter(FakeLegacyClient(error=RuntimeError("boom")))
    chunks = list(
        adapter.stream(
            GenerateRequest(messages=[{"role": "user", "content": "q"}])
        )
    )
    assert len(chunks) == 1
    assert chunks[0].type == "error"
    assert "boom" in chunks[0].error
