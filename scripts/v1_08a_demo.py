#!/usr/bin/env python3
"""V1-08a consumer demo: async delegation, notices, control, fork, recovery.

Runs entirely on scripted LLM output and a temporary JSONL session store; no
network and no credentials. Writes docs/harness-v1/V1-08a-demo.json.
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bookfriend.harness.agent import AgentLoop, AgentOptions  # noqa: E402
from bookfriend.harness.agent.types import AgentCancelCause  # noqa: E402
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
from bookfriend.harness.session import (  # noqa: E402
    JsonlSessionPersistence,
    SessionHeader,
)
from bookfriend.harness.subagent import (  # noqa: E402
    DESCRIPTOR_VERSION,
    SubagentActivationSpec,
    SubagentRuntime,
    register_subagent_tools,
    subagent_registry,
)
from bookfriend.harness.subagent.runtime import _completed_turn_prefix  # noqa: E402
from bookfriend.harness.tools import (  # noqa: E402
    ToolDefinition,
    ToolOutput,
    ToolRegistry,
)
from bookfriend.harness.llm.types import TextBlock  # noqa: E402

ARTIFACT = ROOT / "docs/harness-v1/V1-08a-demo.json"
DSH_COMMIT = "da0d9842537f4ce472691d53ad9467eaa5a0b0a8"
checks: list[dict[str, Any]] = []


def check(name: str, passed: bool, detail: str = "") -> None:
    checks.append({"name": name, "pass": bool(passed), "detail": detail})


def wait_until(predicate, timeout: float = 8.0, label: str = "condition") -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError(f"timed out waiting for {label}")


def text_script(text: str) -> list[object]:
    return [
        BlockStart(index=0, block_type="text"),
        TextDelta(index=0, text=text),
        UsageChunk(TokenUsage(input_tokens=2, output_tokens=2)),
        FinishChunk(Stop()),
    ]


def tool_script(call_id: str, name: str, arguments: str) -> list[object]:
    return [
        BlockStart(index=0, block_type="tool-call"),
        ToolCallDelta(index=0, id=call_id, name=name, arguments_delta=arguments),
        FinishChunk(ToolCalls()),
    ]


def two_delegate_script() -> list[object]:
    first = json.dumps(
        {"description": "research evidence", "prompt": "find evidence", "name": "researcher-a"}
    )
    second = json.dumps(
        {"description": "counter evidence", "prompt": "find counter evidence", "name": "researcher-b"}
    )
    return [
        BlockStart(index=0, block_type="tool-call"),
        ToolCallDelta(index=0, id="d1", name="subagent", arguments_delta=first),
        BlockStart(index=1, block_type="tool-call"),
        ToolCallDelta(index=1, id="d2", name="subagent", arguments_delta=second),
        FinishChunk(ToolCalls()),
    ]


def gated_text(gate: threading.Event, text: str, timeout: float = 8.0):
    def script(_options):
        if not gate.wait(timeout):
            raise AssertionError("demo gate was not opened")
        yield from text_script(text)

    return script


def error_script() -> list[object]:
    from bookfriend.harness.llm import Error, LlmFailure

    return [
        FinishChunk(Error(LlmFailure(message="scripted failure", code="SCRIPTED")))
    ]


class DemoAdapter(LlmAdapter):
    """Block unknown sessions until the demo registers their script.

    This mirrors real provider latency and keeps parallel children from
    stealing each other's scripted attempts.
    """

    def __init__(self) -> None:
        self.by_session: dict[str, list[object]] = defaultdict(list)
        self.cond = threading.Condition()
        self.parent_fallback = 0

    def add(self, session: str, *scripts: object) -> None:
        with self.cond:
            self.by_session[session].extend(scripts)
            self.cond.notify_all()

    def provider_info(self, provider: str) -> LlmProviderInfo:
        return LlmProviderInfo(id=provider, name="DemoScripted")

    def provider_retry_policy(self, provider: str):
        return None

    def resolve_model(self, provider: str, model: str, cancel=None):
        return LlmResolvedModelInfo(
            provider=provider, id=model, name=model,
            context_window=128_000, default_max_tokens=1024,
        )

    def stream(self, options: GenerateOptions) -> Iterator[object]:
        deadline = time.monotonic() + 5.0
        while True:
            with self.cond:
                queue = self.by_session.get(options.session_id)
                if queue:
                    script = queue.pop(0)
                    break
                if options.session_id == "demo-root":
                    self.parent_fallback += 1
                    script = text_script(
                        f"notice handled {self.parent_fallback}"
                    )
                    break
                self.cond.wait(0.05)
            if time.monotonic() > deadline:
                raise AssertionError(
                    f"no script registered for session {options.session_id}"
                )
        if callable(script):
            yield from script(options)
        else:
            yield from script


def user(message_id: str, text: str) -> dict:
    return {"id": message_id, "role": "user", "content": [{"type": "text", "text": text}]}


def events_of(persistence: JsonlSessionPersistence, session_id: str):
    handle = persistence.open(session_id, access="read")
    try:
        return list(handle.session.events)
    finally:
        handle.close()


def event_types(events) -> list[str]:
    return [event.type for event in events]


def main() -> int:
    workspace = Path(tempfile.mkdtemp(prefix="v1-08a-demo-"))
    persistence = JsonlSessionPersistence(workspace)
    adapter = DemoAdapter()
    llm = LlmRuntime()
    llm.register_adapter(["p"], adapter)
    registry = ToolRegistry()
    loop = AgentLoop(llm=llm, tool_registry=registry)
    runtime = SubagentRuntime(loop=loop, persistence=persistence)
    register_subagent_tools(registry, runtime)

    root_handle = persistence.create(
        SessionHeader(id="demo-root", created_at=0, metadata={"title": "V1-08a demo"})
    )
    parent = loop.create(
        root_handle.session, AgentOptions("p", "m")
    ).agent
    runtime.register(parent)

    gate_a = threading.Event()
    gate_b = threading.Event()
    gate_d = threading.Event()
    parent_scripts = [
        two_delegate_script(),
        text_script("parent kept working while children run"),
    ]
    adapter.add("demo-root", *parent_scripts)

    started_at = time.monotonic()
    parent.followup(user("m-delegate", "answer with parallel research"))
    parent.when_idle()
    delegation_ms = round((time.monotonic() - started_at) * 1000, 1)

    catalog = [e for e in parent.session.events if e.type == "subagent/catalog"]
    check("parallel delegation created two children", len(catalog) == 2, str(len(catalog)))
    check(
        "delegation returned before children finished",
        "parent kept working while children run" in str(parent.session.events)
        and not gate_a.is_set()
        and not gate_b.is_set(),
        f"delegation turn finished in {delegation_ms} ms",
    )
    names = sorted(entry.data["name"] for entry in catalog)
    check("children named by model", names == ["researcher-a", "researcher-b"], str(names))
    child_ids = {entry.data["name"]: entry.data["childId"] for entry in catalog}
    adapter.add(
        child_ids["researcher-a"],
        gated_text(gate_a, "A initial findings"),
        text_script("A after steer"),
    )
    adapter.add(child_ids["researcher-b"], gated_text(gate_b, "B findings"))

    # Steer the running child before it completes.
    runtime.send_message(
        parent, "researcher-a", ({"type": "text", "text": "add one caveat"},)
    )
    gate_a.set()
    wait_until(
        lambda: any(
            event.type == "user/message"
            and "add one caveat" in str(event.data)
            for event in events_of(persistence, catalog[0].data["childId"])
        ),
        label="steer delivered",
    )
    wait_until(
        lambda: "A after steer" in str(events_of(persistence, catalog[0].data["childId"])),
        label="child consumed steer",
    )

    # Interrupt the other child; the activation settles as aborted.
    child_b_id = catalog[1].data["childId"]
    runtime.interrupt(child_b_id, {"kind": "ancestor", "agent": parent})
    gate_b.set()
    wait_until(
        lambda: runtime.live_agent(child_b_id) is None, label="child B settled"
    )
    child_b_events = events_of(persistence, child_b_id)
    b_end = [e for e in child_b_events if e.type == "subagent/end"][-1]
    check(
        "interrupt settles as aborted",
        b_end.data["stopReason"] == "aborted",
        b_end.data["stopReason"],
    )

    wait_until(lambda: runtime.live_agent(catalog[0].data["childId"]) is None)
    child_a_events = events_of(persistence, catalog[0].data["childId"])
    a_ends = [e for e in child_a_events if e.type == "subagent/end"]
    check(
        "steered child completed with one run pair",
        len(a_ends) == 1 and a_ends[0].data["stopReason"] == "completed",
        str([event.data["stopReason"] for event in a_ends]),
    )

    def notices() -> list:
        return [
            event
            for event in parent.session.events
            if event.type == "user/message"
            and event.data.get("source", {}).get("kind") == "subagent-settled"
        ]

    wait_until(lambda: len(notices()) >= 2, label="settlement notices")
    notice_reasons = {
        event.data["source"]["stopReason"]: event.data["source"]["summary"]
        for event in notices()
    }
    check(
        "parent notified of completed and aborted children",
        set(notice_reasons) == {"completed", "aborted"},
        json.dumps(notice_reasons, ensure_ascii=False),
    )

    # Failure isolation: a child error resolves as its own notice.
    failing = runtime.start_activation(
        SubagentActivationSpec(
            label="failing research",
            prompt=({"type": "text", "text": "fail on purpose"},),
            parent=parent,
            name="researcher-fail",
        )
    )
    adapter.add(failing.child_id, error_script())
    failure = failing.wait(timeout=8)
    check(
        "child failure stays out of the parent turn",
        failure.stop_reason == "error"
        and all(
            event.type != "turn/end" or event.data["reason"]["kind"] != "error"
            for event in parent.session.events
        ),
        failure.stop_reason,
    )

    # Parent turn cancel must not kill a running child.
    blocked = threading.Event()
    entered = threading.Event()

    def block_execute(_args, _ctx):
        entered.set()
        blocked.wait(8)
        return {"text": "unblocked"}

    registry.register(
        ToolDefinition(
            name="demo_block",
            description="demo block",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            output=ToolOutput(
                schema={"type": "object"},
                render=lambda _args, _value: (TextBlock("unblocked"),),
            ),
            execute=block_execute,
        )
    )
    child_d = runtime.start_activation(
        SubagentActivationSpec(
            label="survivor",
            prompt=({"type": "text", "text": "keep working"},),
            parent=parent,
            name="researcher-d",
        )
    )
    adapter.add(child_d.child_id, gated_text(gate_d, "D survived parent cancel"))
    adapter.add(
        "demo-root",
        tool_script("b1", "demo_block", "{}"),
        text_script("turn after cancel"),
    )
    parent.followup(user("m-cancel", "start a blocking turn"))
    wait_until(entered.is_set, label="parent blocking tool")
    parent.cancel(AgentCancelCause("user"))
    blocked.set()
    parent.when_idle()
    check(
        "parent turn cancel leaves the child live",
        runtime.live_agent(child_d.child_id) is not None
        and any(
            e.type == "turn/end" and e.data["reason"]["kind"] == "aborted"
            for e in parent.session.events
        ),
    )
    gate_d.set()
    check(
        "child completes after parent cancel",
        child_d.wait(timeout=8).stop_reason == "completed",
    )

    # Fork from the completed parent conversation.
    prefix = _completed_turn_prefix(parent.session)
    captured: dict = {}

    def fork_script(options):
        captured["messages"] = options.messages
        yield from text_script("forked answer")

    forked = runtime.start_activation(
        SubagentActivationSpec(
            label="forked continuation",
            prompt=({"type": "text", "text": "continue from context"},),
            parent=parent,
            provider="fork",
            name="forked-child",
        )
    )
    adapter.add(forked.child_id, fork_script)
    forked.wait(timeout=8)
    fork_events = events_of(persistence, forked.child_id)
    fork_header = persistence.open(forked.child_id, access="read").session.header
    check(
        "fork seeds the completed parent prefix",
        fork_events[: len(prefix)] == prefix
        and fork_events[len(prefix)].type == "session/end-seed"
        and fork_header.is_seeded
        and fork_header.delegation_depth == 1,
        f"seed={len(prefix)} events",
    )

    # Structured output capture.
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    structured = runtime.start_activation(
        SubagentActivationSpec(
            label="structured",
            prompt=({"type": "text", "text": "answer in schema"},),
            parent=parent,
            output_schema=schema,
        )
    )
    adapter.add(
        structured.child_id,
        tool_script("so1", "structured_output", '{"answer":"42"}'),
        text_script("structured done"),
    )
    structured_result = structured.wait(timeout=8)
    check(
        "structured output captured",
        structured_result.structured == {"answer": "42"},
        json.dumps(structured_result.structured or {}),
    )

    # Restart recovery: a durable run with no live activation is marked orphaned.
    orphan = persistence.create(
        SessionHeader(
            id="orphan-demo",
            created_at=1,
            parent_session="demo-root",
            origin="subagent",
            delegation_depth=1,
        )
    )
    orphan.session.append(
        "subagent/descriptor",
        {
            "version": DESCRIPTOR_VERSION,
            "mode": "continuable",
            "provider": "spawn",
            "label": "orphan",
        },
    )
    orphan.session.append(
        "subagent/start",
        {
            "runId": "orphan-run",
            "provider": "spawn",
            "parentSessionId": "demo-root",
            "id": "orphan-demo",
            "local": True,
        },
    )
    orphan.session.append("turn/start", {"turn": 1})
    orphan.session.flush()
    orphan.close()
    parent.session.append(
        "subagent/catalog",
        {
            "version": 3,
            "childId": "orphan-demo",
            "childCreatedAt": 1,
            "mode": "continuable",
            "label": "orphan",
            "name": "orphan-demo",
        },
    )
    marked = runtime.recover("demo-root")
    orphan_events = events_of(persistence, "orphan-demo")
    orphan_end = orphan_events[-1]
    check(
        "restart marks orphaned running child",
        marked == 1
        and orphan_end.type == "subagent/end"
        and orphan_end.data["stopReason"] == "aborted"
        and "orphaned" in orphan_end.data["diagnostic"],
        orphan_end.data.get("diagnostic", ""),
    )
    registry_view = subagent_registry().snapshot(
        persistence.open("orphan-demo", access="read").session
    )
    check(
        "subagentRun projection reports the orphan epoch",
        registry_view["subagentRun"]["status"] == "aborted"
        and registry_view["subagentRun"]["interrupted"] is True,
    )

    child_summaries = []
    seen: set[str] = set()
    for entry in parent.session.events:
        if entry.type != "subagent/catalog":
            continue
        child_id = entry.data["childId"]
        if child_id in seen:
            continue
        seen.add(child_id)
        child_summaries.append(
            {
                "childId": child_id,
                "name": entry.data["name"],
                "start": sum(
                    1
                    for event in events_of(persistence, child_id)
                    if event.type == "subagent/start"
                ),
                "end": sum(
                    1
                    for event in events_of(persistence, child_id)
                    if event.type == "subagent/end"
                ),
                "stopReasons": [
                    event.data["stopReason"]
                    for event in events_of(persistence, child_id)
                    if event.type == "subagent/end"
                ],
            }
        )

    artifact = {
        "stage": "V1-08a",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dsh_commit": DSH_COMMIT,
        "session_id": "demo-root",
        "delegation_turn_ms": delegation_ms,
        "children": child_summaries,
        "notices": [
            {
                "stopReason": event.data["source"]["stopReason"],
                "summary": event.data["source"]["summary"],
                "childId": event.data["source"]["senderSessionId"],
            }
            for event in notices()
        ],
        "parentTurns": [
            {
                "turn": event.data.get("turn"),
                "kind": event.data.get("reason", {}).get("kind"),
            }
            for event in parent.session.events
            if event.type == "turn/end"
        ],
        "checks": checks,
        "verdict": "pass" if all(item["pass"] for item in checks) else "fail",
    }
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    runtime.shutdown()
    parent.dispose()
    root_handle.close()
    print(json.dumps({"verdict": artifact["verdict"], "checks": len(checks)}, ensure_ascii=False))
    return 0 if artifact["verdict"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
