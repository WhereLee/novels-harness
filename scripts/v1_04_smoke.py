#!/usr/bin/env python3
"""S9 wiring proof: a non-test consumer drives AgentLoop end to end.

Runs a non-fiction retrieval question through the public agent API with a
scripted model (no live provider), then prints a machine-readable summary.
"""

from __future__ import annotations

import json
import sys

from bookfriend.harness.agent import AgentOptions, new_user_message
from bookfriend.harness.llm import (
    BlockStart,
    FinishChunk,
    GenerateOptions,
    LlmAdapter,
    LlmProviderInfo,
    LlmResolvedModelInfo,
    LlmRuntime,
    Stop,
    TextBlock,
    TextDelta,
    TokenUsage,
    ToolCallDelta,
    ToolCalls,
    UsageChunk,
)
from bookfriend.harness.session import Session, SessionHeader
from bookfriend.harness.tools import ToolDefinition, ToolOutput, ToolRegistry

CORPUS = [
    {
        "id": "p1",
        "text": "The Analytical Engine was designed by Charles Babbage to evaluate arbitrary mathematical operations.",
    },
    {
        "id": "p2",
        "text": "Ada Lovelace described how the Engine could manipulate symbols, not only numbers, and wrote the first published algorithm for it.",
    },
    {
        "id": "p3",
        "text": "The Engine was never completed, but its design anticipated stored programs and conditional branching.",
    },
]


class ScriptedAdapter(LlmAdapter):
    def __init__(self, scripts: list[list[object]]) -> None:
        self.scripts = list(scripts)
        self.calls = 0

    def provider_info(self, provider: str) -> LlmProviderInfo:
        return LlmProviderInfo(id=provider, name="scripted")

    def resolve_model(self, provider: str, model: str, cancel=None):
        return LlmResolvedModelInfo(
            provider=provider,
            id=model,
            name=model,
            context_window=128_000,
            default_max_tokens=1024,
        )

    def stream(self, options: GenerateOptions):
        self.calls += 1
        yield from self.scripts.pop(0)


def tool(name: str, parameters: dict, execute) -> ToolDefinition:
    return ToolDefinition(
        name=name,
        description=f"{name} tool",
        parameters=parameters,
        output=ToolOutput(
            schema={"type": "object"},
            render=lambda _args, value: (
                TextBlock(json.dumps(value, ensure_ascii=False)),
            ),
        ),
        execute=execute,
    )


def main() -> int:
    registry = ToolRegistry()

    def lookup(args, _ctx):
        term = str(args.get("term", "")).lower()
        return {
            "matches": [
                {"id": item["id"], "text": item["text"]}
                for item in CORPUS
                if term in item["text"].lower()
            ]
        }

    def read_note(args, _ctx):
        for item in CORPUS:
            if item["id"] == args.get("id"):
                return item
        return {"id": str(args.get("id", "")), "text": ""}

    registry.register(
        tool(
            "lookup",
            {
                "type": "object",
                "properties": {"term": {"type": "string"}},
                "required": ["term"],
                "additionalProperties": False,
            },
            lookup,
        )
    )
    registry.register(
        tool(
            "read_note",
            {
                "type": "object",
                "properties": {"id": {"type": "string"}},
                "required": ["id"],
                "additionalProperties": False,
            },
            read_note,
        )
    )

    def call_script(call_id: str, name: str, arguments: str) -> list[object]:
        return [
            BlockStart(index=0, block_type="tool-call"),
            ToolCallDelta(
                index=0, id=call_id, name=name, arguments_delta=arguments
            ),
            FinishChunk(ToolCalls()),
        ]

    def text_script(text: str) -> list[object]:
        return [
            BlockStart(index=0, block_type="text"),
            TextDelta(index=0, text=text),
            UsageChunk(TokenUsage(input_tokens=10, output_tokens=5)),
            FinishChunk(Stop()),
        ]

    adapter = ScriptedAdapter(
        [
            call_script("c1", "lookup", '{"term":"engine"}'),
            call_script("c2", "read_note", '{"id":"p2"}'),
            text_script(
                "Ada Lovelace described symbolic manipulation and wrote the "
                "first published algorithm for the Analytical Engine."
            ),
        ]
    )
    runtime = LlmRuntime()
    runtime.register_adapter(["scripted"], adapter)
    session = Session(SessionHeader(id="v1-04-wiring", created_at=0))
    from bookfriend.harness.agent import AgentLoop

    loop = AgentLoop(llm=runtime, tool_registry=registry)
    handle = loop.create(session, AgentOptions("scripted", "demo"))
    handle.agent.followup(
        new_user_message(
            "What did Ada Lovelace contribute to the Analytical Engine?"
        )
    )
    handle.agent.when_idle()
    types = [event.type for event in session.events]
    final = [
        event for event in session.events if event.type == "assistant/message"
    ][-1]
    summary = {
        "session": session.id,
        "seq": session.seq,
        "model_calls": adapter.calls,
        "steps": types.count("step/start"),
        "tool_calls": types.count("tool/call"),
        "tool_results": types.count("tool/result"),
        "turn_end": session.events[-1].data["reason"],
        "final_text": final.data["message"]["content"][0]["text"],
        "event_types": types,
        "verdict": "pass" if session.events[-1].data["reason"] == {"kind": "completed"} else "fail",
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
