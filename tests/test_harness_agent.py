from __future__ import annotations

import threading
from typing import Iterable

from bookfriend.harness.agent import AgentLoop
from bookfriend.harness.llm import GenerateRequest, LlmRuntime, StreamChunk
from bookfriend.harness.session import Session, SessionHeader
from bookfriend.harness.tools import ToolCall, ToolDefinition, ToolRegistry


class ScriptedAdapter:
    def __init__(self, responses: list[list[StreamChunk]]):
        self.responses = list(responses)
        self.requests: list[GenerateRequest] = []

    def stream(self, request: GenerateRequest) -> Iterable[StreamChunk]:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("no scripted response left")
        yield from self.responses.pop(0)


def make_loop(
    adapter: ScriptedAdapter,
    *,
    cancel_event: threading.Event | None = None,
    max_steps: int = 8,
) -> AgentLoop:
    session = Session(
        SessionHeader(id="s1", created_at=1, book_id="b1"),
    )
    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="read_chapter",
            description="read one chapter",
            parameters={
                "type": "object",
                "properties": {"chapter": {"type": "integer"}},
                "required": ["chapter"],
            },
            execute=lambda args, _ctx: {
                "chapter": args["chapter"],
                "text": "原文片段",
            },
        )
    )
    return AgentLoop(
        session,
        LlmRuntime(adapter),
        registry,
        system_prompt="你是书友。",
        max_steps=max_steps,
        cancel_event=cancel_event,
    )


def test_two_step_loop_executes_tool_and_finishes() -> None:
    adapter = ScriptedAdapter(
        [
            [
                StreamChunk(type="text", text="我先查。"),
                StreamChunk(
                    type="tool_call",
                    tool_call=ToolCall("call-1", "read_chapter", {"chapter": 7}),
                ),
                StreamChunk(type="finish", finish_reason="tool_calls"),
            ],
            [
                StreamChunk(type="text", text="结论是黄蓉。"),
                StreamChunk(type="finish", finish_reason="stop"),
            ],
        ]
    )
    loop = make_loop(adapter)
    loop.followup("黄蓉第一次出场在哪？")
    loop.run()

    types = [event.type for event in loop.session.events]
    assert types == [
        "turn/start",
        "system/message",
        "user/message",
        "step/start",
        "assistant/message",
        "tool/call",
        "tool/result",
        "step/end",
        "step/start",
        "assistant/message",
        "step/end",
        "turn/end",
    ]
    messages = loop.session.derive_messages()
    assert messages[0] == {
        "role": "system",
        "content": "你是书友。",
        "source": {"kind": "system-prompt", "name": "harness"},
    }
    assert messages[-1]["role"] == "assistant"
    assert messages[-1]["content"] == "结论是黄蓉。"
    assert any(item["role"] == "tool" for item in messages)
    assert loop.session.events[-1].data["reason"]["kind"] == "completed"
    assert "原文片段" in next(
        event.data["content"]
        for event in loop.session.events
        if event.type == "tool/result"
    )


def test_invalid_tool_arguments_become_model_visible_result() -> None:
    adapter = ScriptedAdapter(
        [
            [
                StreamChunk(
                    type="tool_call",
                    tool_call=ToolCall("call-1", "read_chapter", {}),
                ),
                StreamChunk(type="finish", finish_reason="tool_calls"),
            ],
            [
                StreamChunk(type="text", text="参数不对，我重新查。"),
                StreamChunk(type="finish", finish_reason="stop"),
            ],
        ]
    )
    loop = make_loop(adapter)
    loop.followup("q")
    loop.run()

    result = next(
        event for event in loop.session.events if event.type == "tool/result"
    )
    assert result.data["is_error"] is True
    assert result.data["error"]["code"] == "INVALID_ARGS"


def test_cancel_before_run_does_not_open_a_turn() -> None:
    adapter = ScriptedAdapter([])
    cancel = threading.Event()
    cancel.set()
    loop = make_loop(adapter, cancel_event=cancel)
    loop.followup("q")
    loop.run()
    assert list(loop.session.events) == []


def test_cancel_during_tool_closes_aborted_turn() -> None:
    adapter = ScriptedAdapter(
        [
            [
                StreamChunk(
                    type="tool_call",
                    tool_call=ToolCall("call-1", "read_chapter", {"chapter": 1}),
                ),
                StreamChunk(type="finish", finish_reason="tool_calls"),
            ]
        ]
    )
    cancel = threading.Event()

    loop = make_loop(adapter, cancel_event=cancel)
    # The registry's tool is synchronous; signal cancellation in a wrapper.
    tool = loop.tools.get("read_chapter")
    assert tool is not None
    original = tool.execute

    def execute(args, ctx):
        cancel.set()
        return original(args, ctx)

    loop.tools._tools["read_chapter"] = ToolDefinition(
        name=tool.name,
        description=tool.description,
        parameters=tool.parameters,
        execute=execute,
    )
    loop.followup("q")
    loop.run()
    assert loop.session.events[-1].type == "turn/end"
    assert loop.session.events[-1].data["reason"]["kind"] == "aborted"


def test_step_limit_is_an_error() -> None:
    adapter = ScriptedAdapter(
        [
            [
                StreamChunk(
                    type="tool_call",
                    tool_call=ToolCall("call-1", "read_chapter", {"chapter": 1}),
                ),
                StreamChunk(type="finish", finish_reason="tool_calls"),
            ]
        ]
    )
    loop = make_loop(adapter, max_steps=1)
    loop.followup("q")
    loop.run()
    assert loop.session.events[-1].type == "turn/end"
    assert loop.session.events[-1].data["reason"]["kind"] == "error"
    assert loop.session.events[-1].data["reason"]["error"]["code"] == "STEP_LIMIT"


def test_adapter_exception_closes_turn_with_error() -> None:
    class BrokenAdapter:
        def stream(self, request: GenerateRequest):
            raise RuntimeError("provider exploded")
            yield  # pragma: no cover

    session = Session(SessionHeader(id="s2", created_at=1))
    loop = AgentLoop(
        session,
        LlmRuntime(BrokenAdapter()),
        ToolRegistry(),
        system_prompt="",
    )
    loop.followup("q")
    loop.run()
    assert session.events[-1].type == "turn/end"
    assert session.events[-1].data["reason"]["kind"] == "error"
    assert "provider exploded" in session.events[-1].data["reason"]["error"]["message"]
    assert any(event.type == "assistant/attempt" for event in session.events)
