#!/usr/bin/env python3
"""V1-09b consumer demo: job control plane over HTTP and the web panel.

Default mode runs the API scenario in-process (TestClient) and writes
docs/harness-v1/V1-09b-demo.json. ``--serve`` runs the same world with uvicorn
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
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from bookfriend.harness.agent import (  # noqa: E402
    AgentLoop,
    AgentOptions,
    new_user_message,
)
from bookfriend.harness.agent.inbox import AgentInbox  # noqa: E402
from bookfriend.harness.api import (  # noqa: E402
    HarnessSessionService,
    JobControlService,
)
from bookfriend.harness.api.contract import EXTENSIONS  # noqa: E402
from bookfriend.harness.api.fastapi import create_app  # noqa: E402
from bookfriend.harness.api.protocol import PROJECTION_KEYS  # noqa: E402
from bookfriend.harness.jobs import (  # noqa: E402
    JobOutcome,
    JobRegistry,
    JobRun,
    JobSpec,
    JobsNotifier,
    jobs_registry,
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
from bookfriend.harness.tools import ToolRegistry  # noqa: E402

SESSION_ID = "v1-09b-root"
OTHER_ID = "v1-09b-other"
ARTIFACT = ROOT / "docs/harness-v1/V1-09b-demo.json"
TRACE = ROOT / "docs/harness-v1/V1-09b-trace.jsonl"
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
            provider=provider,
            id=model,
            name=model,
            context_window=128_000,
            default_max_tokens=1024,
        )

    def stream(self, options):
        queue = self.sessions.get(options.session_id) or []
        if not queue:
            raise AssertionError(f"no script for {options.session_id}")
        yield from queue.pop(0)


def gated_run(
    gate: threading.Event,
    *,
    chunks: tuple[tuple[str, str | None], ...] = (),
    progress: str | None = None,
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
                    JobOutcome(
                        status="killed",
                        detail="exit code: 143",
                        exit_code=143,
                    )
                )
            else:
                done.set_result(
                    JobOutcome(status="completed", result="chapter stats ready")
                )

        threading.Thread(target=work, daemon=True).start()
        return JobRun(done=done, cancel=cancel)

    return run


def instant_run(outcome: JobOutcome | None = None, chunks=()):
    def run(handle):
        for text, channel in chunks:
            handle.append(text, channel=channel)
        done = __import__("concurrent.futures", fromlist=["Future"]).Future()
        done.set_result(outcome or JobOutcome(status="completed"))
        return JobRun(done=done, cancel=lambda _reason: None)

    return run


class MiniAgent:
    """Owner face for sessions that only need resolution in the registry."""

    def __init__(self, session_id: str) -> None:
        self.id = session_id
        self.session = Session(SessionHeader(id=session_id, created_at=1))
        self.inbox = AgentInbox(self.session)
        self.status = "idle"
        self.followups: list[dict[str, Any]] = []
        self.injects: list[dict[str, Any]] = []

    def followup(self, message: dict[str, Any]) -> None:
        self.followups.append(message)
        self.inbox.append("next-turn", message)

    def inject(self, message: dict[str, Any]) -> None:
        self.injects.append(message)
        self.inbox.append("next-step", message)


class World:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        adapter = DemoAdapter()
        llm = LlmRuntime()
        llm.register_adapter(["p"], adapter)
        tools = ToolRegistry()
        self.loop = AgentLoop(llm=llm, tool_registry=tools)
        self.root_session = Session(SessionHeader(id=SESSION_ID, created_at=1))
        self.root = self.loop.create(self.root_session, AgentOptions("p", "m")).agent
        self.agents: dict[str, Any] = {SESSION_ID: self.root}
        self.gates: dict[str, threading.Event] = {}
        self.registry = JobRegistry(agents=self.resolve, pump_poll_ms=10)
        self.registry.attach_controller()
        self.notifier = JobsNotifier(self.registry, agents=self.resolve)
        self.notifier.watch_agent(self.root)
        register_job_tools(self.registry, tools, notifier=self.notifier)
        self.service = HarnessSessionService(registry=jobs_registry())
        self.service.register(self.root_session)
        self.control = JobControlService(self.registry, self.service)
        adapter.add(SESSION_ID, text_script("acknowledged"))

    def resolve(self, session_id: str):
        return self.agents.get(session_id)

    def add_owner(self, agent: MiniAgent) -> None:
        self.agents[agent.id] = agent
        self.service.register(agent.session)

    def start_stats_job(self) -> str:
        gate = threading.Event()
        self.gates["stats"] = gate
        return self.registry.start(
            JobSpec(
                kind="stats",
                label="count chapter lines",
                owner=SESSION_ID,
                run=gated_run(
                    gate,
                    chunks=(
                        ("chapter 1: 1204 lines\n", None),
                        ("chapter 2: 980 lines\n", "stderr"),
                    ),
                    progress="1/3",
                ),
            )
        )

    def start_quick_job(self) -> str:
        return self.registry.start(
            JobSpec(
                kind="format",
                label="format glossary",
                owner=SESSION_ID,
                run=instant_run(),
            )
        )

    def notices(self) -> list[Any]:
        with self.root_session.lock:
            events = list(self.root_session.events)
        return [
            event
            for event in events
            if event.type == "user/message"
            and event.data.get("source", {}).get("kind") == "tool-jobs"
        ]

    def shutdown(self) -> None:
        for gate in self.gates.values():
            gate.set()
        self.registry.dispose_all()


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
        world.service, trace=_trace if trace else None, jobs=world.control
    )

    @app.post("/api/demo/gate/{name}")
    def release_gate(name: str) -> JSONResponse:
        gate = world.gates.get(name)
        if gate is None:
            raise HTTPException(status_code=404, detail="unknown gate")
        gate.set()
        return JSONResponse({"released": name})

    @app.post("/api/harness/sessions/{session_id}/messages")
    def submit_message(session_id: str, body: dict) -> JSONResponse:
        if session_id != SESSION_ID:
            raise HTTPException(status_code=404, detail="unknown session")
        text = str(body.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="text must not be empty")
        world.root.followup(new_user_message(text))
        return JSONResponse({"accepted": True})

    @app.get("/api/demo/state")
    def demo_state() -> JSONResponse:
        with world.root_session.lock:
            seq = world.root_session.seq
        return JSONResponse(
            {
                "sessionId": SESSION_ID,
                "seq": seq,
                "notices": len(world.notices()),
                "jobs": [
                    {"id": view.id, "status": view.status}
                    for view in world.registry.list(SESSION_ID)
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


def job_payload(response):
    assert response.status_code == 200, response.text
    return response.json()


def run_checks(world: World) -> int:
    from fastapi.testclient import TestClient

    client = TestClient(build_app(world))
    check(
        "contract advertises jobCatalog v1",
        EXTENSIONS["jobs"]["stateVersion"] == 1
        and EXTENSIONS["jobs"]["keys"] == ["jobCatalog"]
        and "jobCatalog" in PROJECTION_KEYS,
    )
    quick_id = world.start_quick_job()
    wait_until(lambda: world.registry.get(quick_id, SESSION_ID).status == "completed")
    stats_id = world.start_stats_job()
    wait_until(lambda: world.registry.get(stats_id, SESSION_ID).output_total > 0)
    with world.root_session.lock:
        base_seq = world.root_session.seq
    snapshot = job_payload(client.get(f"/api/harness/sessions/{SESSION_ID}"))
    catalog = snapshot["projections"]["jobCatalog"]["value"]["jobs"]
    check(
        "snapshot carries the running registration",
        any(
            row["jobId"] == stats_id and row["status"] == "running"
            for row in catalog
        ),
        json.dumps([row["status"] for row in catalog]),
    )
    roster = job_payload(client.get(f"/api/harness/sessions/{SESSION_ID}/jobs"))[
        "jobs"
    ]
    running = next(row for row in roster if row["id"] == stats_id)
    check(
        "roster exposes live progress and output totals",
        running["source"] == "live"
        and running["progress"] == "1/3"
        and running["output"]["total"] > 0,
        json.dumps({k: running.get(k) for k in ("status", "progress", "source")}),
    )
    detail = job_payload(
        client.get(f"/api/harness/sessions/{SESSION_ID}/jobs/{stats_id}")
    )["job"]
    check(
        "detail reads the same live row",
        detail["id"] == stats_id and detail["status"] == "running",
    )
    first = job_payload(
        client.get(f"/api/harness/sessions/{SESSION_ID}/jobs/{stats_id}/output")
    )
    again = job_payload(
        client.get(
            f"/api/harness/sessions/{SESSION_ID}/jobs/{stats_id}/output",
            params={"from": 0},
        )
    )
    world.registry.read(stats_id, SESSION_ID)
    after_model_read = job_payload(
        client.get(
            f"/api/harness/sessions/{SESSION_ID}/jobs/{stats_id}/output",
            params={"from": 0},
        )
    )
    check(
        "output reads are non-consuming and repeatable",
        len(first["chunks"]) == 2
        and first["chunks"] == again["chunks"] == after_model_read["chunks"]
        and "chapter 1: 1204 lines" in first["chunks"][0]["text"],
        f"chunks={len(first['chunks'])} next={first['next']}",
    )
    killed = job_payload(
        client.post(f"/api/harness/sessions/{SESSION_ID}/jobs/{stats_id}/kill")
    )
    wait_until(lambda: world.registry.get(stats_id, SESSION_ID).status == "killed")
    settled = job_payload(
        client.get(f"/api/harness/sessions/{SESSION_ID}/jobs/{stats_id}")
    )["job"]
    check(
        "human kill stops the job with its reason recorded",
        killed["outcome"] == "requested"
        and settled["status"] == "killed"
        and "cancelled by the user" in (settled.get("detail") or ""),
        settled.get("detail", ""),
    )
    wait_until(
        lambda: any(
            stats_id in json.dumps(notice.data, ensure_ascii=False)
            for notice in world.notices()
        ),
        label="human-kill notice",
    )
    kill_notices = [
        notice
        for notice in world.notices()
        if stats_id in json.dumps(notice.data, ensure_ascii=False)
    ]
    check(
        "human kill still wakes the owner (not a model kill)",
        len(kill_notices) == 1,
        kill_notices[0].data["source"]["summary"],
    )
    frames = world.service.patches_since(
        SESSION_ID, base_seq, {}, keys=("jobCatalog",)
    )
    settled_patch = [
        patch
        for _seq, patches in frames
        for patch in patches
        if any(
            row["jobId"] == stats_id and row["status"] == "killed"
            for row in patch["value"]["jobs"]
        )
    ]
    check(
        "projection patches replace the roster on settlement",
        bool(settled_patch),
        f"frames={len(frames)}",
    )
    already = job_payload(
        client.post(f"/api/harness/sessions/{SESSION_ID}/jobs/{stats_id}/kill")
    )
    check(
        "kill after settlement is already-finished",
        already["outcome"] == "already-finished",
    )
    other = MiniAgent(OTHER_ID)
    world.add_owner(other)
    foreign_id = world.registry.start(
        JobSpec(kind="t", label="elsewhere", owner=OTHER_ID, run=instant_run())
    )
    wait_until(lambda: world.registry.get(foreign_id, OTHER_ID).status == "completed")
    hidden = client.get(f"/api/harness/sessions/{SESSION_ID}/jobs/{foreign_id}")
    reached = job_payload(
        client.get(f"/api/harness/sessions/{OTHER_ID}/jobs/{foreign_id}")
    )["job"]
    check(
        "foreign jobs are fenced while their own session reads them",
        hidden.status_code == 404
        and hidden.json()["error"]["code"] == "JOB_NOT_FOUND"
        and reached["id"] == foreign_id,
        str(hidden.status_code),
    )
    unowned_id = world.registry.start(
        JobSpec(kind="t", label="shared", run=instant_run())
    )
    wait_until(lambda: world.registry.get(unowned_id).status == "completed")
    roster = job_payload(client.get(f"/api/harness/sessions/{SESSION_ID}/jobs"))[
        "jobs"
    ]
    check(
        "unowned jobs are visible to the session roster",
        unowned_id in [row["id"] for row in roster],
    )
    settled_only = job_payload(
        client.get(
            f"/api/harness/sessions/{SESSION_ID}/jobs",
            params={"status": "killed"},
        )
    )["jobs"]
    check(
        "status filter narrows the roster",
        [row["id"] for row in settled_only] == [stats_id],
        str([row["id"] for row in settled_only]),
    )
    restarted_service = HarnessSessionService(registry=jobs_registry())
    restarted_service.register(world.root_session)
    empty_registry = JobRegistry(agents=lambda _sid: None)
    restarted = TestClient(
        create_app(
            restarted_service,
            jobs=JobControlService(empty_registry, restarted_service),
        )
    )
    durable = job_payload(
        restarted.get(f"/api/harness/sessions/{SESSION_ID}/jobs")
    )["jobs"]
    durable_stats = next(row for row in durable if row["id"] == stats_id)
    durable_output = restarted.get(
        f"/api/harness/sessions/{SESSION_ID}/jobs/{stats_id}/output"
    )
    check(
        "restart keeps the roster and refuses vanished output",
        durable_stats["source"] == "durable"
        and durable_stats["status"] == "killed"
        and durable_output.status_code == 404
        and durable_output.json()["error"]["code"] == "JOB_OUTPUT_UNAVAILABLE",
        f"{durable_stats['source']}/{durable_output.status_code}",
    )
    orphan_session = Session(SessionHeader(id="v1-09b-orphan", created_at=1))
    orphan_session.append(
        "job/registered",
        {
            "jobId": "stats-orphan",
            "owner": "v1-09b-orphan",
            "kind": "stats",
            "label": "was running",
            "startedAt": 1,
        },
    )
    empty_registry.recover(orphan_session)
    restarted_service.register(orphan_session)
    orphan_rows = job_payload(
        restarted.get("/api/harness/sessions/v1-09b-orphan/jobs")
    )["jobs"]
    check(
        "restart recovery surfaces orphaned jobs",
        len(orphan_rows) == 1
        and orphan_rows[0]["status"] == "failed"
        and orphan_rows[0]["detail"].startswith("orphaned:"),
        orphan_rows[0].get("detail", ""),
    )
    guest = TestClient(
        create_app(
            restarted_service,
            http_principal="guest",
            jobs=JobControlService(empty_registry, restarted_service),
        )
    )
    check(
        "non-owner principals are denied",
        guest.get(f"/api/harness/sessions/{SESSION_ID}/jobs").status_code == 403,
    )
    bare = TestClient(create_app(restarted_service))
    missing = bare.get(f"/api/harness/sessions/{SESSION_ID}/jobs")
    check(
        "absent control plane reports NOT_CONFIGURED",
        missing.status_code == 404
        and missing.json()["error"]["code"] == "NOT_CONFIGURED",
    )
    artifact = {
        "stage": "V1-09b",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dsh_commit": DSH_COMMIT,
        "session_id": SESSION_ID,
        "jobs": {"stats": stats_id, "quick": quick_id, "foreign": foreign_id},
        "checks": checks,
        "verdict": "pass" if all(item["pass"] for item in checks) else "fail",
    }
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    failed = [item for item in checks if not item["pass"]]
    print(json.dumps({"verdict": artifact["verdict"], "checks": len(checks)}))
    for item in failed:
        print("FAILED:", item["name"], item["detail"])
    return 0 if artifact["verdict"] == "pass" else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    workspace = Path(tempfile.mkdtemp(prefix="v1-09b-demo-"))
    world = World(workspace)
    try:
        if not args.serve:
            return run_checks(world)
        import uvicorn

        world.start_quick_job()
        world.start_stats_job()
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
