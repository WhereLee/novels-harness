#!/usr/bin/env python3
"""V1-09a consumer demo: jobs registry, ring, notifications, tools, recovery.

Runs entirely on scripted output and in-memory sessions; no network and no
credentials. Writes docs/harness-v1/V1-09a-demo.json.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bookfriend.harness.agent import (  # noqa: E402
    AgentLoop,
    AgentOptions,
    new_user_message,
)
from bookfriend.harness.agent.inbox import AgentInbox  # noqa: E402
from bookfriend.harness.jobs import (  # noqa: E402
    JobError,
    JobOutcome,
    JobOutputSource,
    JobRun,
    JobSourceRead,
    JobSpec,
    JobRegistry,
    JobsNotifier,
    register_job_tools,
)
from bookfriend.harness.llm import (  # noqa: E402
    BlockStart,
    FinishChunk,
    LlmAdapter,
    LlmProviderInfo,
    LlmResolvedModelInfo,
    LlmRuntime,
    Stop,
    TextDelta,
    TokenUsage,
    UsageChunk,
)
from bookfriend.harness.session import Session, SessionHeader  # noqa: E402
from bookfriend.harness.tools import (  # noqa: E402
    ToolRegistry,
    ToolRunContext,
)
from bookfriend.harness.llm.cancel import CancelToken  # noqa: E402

ARTIFACT = ROOT / "docs/harness-v1/V1-09a-demo.json"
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


class DemoAdapter(LlmAdapter):
    def __init__(self) -> None:
        self.sessions: dict[str, list[object]] = {}

    def add(self, session: str, *scripts: object) -> None:
        self.sessions.setdefault(session, []).extend(scripts)

    def provider_info(self, provider: str) -> LlmProviderInfo:
        return LlmProviderInfo(id=provider, name="DemoScripted")

    def provider_retry_policy(self, provider: str):
        return None

    def resolve_model(self, provider: str, model: str, cancel=None):
        return LlmResolvedModelInfo(
            provider=provider, id=model, name=model,
            context_window=128_000, default_max_tokens=1024,
        )

    def stream(self, options):
        queue = self.sessions.get(options.session_id) or []
        if not queue:
            raise AssertionError(f"no script for {options.session_id}")
        script = queue.pop(0)
        if callable(script):
            yield from script(options)
        else:
            yield from script


def gated_run(
    gate: threading.Event,
    *,
    chunks: tuple[tuple[str, str | None], ...] = (),
    progress: str | None = None,
    final: JobOutcome | None = None,
    killed: JobOutcome | None = None,
):
    def run(handle):
        state = {"reason": None}
        done = __import__("concurrent.futures", fromlist=["Future"]).Future()
        stop = threading.Event()

        def cancel(reason):
            state["reason"] = reason
            stop.set()

        def work():
            for text, channel in chunks:
                handle.append(text, channel=channel)
            if progress is not None:
                handle.update_progress(progress)
            while not gate.is_set() and not stop.is_set():
                stop.wait(0.01)
            if state["reason"] is not None:
                done.set_result(
                    killed
                    or JobOutcome(status="killed", detail="signal: SIGTERM", exit_code=-15)
                )
            else:
                done.set_result(final or JobOutcome(status="completed"))

        threading.Thread(target=work, daemon=True).start()
        return JobRun(done=done, cancel=cancel)

    return run


def instant_run(outcome: JobOutcome | None = None, chunks=(), progress=None):
    def run(handle):
        for text, channel in chunks:
            handle.append(text, channel=channel)
        if progress is not None:
            handle.update_progress(progress)
        done = __import__("concurrent.futures", fromlist=["Future"]).Future()
        done.set_result(outcome or JobOutcome(status="completed"))
        return JobRun(done=done, cancel=lambda _reason: None)

    return run


def tool_call(tools, name, arguments, agent, registry):
    definition = tools.get(name)
    context = ToolRunContext(
        call_id=f"call-{name}",
        tool_name=name,
        arguments=arguments,
        cancel=CancelToken(),
        agent=agent,
    )
    return definition.execute(arguments, context)


class PlainAgent:
    """Owner face without an LLM: status, inbox, followup/inject sinks."""

    def __init__(self, session_id: str, status: str = "idle") -> None:
        self.id = session_id
        self.session = Session(SessionHeader(id=session_id, created_at=1))
        self.inbox = AgentInbox(self.session)
        self._status = status
        self.followups: list[dict[str, Any]] = []
        self.injects: list[dict[str, Any]] = []

    @property
    def status(self) -> str:
        return self._status

    def followup(self, message: dict[str, Any]) -> None:
        self.followups.append(message)
        self.inbox.append("next-turn", message)

    def inject(self, message: dict[str, Any]) -> None:
        self.injects.append(message)
        self.inbox.append("next-step", message)


def events_of(session: Session, event_type: str) -> list:
    return [event for event in session.events if event.type == event_type]


def main() -> int:
    adapter = DemoAdapter()
    llm = LlmRuntime()
    llm.register_adapter(["p"], adapter)
    tools = ToolRegistry()
    loop = AgentLoop(llm=llm, tool_registry=tools)

    agents: dict[str, Any] = {}

    def resolve(session_id: str):
        return agents.get(session_id)

    registry = JobRegistry(agents=resolve, pump_poll_ms=10)
    registry.attach_controller()
    notifier = JobsNotifier(registry, agents=resolve, inline_output_bytes=0)
    register_job_tools(registry, tools, notifier=notifier)

    root_session = Session(SessionHeader(id="demo-root", created_at=1))
    root = loop.create(root_session, AgentOptions("p", "m")).agent
    agents["demo-root"] = root
    notifier.watch_agent(root)
    adapter.add("demo-root", text_script("notice handled; continuing"))

    # 1. Start gated job; start returns before the job finishes.
    gate = threading.Event()
    started_at = time.monotonic()
    job_id = registry.start(
        JobSpec(
            kind="stats",
            label="count chapter 3 lines",
            owner="demo-root",
            run=gated_run(
                gate,
                chunks=(("line one\n", None), ("warn: slow\n", "stderr")),
                progress="1/3",
                final=JobOutcome(status="completed", result="chapter 3: 42 lines"),
            ),
        )
    )
    start_ms = round((time.monotonic() - started_at) * 1000, 1)
    check(
        "start returns while the job runs",
        registry.get(job_id, "demo-root").status == "running" and start_ms < 500,
        f"{start_ms} ms",
    )
    registered = events_of(root_session, "job/registered")
    check(
        "durable registration with owner and label",
        len(registered) == 1
        and registered[0].data["jobId"] == job_id
        and registered[0].data["owner"] == "demo-root",
        json.dumps(registered[0].data, ensure_ascii=False)[:120],
    )
    wait_until(
        lambda: registry.get(job_id, "demo-root").progress == "1/3",
        label="progress visible",
    )
    view = registry.get(job_id, "demo-root")
    check(
        "progress and output are live",
        view.progress == "1/3" and view.output_total > 0,
        f"progress={view.progress} total={view.output_total}",
    )

    # 2. wait times out with a running view; a user steer releases a wait.
    timed = registry.wait(job_id, 30, "demo-root")
    check("wait timeout leaves the job running", timed.status == "running")
    root.inbox.append("next-step", new_user_message("hurry up"))
    started_at = time.monotonic()
    value = tool_call(
        tools, "job_output", {"job_id": job_id, "wait": True, "timeout_ms": 5000},
        root, registry,
    )
    check(
        "user steer releases the wait",
        "user steered" in value["job"]["detail"]
        and time.monotonic() - started_at < 2,
        value["job"]["detail"],
    )

    # 3. Completion wakes the idle owner and the model consumes the result once.
    gate.set()
    wait_until(
        lambda: registry.get(job_id, "demo-root").status == "completed",
        label="job completed",
    )
    wait_until(
        lambda: any(
            event.type == "user/message"
            and event.data.get("source", {}).get("kind") == "tool-jobs"
            for event in root_session.events
        ),
        label="notice delivered",
    )
    root.when_idle()
    noticed = [
        event
        for event in root_session.events
        if event.type == "user/message"
        and event.data.get("source", {}).get("kind") == "tool-jobs"
    ]
    check(
        "idle completion wakes a turn with a notice",
        len(noticed) == 1 and job_id in json.dumps(noticed[0].data, ensure_ascii=False),
        noticed[0].data["source"]["summary"],
    )
    read = registry.read(job_id, "demo-root")
    check(
        "job_output delivers the producer result once",
        read.result == "chapter 3: 42 lines",
        str(read.result),
    )
    second = registry.read(job_id, "demo-root")
    check("second read yields no result", second.result is None and second.chunks == ())

    # 4. Kill flow: stopping event, killed status, merged detail.
    gate2 = threading.Event()
    seen: list[str] = []
    registry.subscribe(lambda event, _owner: seen.append(event["type"]))
    killed_id = registry.start(
        JobSpec(
            kind="stats",
            label="count chapter 4 lines",
            owner="demo-root",
            run=gated_run(
                gate2,
                killed=JobOutcome(status="killed", detail="exit code: 130", exit_code=130),
            ),
        )
    )
    kill_value = tool_call(
        tools, "job_kill", {"job_id": killed_id, "reason": "not needed"}, root, registry
    )
    wait_until(
        lambda: registry.get(killed_id, "demo-root").status == "killed", label="killed"
    )
    killed_view = registry.get(killed_id, "demo-root")
    check(
        "kill reports cancellation and merges the reason",
        kill_value["outcome"] == "cancellation-requested"
        and killed_view.detail == "exit code: 130; not needed"
        and "stopping" in seen,
        killed_view.detail,
    )
    killed_notices = [
        event
        for event in root_session.events
        if event.type == "user/message"
        and event.data.get("source", {}).get("kind") == "tool-jobs"
        and killed_id in json.dumps(event.data, ensure_ascii=False)
    ]
    check("model kill is not re-delivered as a notice", killed_notices == [])
    already = tool_call(tools, "job_kill", {"job_id": killed_id}, root, registry)
    check("kill after settlement is already-finished", already["outcome"] == "already-finished")

    # 5. Concurrency limit per owner.
    limited = JobRegistry(agents=resolve, max_concurrent_per_owner=2)
    limited.attach_controller()
    gates = [threading.Event(), threading.Event()]
    limited_ids = [
        limited.start(JobSpec(kind="t", label="x", owner="demo-root", run=gated_run(gate)))
        for gate in gates
    ]
    try:
        limited.start(JobSpec(kind="t", label="x", owner="demo-root", run=instant_run()))
        limit_code = None
    except JobError as error:
        limit_code = error.code
    finally:
        for gate in gates:
            gate.set()
        wait_until(
            lambda: all(limited.get(job, "demo-root").status == "completed" for job in limited_ids)
        )
    check("concurrency limit rejects the third job", limit_code == "JOB_LIMIT_REACHED")

    # 6. Owner fence.
    other = PlainAgent("demo-other")
    agents["demo-other"] = other
    fence_id = registry.start(
        JobSpec(kind="t", label="fence", owner="demo-other", run=instant_run())
    )
    wait_until(lambda: registry.get(fence_id, "demo-other").status == "completed")
    try:
        registry.get(fence_id, "demo-root")
        fence_code = None
    except JobError as error:
        fence_code = error.code
    check("foreign session is fenced", fence_code == "JOB_FOREIGN_SESSION")

    # 7. Teardown cancels, awaits, and removes owned jobs.
    gate3 = threading.Event()
    doomed = registry.start(
        JobSpec(kind="t", label="doomed", owner="demo-other", run=gated_run(gate3))
    )
    registry.dispose_owner(other)
    settled = [
        event.data
        for event in events_of(other.session, "job/settled")
        if event.data["jobId"] == doomed
    ]
    check(
        "owner teardown settles and removes the job",
        settled
        and settled[0]["cause"] == "teardown"
        and registry.list("demo-other") == [],
        settled[0].get("detail", "") if settled else "missing",
    )

    # 8. Pull source pump lands bytes before settlement.
    aux = PlainAgent("demo-aux")
    agents["demo-aux"] = aux
    pumped_text = "pumped text"

    def pump_read(from_byte: int) -> JobSourceRead:
        return JobSourceRead(
            text=pumped_text[from_byte:],
            next_offset=len(pumped_text.encode("utf-8")),
        )

    pump_id = registry.start(
        JobSpec(
            kind="t",
            label="pumped",
            owner="demo-aux",
            run=instant_run(outcome=JobOutcome(status="completed")),
            output=(JobOutputSource(read=pump_read, channel=None),),
        )
    )
    wait_until(lambda: registry.get(pump_id, "demo-aux").status == "completed")
    pumped = registry.read(pump_id, "demo-aux")
    check(
        "pull source drains before settlement",
        "".join(chunk.text for chunk in pumped.chunks) == "pumped text",
    )

    # 9. Wake budget degrades an idle completion to injection.
    budget_agent = PlainAgent("demo-budget")
    agents["demo-budget"] = budget_agent
    budget_registry = JobRegistry(agents=resolve)
    budget_registry.attach_controller()
    budget_notifier = JobsNotifier(
        budget_registry, agents=resolve, max_consecutive_wakes=1
    )
    budget_notifier.watch_agent(budget_agent)
    for _ in range(2):
        budget_registry.start(
            JobSpec(kind="t", label="wake", owner="demo-budget", run=instant_run())
        )
    check(
        "second idle completion degrades to inject",
        len(budget_agent.followups) == 1 and len(budget_agent.injects) == 1,
        f"wakes={len(budget_agent.followups)} injects={len(budget_agent.injects)}",
    )

    # 10. Restart recovery marks orphaned registrations.
    orphan_session = Session(SessionHeader(id="demo-orphan", created_at=1))
    orphan_session.append(
        "job/registered",
        {
            "jobId": "stats-orphan",
            "owner": "demo-orphan",
            "kind": "stats",
            "label": "was running",
            "startedAt": 1,
        },
    )
    marked = registry.recover(orphan_session)
    orphan = events_of(orphan_session, "job/settled")[0].data
    check(
        "recovery marks running jobs orphaned",
        marked == 1
        and orphan["status"] == "failed"
        and orphan["detail"].startswith("orphaned:"),
        orphan["detail"],
    )

    # 11. Bounded retention reports loss.
    lossy = JobRegistry(agents=resolve, settled_retain_bytes=4)
    lossy.attach_controller()
    lossy_id = lossy.start(
        JobSpec(
            kind="t",
            label="long",
            owner="demo-aux",
            run=instant_run(
                outcome=JobOutcome(status="completed"),
                chunks=(("0123456789", None),),
            ),
        )
    )
    wait_until(lambda: lossy.get(lossy_id, "demo-aux").status == "completed")
    first = lossy.read(lossy_id, "demo-aux")
    later = lossy.read_at(lossy_id, 0, "demo-aux")
    check(
        "settled retention keeps unread bytes then reports loss",
        "".join(chunk.text for chunk in first.chunks) == "0123456789" and later.lossy,
    )

    # 12. Tool registry exports the three control tools.
    names = sorted(tool.name for tool in tools.get_all())
    check("control tools registered", names == ["job_kill", "job_list", "job_output"], str(names))

    payload = {
        "suite": "v1-09a",
        "dsh_commit": DSH_COMMIT,
        "date": "2026-12-11",
        "checks": checks,
        "verdict": "pass" if all(item["pass"] for item in checks) else "fail",
    }
    ARTIFACT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    failed = [item for item in checks if not item["pass"]]
    print(json.dumps({"verdict": payload["verdict"], "checks": len(checks)}, ensure_ascii=False))
    for item in failed:
        print("FAILED:", item["name"], item["detail"])
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
