#!/usr/bin/env python3
"""V1-07 browser wiring proof: web-next projection runtime over the V1-06 mux."""

from __future__ import annotations

import argparse
import json
import threading
import time
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from bookfriend.harness.api import HarnessSessionService
from bookfriend.harness.api.fastapi import create_app
from bookfriend.harness.session import Session, SessionHeader

SESSION_ID = "browser-07"
ROOT = Path(__file__).resolve().parents[1]
TRACE_PATH = ROOT / "docs/harness-v1/V1-07-browser-trace.jsonl"
EVENT_PATH = ROOT / "docs/harness-v1/V1-07-server-events.jsonl"
DIST = ROOT / "web-next" / "dist"

_trace_lock = threading.Lock()


def _append_line(path: Path, record: dict[str, Any]) -> None:
    with _trace_lock:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _trace(direction: str, frame: dict[str, Any]) -> None:
    _append_line(
        TRACE_PATH,
        {"ts": round(time.time(), 3), "direction": direction, "frame": frame},
    )


def _event(kind: str, **fields: Any) -> None:
    _append_line(
        EVENT_PATH,
        {"ts": round(time.time(), 3), "kind": kind, **fields},
    )


class DemoEngine:
    """Deterministic toy turn: user message, streamed attempt, durable answer."""

    def __init__(self, service: HarnessSessionService, session: Session) -> None:
        self.service = service
        self.session = session
        self._lock = threading.Lock()
        self._turn = 1
        self._running = False
        self._cancel = threading.Event()

    def submit(self, text: str, client_message_id: str) -> int | None:
        with self._lock:
            if self._running:
                return None
            self._running = True
            self._cancel.clear()
            self._turn += 1
            turn = self._turn
        now = int(time.time() * 1000)
        try:
            self.session.append(
                "turn/start",
                {"turn": turn, "turn_id": f"turn-{turn}"},
                time=now,
            )
            self.session.append("step/start", {"turn": turn, "step": 1}, time=now)
            self.session.append(
                "user/message",
                {
                    "role": "user",
                    "content": [{"type": "text", "text": text}],
                    "id": client_message_id,
                },
                time=now,
            )
        except Exception:
            try:
                self._finish(
                    turn, {"kind": "error", "error": "submit append failed"}
                )
            except Exception:
                pass
            raise
        thread = threading.Thread(
            target=self._run_turn,
            args=(turn, text),
            name=f"toy-turn-{turn}",
            daemon=True,
        )
        thread.start()
        return turn

    def cancel(self) -> bool:
        with self._lock:
            if not self._running:
                return False
            self._cancel.set()
            return True

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    def _finish(self, turn: int, reason: dict[str, Any]) -> None:
        with self._lock:
            if not self._running:
                return
            if self._cancel.is_set() and reason.get("kind") == "completed":
                reason = {"kind": "aborted", "reason": {"kind": "cancelled"}}
            try:
                self.session.append(
                    "turn/end", {"turn": turn, "reason": reason}
                )
            finally:
                self._running = False

    def _run_turn(self, turn: int, text: str) -> None:
        answer = (
            f"你问的是「{text}」。这是演示用的确定性回答："
            "它验证浏览器只消费 projection、流式草稿与 durable 消息切换、"
            "乐观输入按 clientMessageId 对账，以及断线重连后的基线替换。"
            "本回答不来自真实模型。"
        )
        parts = [answer[: len(answer) // 3], answer[len(answer) // 3 : len(answer) * 2 // 3], answer[len(answer) * 2 // 3 :]]
        try:
            for index in range(1, len(parts) + 1):
                if self._cancel.wait(0.18):
                    self._finish(
                        turn,
                        {"kind": "aborted", "reason": {"kind": "cancelled"}},
                    )
                    return
                cumulative = "".join(parts[:index])
                self.session.append(
                    "assistant/attempt",
                    {
                        "turn": turn,
                        "step": 1,
                        "stream": [{"kind": "text", "text": cumulative}],
                    },
                )
            if self._cancel.is_set():
                self._finish(
                    turn,
                    {"kind": "aborted", "reason": {"kind": "cancelled"}},
                )
                return
            self.session.append(
                "assistant/message",
                {
                    "turn": turn,
                    "step": 1,
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": answer}],
                        "source": {
                            "kind": "model",
                            "provider": "demo",
                            "model": "toy",
                        },
                    },
                    "stream": [],
                },
            )
            self.session.append("step/end", {"turn": turn, "step": 1})
            self._finish(turn, {"kind": "completed"})
        except Exception as error:  # pragma: no cover - demo diagnostics
            message = f"{type(error).__name__}: {error}"
            _event("error", message=message)
            try:
                self._finish(turn, {"kind": "error", "error": message})
            except Exception:
                pass


def seed_session() -> Session:
    session = Session(
        SessionHeader(
            id=SESSION_ID,
            created_at=int(time.time() * 1000),
            metadata={"title": "光合作用与能量流"},
        )
    )
    now = int(time.time() * 1000)
    session.append(
        "turn/start", {"turn": 1, "turn_id": "seed"}, time=now
    )
    session.append(
        "user/message",
        {
            "role": "user",
            "content": [{"type": "text", "text": "用一句话说明光合作用把什么变成了什么。"}],
            "id": "seed-u1",
        },
        time=now,
    )
    session.append(
        "assistant/message",
        {
            "turn": 1,
            "step": 1,
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "text",
                        "text": "光合作用把光能转化为储存在有机物中的化学能，并释放氧气。",
                    }
                ],
                "source": {"kind": "model", "provider": "demo", "model": "seed"},
            },
            "stream": [],
        },
        time=now,
    )
    session.append(
        "turn/end", {"turn": 1, "reason": {"kind": "completed"}}, time=now
    )
    return session


