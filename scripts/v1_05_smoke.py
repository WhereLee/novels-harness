#!/usr/bin/env python3
"""S9 wiring proof: a non-test consumer compacts a long session and continues.

Runs two agent turns with a scripted model, compacts between them through the
public maintenance API, and writes a machine-readable summary.
"""

from __future__ import annotations

import json
from pathlib import Path

from bookfriend.harness.agent import AgentLoop, AgentOptions, new_user_message
from bookfriend.harness.compaction import (
    BasicCompactionEngine,
    CompactSpec,
    LlmSummarizer,
)
from bookfriend.harness.context import SystemPrompt
from bookfriend.harness.llm import (
    BlockStart,
    FinishChunk,
    GenerateOptions,
    LlmAdapter,
    LlmProviderInfo,
    LlmResolvedModelInfo,
    LlmRuntime,
    Stop,
    TextDelta,
    TokenUsage,
    UsageChunk,
)
from bookfriend.harness.meter import TokenMeter
from bookfriend.harness.session import Session, SessionHeader
from bookfriend.harness.tools import ToolRegistry

SUMMARY = (
    "The user is writing a field guide about tidal estuaries. "
    "Keep the chapter order: marsh, channel, mudflat."
)


class ScriptedAdapter(LlmAdapter):
    def __init__(self) -> None:
        self.calls: list[GenerateOptions] = []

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
        self.calls.append(options)
        text = SUMMARY if options.purpose == "compaction" else "continued draft"
        yield BlockStart(index=0, block_type="text")
        yield TextDelta(index=0, text=text)
        yield UsageChunk(TokenUsage(input_tokens=100, output_tokens=20))
        yield FinishChunk(Stop())


def main() -> int:
    adapter = ScriptedAdapter()
    runtime = LlmRuntime()
    runtime.register_adapter(["scripted"], adapter)
    prompt = SystemPrompt(default_text="You are a careful writing assistant.")
    prompt.context("time-context", "2026-12-11")
    meter = TokenMeter()
    summarizer = LlmSummarizer(runtime, provider="scripted", model="small")
    engine = BasicCompactionEngine(
        ask_model=summarizer,
        meter=meter,
        spec=CompactSpec(
            context_window=200_000,
            threshold_ratio=0.9,
            retain_tokens=0,
            summary_max_tokens=256,
        ),
        provider="scripted",
        model="small",
    )
    loop = AgentLoop(
        llm=runtime,
        tool_registry=ToolRegistry(),
        system_prompt=prompt,
        token_meter=meter,
        compaction=engine,
    )
    session = Session(SessionHeader(id="v1-05-wiring", created_at=0))
    handle = loop.create(session, AgentOptions("scripted", "main"))
    handle.agent.followup(
        new_user_message(
            "Field guide outline: marsh, channel, mudflat. " + "notes " * 400
        )
    )
    handle.agent.when_idle()
    compacted = handle.compact_now()
    handle.agent.followup(new_user_message("Continue the marsh chapter."))
    handle.agent.when_idle()
    handle.dispose()

    endings = [e for e in session.events if e.type == "turn/end"]
    summaries = [e for e in session.events if e.type == "compaction/summary"]
    checkpoint = [
        e
        for e in session.events
        if e.type == "user/message"
        and isinstance(e.data.get("source"), dict)
        and e.data["source"].get("kind") == "compact-checkpoint"
    ]
    derived = session.derive_messages()
    assistant = [
        block.get("text")
        for message in derived
        if message.get("role") == "assistant"
        for block in message.get("content", [])
        if isinstance(block, dict) and block.get("type") == "text"
    ]
    artifact = {
        "session": session.id,
        "seq": session.seq,
        "model_calls": len(adapter.calls),
        "compaction_id": compacted.compaction_id if compacted else None,
        "summary_count": len(summaries),
        "checkpoint_count": len(checkpoint),
        "shadowed_seqs": list(compacted.shadowed_seqs) if compacted else [],
        "turn_end": endings[-1].data["reason"]["kind"],
        "final_assistant_text": assistant[-1] if assistant else None,
        "derived_roles": [message.get("role") for message in derived],
        "event_types": [event.type for event in session.events],
        "verdict": "pass",
    }
    artifact["verdict"] = (
        "pass"
        if summaries
        and checkpoint
        and artifact["turn_end"] == "completed"
        and artifact["final_assistant_text"] == "continued draft"
        else "fail"
    )
    path = Path("docs/harness-v1/V1-05-wiring.json")
    path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(artifact, ensure_ascii=False, indent=2))
    return 0 if artifact["verdict"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
