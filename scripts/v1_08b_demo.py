#!/usr/bin/env python3
"""V1-08b consumer demo: subagent control plane over HTTP and the web panel.

Default mode runs the API scenario in-process (TestClient) and writes
docs/harness-v1/V1-08b-demo.json. ``--serve`` runs the same world with uvicorn
on port 8000 for the in-app browser proof (build web-next first).
Everything is scripted; no network and no credentials.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi import FastAPI, HTTPException  # noqa: E402
from pydantic import BaseModel  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from bookfriend.harness.agent import AgentLoop, AgentOptions  # noqa: E402
from bookfriend.harness.agent.types import AgentCancelCause  # noqa: E402
from bookfriend.harness.api import (  # noqa: E402
    HarnessSessionService,
    SubagentControlService,
)
from bookfriend.harness.api.fastapi import create_app  # noqa: E402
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
from bookfriend.harness.session import JsonlSessionPersistence, SessionHeader  # noqa: E402
from bookfriend.harness.subagent import (  # noqa: E402
    SubagentRuntime,
    register_subagent_tools,
    subagent_registry,
)
from bookfriend.harness.tools import ToolRegistry  # noqa: E402

SESSION_ID = "v1-08b-root"
ARTIFACT = ROOT / "docs/harness-v1/V1-08b-demo.json"
TRACE = ROOT / "docs/harness-v1/V1-08b-trace.jsonl"
DIST = ROOT / "web-next/dist"
DSH_COMMIT = "da0d9842537f4ce472691d53ad9467eaa5a0b0a8"

checks: list[dict[str, Any]] = []
_trace_lock = threading.Lock()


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


def gated_text(gate: threading.Event, text: str, timeout: float = 8.0):
    def script(_options):
        if not gate.wait(timeout):
            raise AssertionError("demo gate was not opened")
        yield from text_script(text)

    return script


class DemoAdapter(LlmAdapter):
    def __init__(self) -> None:
        self.by_session: dict[str, list[object]] = {}
        self.cond = threading.Condition()
        self.parent_fallback = 0

    def add(self, session: str, *scripts: object) -> None:
        with self.cond:
            self.by_session.setdefault(session, []).extend(scripts)
            self.cond.notify_all()

    def provider_info(self, provider: str) -> LlmProviderInfo:
        return LlmProviderInfo(id=provider, name="DemoScripted")

    def provider_retry_policy(self, provider: str):
        return None

    def resolve_model(self, provider: str, model: str, cancel=None):
        return LlmResolvedModelInfo(
            provider=provider,
            id=model,
            name=model,
            context_window=128_000,
            default_max_tokens=1024,
        )

    def stream(self, options: GenerateOptions) -> Iterator[object]:
        deadline = time.monotonic() + 5.0
        while True:
            with self.cond:
                queue = self.by_session.get(options.session_id)
                if queue:
                    script = queue.pop(0)
                    break
                if options.session_id == SESSION_ID:
                    self.parent_fallback += 1
                    script = text_script(f"notice handled {self.parent_fallback}")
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


class SubmitBody(BaseModel):
    text: str
    clientMessageId: str | None = None


class World:
    def __init__(self, workspace: Path) -> None:
        self.adapter = DemoAdapter()
        llm = LlmRuntime()
        llm.register_adapter(["p"], self.adapter)
        self.registry = ToolRegistry()
        self.loop = AgentLoop(llm=llm, tool_registry=self.registry)
        self.persistence = JsonlSessionPersistence(workspace)
        self.runtime = SubagentRuntime(
            loop=self.loop, persistence=self.persistence
        )
        register_subagent_tools(self.registry, self.runtime)
        handle = self.persistence.create(
            SessionHeader(id=SESSION_ID, created_at=0, metadata={"title": "V1-08b demo"})
        )
        self.root_handle = handle
        self.parent = self.loop.create(
            handle.session, AgentOptions("p", "m")
        ).agent
        self.runtime.register(self.parent)
        self.service = HarnessSessionService(subagent_registry())
        self.service.register(self.parent.session)
        self.control = SubagentControlService(self.runtime, self.service)
        self.control.bind_root(SESSION_ID, self.parent)
        self.gates = {"gate1": threading.Event(), "gate2": threading.Event()}
        self.child_id: str | None = None
        self.monitor = threading.Thread(target=self._watch_catalog, daemon=True)
        self.monitor.start()

    def _watch_catalog(self) -> None:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            with self.parent.session.lock:
                events = tuple(self.parent.session.events)
            catalog = [e for e in events if e.type == "subagent/catalog"]
            if catalog:
                child_id = str(catalog[-1].data["childId"])
                self.child_id = child_id
                self.adapter.add(
                    child_id,
                    gated_text(self.gates["gate1"], "initial findings", timeout=180),
                    text_script("after steer: caveat added"),
                    gated_text(self.gates["gate2"], "resumed answer", timeout=180),
                )
                return
            time.sleep(0.02)

    def events(self) -> tuple:
        with self.parent.session.lock:
            return tuple(self.parent.session.events)

    def child_events(self, child_id: str) -> list:
        handle = self.persistence.open(child_id, access="read")
        try:
            return list(handle.session.events)
        finally:
            handle.close()

    def notices(self) -> list:
        return [
            event
            for event in self.events()
            if event.type == "user/message"
            and event.data.get("source", {}).get("kind") == "subagent-settled"
        ]

    def shutdown(self) -> None:
        self.runtime.shutdown()
        self.parent.dispose()
        self.root_handle.close()


def _trace(direction: str, frame: dict) -> None:
    with _trace_lock:
        with TRACE.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(
                    {"ts": round(time.time(), 3), "direction": direction, "frame": frame},
                    ensure_ascii=False,
                )
                + "\n"
            )


def build_app(world: World, *, trace: bool = False) -> FastAPI:
    if trace:
        TRACE.parent.mkdir(parents=True, exist_ok=True)
        TRACE.write_text("", encoding="utf-8")
    app = create_app(
        world.service, trace=_trace if trace else None, subagents=world.control
    )

    @app.post("/api/harness/sessions/{session_id}/messages")
    def submit_message(session_id: str, body: SubmitBody) -> JSONResponse:
        if session_id != SESSION_ID:
            raise HTTPException(status_code=404, detail="unknown session")
        text = body.text.strip()
        if not text:
            raise HTTPException(status_code=400, detail="text must not be empty")
        world.adapter.add(
            SESSION_ID,
            tool_script(
                "d1",
                "subagent",
                json.dumps(
                    {
                        "description": "research evidence",
                        "prompt": "research the topic",
                        "name": "researcher",
                    }
                ),
            ),
            text_script("delegated; the child is running"),
        )
        world.parent.followup(
            {
                "id": body.clientMessageId or f"m-{time.time_ns()}",
                "role": "user",
                "content": [{"type": "text", "text": text}],
            }
        )
        return JSONResponse({"accepted": True})

    @app.post("/api/harness/sessions/{session_id}/cancel")
    def cancel_turn(session_id: str) -> JSONResponse:
        if session_id != SESSION_ID:
            raise HTTPException(status_code=404, detail="unknown session")
        world.parent.cancel(AgentCancelCause("user"))
        return JSONResponse({"cancelled": True})

    @app.post("/api/demo/gate/{name}")
    def release_gate(name: str) -> JSONResponse:
        gate = world.gates.get(name)
        if gate is None:
            raise HTTPException(status_code=404, detail="unknown gate")
        gate.set()
        return JSONResponse({"released": name})

    @app.get("/api/demo/state")
    def demo_state() -> JSONResponse:
        with world.parent.session.lock:
            seq = world.parent.session.seq
        return JSONResponse(
            {
                "sessionId": SESSION_ID,
                "seq": seq,
                "childId": world.child_id,
                "notices": len(world.notices()),
                "liveChildren": [
                    entry["id"]
                    for entry in world.runtime.list_descendants(SESSION_ID)[0]
                    if world.runtime.live_agent(entry["id"]) is not None
                ],
            }
        )

    if (DIST / "index.html").exists():
        dist_root = DIST.resolve()
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            candidate = (dist_root / path).resolve()
            if path and candidate.is_relative_to(dist_root) and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(DIST / "index.html")

    return app


def run_checks(world: World) -> int:
    from fastapi.testclient import TestClient

    app = build_app(world)
    client = TestClient(app)

    submitted = client.post(
        f"/api/harness/sessions/{SESSION_ID}/messages",
        json={"text": "delegate the research", "clientMessageId": "m1"},
    )
    check("submit accepted", submitted.status_code == 200, str(submitted.status_code))
    wait_until(lambda: world.child_id is not None, label="child materialized")
    child_id = world.child_id or ""
    wait_until(
        lambda: any(event.type == "turn/end" for event in world.events()),
        label="parent delegation turn settled",
    )
    listing = client.get(f"/api/harness/sessions/{SESSION_ID}/subagents").json()
    check(
        "list shows the running child",
        listing["agents"][0]["name"] == "researcher"
        and listing["agents"][0]["status"] == "running"
        and listing["running"] == 1,
        json.dumps(listing["agents"], ensure_ascii=False),
    )

    steered = client.post(
        f"/api/harness/sessions/{SESSION_ID}/subagents/prompt",
        json={"agent": "researcher", "message": "add a caveat", "delivery": "steer"},
    )
    check("steer accepted", steered.status_code == 200, str(steered.status_code))
    world.gates["gate1"].set()
    wait_until(
        lambda: any(
            event.type == "subagent/end" for event in world.child_events(child_id)
        ),
        label="first epoch settled",
    )
    wait_until(lambda: len(world.notices()) >= 1, label="first notice")
    listing = client.get(f"/api/harness/sessions/{SESSION_ID}/subagents").json()
    check(
        "list shows completed after settle",
        listing["agents"][0]["status"] == "inactive"
        and listing["agents"][0]["stopReason"] == "completed"
        and listing["running"] == 0,
        json.dumps(listing["agents"], ensure_ascii=False),
    )
    child_texts = [
        str(event.data.get("message", {}).get("content"))
        for event in world.child_events(child_id)
        if event.type == "assistant/message"
    ]
    check(
        "steer visible in the child transcript",
        any("after steer: caveat added" in text for text in child_texts),
        str(child_texts),
    )

    queued = client.post(
        f"/api/harness/sessions/{SESSION_ID}/subagents/prompt",
        json={"agent": child_id, "message": "follow up", "delivery": "queue"},
    )
    check("queue accepted", queued.status_code == 200, str(queued.status_code))
    wait_until(
        lambda: len(
            [e for e in world.child_events(child_id) if e.type == "subagent/start"]
        )
        == 2,
        label="second epoch",
    )
    wait_until(
        lambda: client.get(
            f"/api/harness/sessions/{SESSION_ID}/subagents"
        ).json()["agents"][0]["status"]
        == "running",
        label="restored epoch running",
    )
    resumed = client.get(f"/api/harness/sessions/{SESSION_ID}/subagents").json()
    check(
        "restored epoch reports running",
        resumed["agents"][0]["status"] == "running",
        json.dumps(resumed["agents"], ensure_ascii=False),
    )
    stopped = client.post(
        f"/api/harness/sessions/{SESSION_ID}/subagents/interrupt",
        json={"agent": "researcher"},
    )
    check("interrupt accepted", stopped.status_code == 200, str(stopped.status_code))
    world.gates["gate2"].set()
    wait_until(
        lambda: len(
            [e for e in world.child_events(child_id) if e.type == "subagent/end"]
        )
        >= 2,
        label="second epoch settled",
    )
    wait_until(lambda: len(world.notices()) >= 2, label="second notice")
    ends = [e for e in world.child_events(child_id) if e.type == "subagent/end"]
    check(
        "interrupt settles the epoch as aborted",
        ends[-1].data["stopReason"] == "aborted",
        ends[-1].data["stopReason"],
    )
    aborted = client.get(f"/api/harness/sessions/{SESSION_ID}/subagents").json()
    check(
        "list shows the aborted stop reason",
        aborted["agents"][0]["stopReason"] == "aborted",
        json.dumps(aborted["agents"], ensure_ascii=False),
    )
    notice_reasons = sorted(
        event.data["source"]["stopReason"] for event in world.notices()
    )
    check(
        "notices cover completed and aborted",
        notice_reasons == ["aborted", "completed"],
        str(notice_reasons),
    )

    child_snapshot = client.get(f"/api/harness/sessions/{child_id}")
    check(
        "child session readable with subagentRun projection",
        child_snapshot.status_code == 200
        and child_snapshot.json()["projections"]["subagentRun"]["value"]["stopReason"]
        == "aborted",
        str(child_snapshot.status_code),
    )
    missing = client.post(
        f"/api/harness/sessions/{SESSION_ID}/subagents/prompt",
        json={"agent": "ghost", "message": "x"},
    )
    check(
        "unknown agent maps to 404 AGENT_NAME_NOT_FOUND",
        missing.status_code == 404
        and missing.json()["error"]["code"] == "AGENT_NAME_NOT_FOUND",
        str(missing.status_code),
    )
    empty = client.post(
        f"/api/harness/sessions/{SESSION_ID}/subagents/prompt",
        json={"agent": "researcher", "message": ""},
    )
    check(
        "empty message maps to 400 INVALID_ARGS",
        empty.status_code == 400
        and empty.json()["error"]["code"] == "INVALID_ARGS",
        str(empty.status_code),
    )
    unknown_root = client.get("/api/harness/sessions/nope/subagents")
    check(
        "unknown root maps to 404 NOT_FOUND",
        unknown_root.status_code == 404
        and unknown_root.json()["error"]["code"] == "NOT_FOUND",
        str(unknown_root.status_code),
    )

    artifact = {
        "stage": "V1-08b",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dsh_commit": DSH_COMMIT,
        "session_id": SESSION_ID,
        "child_id": child_id,
        "checks": checks,
        "notices": [
            {
                "stopReason": event.data["source"]["stopReason"],
                "summary": event.data["source"]["summary"],
            }
            for event in world.notices()
        ],
        "verdict": "pass" if all(item["pass"] for item in checks) else "fail",
    }
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"verdict": artifact["verdict"], "checks": len(checks)}))
    return 0 if artifact["verdict"] == "pass" else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    workspace = Path(tempfile.mkdtemp(prefix="v1-08b-demo-"))
    world = World(workspace)
    try:
        if not args.serve:
            return run_checks(world)
        import uvicorn

        app = build_app(world, trace=True)
        if not (DIST / "index.html").exists():
            print("warning: web-next/dist is missing; run npm run build", flush=True)
        print(
            f"demo session {SESSION_ID}: http://{args.host}:{args.port}/harness/{SESSION_ID}",
            flush=True,
        )
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
        return 0
    finally:
        world.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
