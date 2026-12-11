#!/usr/bin/env python3
"""V1-10a consumer demo: domain pack seam + novel migration + non-fiction smoke.

Runs a non-novel corpus domain through AgentLoop with a scripted model; no
network and no credentials. Writes docs/harness-v1/V1-10a-demo.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bookfriend.domains.novel.pack import (  # noqa: E402
    NOVEL_TOOL_SPECS,
    build_novel_pack,
)
from bookfriend.domains.smoke import build_notes_pack  # noqa: E402
from bookfriend.harness.agent import (  # noqa: E402
    AgentLoop,
    AgentOptions,
    new_user_message,
)
from bookfriend.harness.context import SystemPrompt  # noqa: E402
from bookfriend.harness.domain import (  # noqa: E402
    DomainCompositionError,
    DomainPack,
    DomainPackRegistry,
    DomainPolicies,
)
from bookfriend.harness.llm import (  # noqa: E402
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
    ToolCallDelta,
    ToolCalls,
    UsageChunk,
)
from bookfriend.harness.session import Session, SessionHeader  # noqa: E402
from bookfriend.harness.tools import ToolDefinition, ToolOutput, ToolRegistry  # noqa: E402
from bookfriend.tools import BOOK_TOOL_SCHEMAS, BookTools  # noqa: E402

ARTIFACT = ROOT / "docs/harness-v1/V1-10a-demo.json"
DSH_COMMIT = "da0d9842537f4ce472691d53ad9467eaa5a0b0a8"
checks: list[dict[str, Any]] = []


def check(name: str, passed: bool, detail: str = "") -> None:
    checks.append({"name": name, "pass": bool(passed), "detail": detail})


class ScriptedAdapter(LlmAdapter):
    def __init__(self, scripts: list[list[object]]) -> None:
        self.scripts = list(scripts)
        self.calls = 0
        self.offered: list[list[str]] = []

    def provider_info(self, provider: str) -> LlmProviderInfo:
        return LlmProviderInfo(id=provider, name="scripted")

    def resolve_model(self, provider: str, model: str, cancel: Any = None) -> LlmResolvedModelInfo:
        return LlmResolvedModelInfo(
            provider=provider,
            id=model,
            name=model,
            context_window=128_000,
            default_max_tokens=1024,
        )

    def stream(self, options: GenerateOptions):
        self.calls += 1
        self.offered.append([tool.name for tool in (options.tools or ())])
        yield from self.scripts.pop(0)


def call_script(call_id: str, name: str, arguments: str) -> list[object]:
    return [
        BlockStart(index=0, block_type="tool-call"),
        ToolCallDelta(index=0, id=call_id, name=name, arguments_delta=arguments),
        FinishChunk(ToolCalls()),
    ]


def text_script(text: str) -> list[object]:
    return [
        BlockStart(index=0, block_type="text"),
        TextDelta(index=0, text=text),
        UsageChunk(TokenUsage(input_tokens=10, output_tokens=5)),
        FinishChunk(Stop()),
    ]


def event_text(session: Session, event_type: str) -> str:
    return json.dumps(
        [event.data for event in session.events if event.type == event_type],
        ensure_ascii=False,
    )


class DemoBook:
    title = "demo"


class DemoUsage:
    def __init__(self) -> None:
        self.web_calls = 0


def main() -> int:
    registry = DomainPackRegistry()
    registry.register(build_notes_pack())
    check(
        "smoke pack registers",
        [pack.id for pack in registry.packs()] == ["smoke-notes"],
        str([pack.id for pack in registry.packs()]),
    )

    tools = ToolRegistry()
    prompt = SystemPrompt(default_text="You are a research assistant.")
    session = Session(SessionHeader(id="v1-10a-domain", created_at=0))
    unmount = registry.mount(tools=tools, prompt=prompt)
    visible = [tool.name for tool in tools.get_all()]
    check(
        "mount registers the policy-visible tools in order",
        visible == ["notes_list", "notes_search", "notes_read"],
        str(visible),
    )
    check(
        "deny policy hides notes_private",
        "notes_private" not in visible
        and tools.get("notes_private") is None,
    )
    assembly = prompt.assemble(
        session=session, turn=1, step=1, tools=tools.model_schemas()
    )
    mounted_sections = list(prompt.section_names())
    check(
        "pack prompt section and tool guidance render",
        any(
            "Mechanical Timekeeping" in str(section["text"])
            for section in assembly.sections
        )
        and any(
            "Search snippets only locate" in str(section["text"])
            for section in assembly.sections
        ),
        str([section["name"] for section in assembly.sections]),
    )
    check(
        "pack prompt context renders at assemble time",
        ("smoke-session", "domain=smoke session=v1-10a-domain turn=1")
        in assembly.contexts,
        str(assembly.contexts),
    )

    adapter = ScriptedAdapter(
        [
            call_script("c1", "notes_list", "{}"),
            call_script("c2", "notes_search", '{"query":"pendulum"}'),
            call_script("c3", "notes_read", '{"id":"n2"}'),
            call_script("c4", "notes_private", "{}"),
            text_script(
                "Huygens applied the pendulum to clocks in 1656, cutting the "
                "daily error from minutes to seconds (note n2)."
            ),
        ]
    )
    runtime = LlmRuntime()
    runtime.register_adapter(["scripted"], adapter)
    loop = AgentLoop(llm=runtime, tool_registry=tools, system_prompt=prompt)
    handle = loop.create(session, AgentOptions("scripted", "demo"))
    handle.agent.followup(
        new_user_message("When did Huygens apply the pendulum to clocks?")
    )
    handle.agent.when_idle()

    check(
        "model receives the mounted tool schemas in policy order",
        adapter.offered[0] == ["notes_list", "notes_search", "notes_read"],
        str(adapter.offered[0]),
    )
    system_log = event_text(session, "system/message")
    check(
        "system admission logs the pack prose and guidance",
        "A Short History of Mechanical Timekeeping" in system_log
        and "Search snippets only locate" in system_log,
    )
    runtime_log = event_text(session, "user/message")
    check(
        "runtime context carries the pack context at turn time",
        "domain=smoke session=v1-10a-domain" in runtime_log,
    )
    calls = [
        event.data["name"]
        for event in session.events
        if event.type == "tool/call"
    ]
    check(
        "four tool calls reach the pipeline",
        calls == ["notes_list", "notes_search", "notes_read", "notes_private"],
        str(calls),
    )
    results = [
        (
            event.data["message"].get("isError", False),
            event.data.get("error", {}).get("code"),
        )
        for event in session.events
        if event.type == "tool/result"
    ]
    check(
        "visible tools execute successfully",
        results[:3] == [(False, None), (False, None), (False, None)],
        str(results[:3]),
    )
    check(
        "denied tool is unknown to the pipeline",
        results[3] == (True, "UNKNOWN_TOOL"),
        str(results[3]),
    )
    final = [
        event for event in session.events if event.type == "assistant/message"
    ][-1]
    final_text = final.data["message"]["content"][0]["text"]
    check("agent answers from the smoke corpus", "Huygens" in final_text, final_text[:80])
    headers = [
        event.data
        for event in session.events
        if event.type == "request/header"
    ]
    header_tools = [
        item["name"] for item in headers[-1]["header"].get("tools", [])
    ]
    check(
        "request header logs the offered tool names",
        header_tools == ["notes_list", "notes_search", "notes_read"],
        str(header_tools),
    )
    check(
        "agent completes the turn",
        session.events[-1].data["reason"] == {"kind": "completed"},
        str(session.events[-1].data["reason"]),
    )

    unmount()
    unmount()
    check(
        "unmount removes tools, sections, and contexts",
        tools.get_all() == ()
        and prompt.section_names() == ("base",)
        and prompt.context_names() == (),
        str(prompt.section_names()),
    )

    invalid = DomainPackRegistry()
    invalid.register(
        DomainPack(
            id="invalid",
            tools=(
                ToolDefinition(
                    name="orphan",
                    description="orphan",
                    parameters={"type": "object", "properties": {}},
                    output=ToolOutput(
                        schema={"type": "object"},
                        render=lambda _args, _value: (),
                    ),
                    execute=lambda _args, _ctx: {},
                ),
            ),
            policies=DomainPolicies(tool_allow=("missing",)),
        )
    )
    try:
        invalid.mount(tools=ToolRegistry())
    except DomainCompositionError as exc:
        reference_error = str(exc)
    else:
        reference_error = ""
    check(
        "unresolved policy references fail closed",
        "missing" in reference_error,
        reference_error,
    )

    novel_pack = build_novel_pack(BookTools(DemoBook(), None, DemoUsage()))  # type: ignore[arg-type]
    novel_names = [tool.name for tool in novel_pack.tools]
    check(
        "novel pack carries the production tool contracts",
        novel_names == [spec.name for spec in NOVEL_TOOL_SPECS]
        == [item["function"]["name"] for item in BOOK_TOOL_SCHEMAS],
        str(novel_names),
    )
    shim = BookTools(DemoBook(), None, DemoUsage())  # type: ignore[arg-type]
    check(
        "BookTools preserves the legacy error contract through the shim",
        shim.execute("search_text", {}) == {"error": "pattern 不能为空"}
        and shim.execute("ghost", {}) == {"error": "未知工具：ghost"},
        str(shim.execute("ghost", {})),
    )

    payload = {
        "stage": "V1-10a",
        "generated_at": "2026-12-11",
        "dsh_commit": DSH_COMMIT,
        "session": session.id,
        "seq": session.seq,
        "pack": {
            "id": "smoke-notes",
            "visible_tools": visible,
            "denied_tools": ["notes_private"],
            "sections": mounted_sections,
        },
        "model_calls": adapter.calls,
        "checks": checks,
        "verdict": "pass" if all(item["pass"] for item in checks) else "fail",
    }
    ARTIFACT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    failed = [item for item in checks if not item["pass"]]
    print(
        json.dumps(
            {
                "verdict": payload["verdict"],
                "checks": len(checks),
                "failed": [item["name"] for item in failed],
            },
            ensure_ascii=False,
        )
    )
    return 0 if payload["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