class SubmitBody(BaseModel):
    text: str
    clientMessageId: str | None = None


def build_app() -> FastAPI:
    TRACE_PATH.write_text("", encoding="utf-8")
    EVENT_PATH.write_text("", encoding="utf-8")

    service = HarnessSessionService()
    session = seed_session()
    service.register(session)
    engine = DemoEngine(service, session)

    app = create_app(service, trace=_trace)

    @app.post("/api/harness/sessions/{session_id}/messages")
    def submit_message(session_id: str, body: SubmitBody) -> JSONResponse:
        if session_id != SESSION_ID:
            raise HTTPException(status_code=404, detail="unknown session")
        text = body.text.strip()
        if not text:
            raise HTTPException(status_code=400, detail="text must not be empty")
        client_message_id = body.clientMessageId or f"c-{time.time_ns()}"
        turn = engine.submit(text, client_message_id)
        if turn is None:
            raise HTTPException(status_code=409, detail="turn already running")
        _event(
            "submit",
            text=text,
            clientMessageId=client_message_id,
            turn=turn,
        )
        return JSONResponse({"accepted": True, "turn": turn})

    @app.post("/api/harness/sessions/{session_id}/cancel")
    def cancel_turn(session_id: str) -> JSONResponse:
        if session_id != SESSION_ID:
            raise HTTPException(status_code=404, detail="unknown session")
        cancelled = engine.cancel()
        _event("cancel", cancelled=cancelled)
        return JSONResponse({"cancelled": cancelled})

    @app.get("/api/harness/sessions/{session_id}/demo-state")
    def demo_state(session_id: str) -> JSONResponse:
        if session_id != SESSION_ID:
            raise HTTPException(status_code=404, detail="unknown session")
        snapshot = service.snapshot(SESSION_ID)
        return JSONResponse(
            {
                "running": engine.running,
                "seq": snapshot["seq"],
                "sessionId": snapshot["sessionId"],
            }
        )

    if (DIST / "index.html").exists():
        dist_root = DIST.resolve()
        app.mount(
            "/assets",
            StaticFiles(directory=DIST / "assets"),
            name="assets",
        )

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            candidate = (dist_root / path).resolve()
            if (
                path
                and candidate.is_relative_to(dist_root)
                and candidate.is_file()
            ):
                return FileResponse(candidate)
            return FileResponse(DIST / "index.html")

    else:
        print(
            "warning: web-next/dist is missing; run `npm run build` in web-next",
            flush=True,
        )
    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    app = build_app()
    print(
        f"demo session {SESSION_ID}: http://{args.host}:{args.port}/harness/{SESSION_ID}",
        flush=True,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
