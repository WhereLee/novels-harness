#!/usr/bin/env python3
"""V1-11a S9: real server + mux end-to-end live turn with backend trace.

Drives the production app exactly like web-next (HTTP control plane + the
``/api/remote.mux`` websocket), runs one live question, then a second turn
that is cancelled mid-flight, and records every frame to
``V1-11a-trace.jsonl``. Artifact: ``V1-11a-browser.json``.

``--serve`` keeps the app running so the in-app browser gate can use the same
build; stdin is then ignored and the process exits on Ctrl+C.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from evidence_provenance import provenance  # noqa: E402

OUT_JSON = ROOT / "docs" / "harness-v1" / "V1-11a-browser.json"
TRACE_PATH = ROOT / "docs" / "harness-v1" / "V1-11a-trace.jsonl"
TERMINAL = {"completed", "error", "interrupted", "cancelled", "aborted", "blocked"}
QUESTION_1 = "用一句话说明你在读的是哪本书。"
QUESTION_2 = "详细分析郭靖和黄蓉第一次见面的场景，先给三点观察，再逐条引用原文。"
TIMEOUT_S = 180
_trace_lock = threading.Lock()


REDACT_KEYS = {"cwd", "bookId", "corpusFingerprint", "title"}
TEXT_KEYS = {"text", "reasoning", "signature", "thinking"}
ARG_KEYS = {"input", "arguments", "args"}


def redact_frame(frame: dict) -> dict:
    copy = json.loads(json.dumps(frame))
    stack = [copy]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for key, value in list(node.items()):
                if key in REDACT_KEYS and isinstance(value, str):
                    node[key] = "<redacted>"
                elif key == "question" and isinstance(value, str):
                    node[key] = f"<question:{len(value)}>"
                elif key in TEXT_KEYS and isinstance(value, str) and value:
                    node[key] = f"<{key}:{len(value)}>"
                elif key in ARG_KEYS and value not in (None, "", {}, []):
                    size = (
                        len(value)
                        if isinstance(value, str)
                        else len(json.dumps(value, ensure_ascii=False))
                    )
                    node[key] = f"<args:{size}>"
                else:
                    stack.append(value)
        elif isinstance(node, list):
            stack.extend(node)
    return copy


def trace(record: dict) -> None:
    payload = {
        "ts": record["ts"],
        "direction": record["direction"],
        "frame": redact_frame(record["frame"]),
    }
    with _trace_lock:
        with TRACE_PATH.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def start_app(port: int) -> tuple[object, threading.Thread]:
    import uvicorn

    from bookfriend.server import app

    config = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning", lifespan="on"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    return server, thread


def wait_health(client, timeout_s: float = 90) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            return client.get("/api/health").json()
        except Exception:
            time.sleep(0.5)
    raise SystemExit("server not ready")


def text_of(message: dict) -> str:
    return "".join(
        str(block.get("text") or "")
        for block in message.get("content") or []
        if isinstance(block, dict) and block.get("type") == "text"
    )


def latest_turn(frame: dict) -> dict | None:
    for patch in frame.get("patches") or []:
        if patch.get("key") == "latestTurn":
            value = patch.get("value")
            if isinstance(value, dict):
                return value
    return None


def assistant_text_for_turn(frame: dict, turn: int) -> str:
    text = ""
    for patch in frame.get("patches") or []:
        if patch.get("key") != "transcript":
            continue
        messages = (patch.get("value") or {}).get("messages") or []
        for entry in messages:
            if entry.get("type") != "assistant/message":
                continue
            if int(entry.get("turn") or 0) != turn:
                continue
            value = text_of(entry.get("message") or {})
            if value:
                text = value
    return text


def run_flow(port: int) -> dict:
    import httpx
    from websockets.sync.client import connect

    base = f"http://127.0.0.1:{port}"
    TRACE_PATH.write_text("", encoding="utf-8")
    client = httpx.Client(base_url=base, timeout=30)
    health = wait_health(client)
    books = client.get("/api/books").json()
    if not books:
        raise SystemExit("no books in library")
    book_id = books[0]["id"]
    created = client.post(f"/api/harness/books/{book_id}/sessions", json={}).json()
    session_id = created["id"]
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: object = "") -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    frames_in = 0
    frames_out = 0
    result: dict = {
        "bookId": "<redacted>",
        "sessionId": session_id,
        "turn1": {},
        "turn2": {},
        "health": {
            key: value
            for key, value in health.items()
            if key in {
                "ok", "model", "provider", "protocol", "fallback",
                "fallback_model", "api_key_configured", "web_built",
            }
        },
    }
    try:
        ws_url = f"ws://127.0.0.1:{port}/api/remote.mux"
        with connect(ws_url) as ws:
            opened = {
                "type": "open",
                "streamId": "s9",
                "sessionId": session_id,
                "afterSeq": 0,
            }
            ws.send(json.dumps(opened))
            frames_out += 1
            trace({"ts": time.time(), "direction": "out", "frame": opened})
            frame = json.loads(ws.recv(timeout=30))
            frames_in += 1
            trace({"ts": time.time(), "direction": "in", "frame": frame})
            check("mux_open", frame.get("type") == "open", frame.get("type"))
            accept = {
                "type": "accept",
                "streamId": "s9",
                "generation": frame["generation"],
                "seq": frame["seq"],
            }
            ws.send(json.dumps(accept))
            frames_out += 1
            trace({"ts": time.time(), "direction": "out", "frame": accept})

            started = time.perf_counter()
            response = client.post(
                f"/api/harness/sessions/{session_id}/messages",
                json={"text": QUESTION_1},
            )
            check("submit_accepted", response.status_code in (200, 202),
                  response.status_code)
            first_text_ms = None
            answer = ""
            status = ""
            deadline = time.time() + TIMEOUT_S
            while time.time() < deadline:
                try:
                    raw = ws.recv(timeout=5)
                except TimeoutError:
                    continue
                frames_in += 1
                item = json.loads(raw)
                trace({"ts": time.time(), "direction": "in", "frame": item})
                text = assistant_text_for_turn(item, 1)
                if text and first_text_ms is None:
                    first_text_ms = int((time.perf_counter() - started) * 1000)
                answer = text or answer
                view = latest_turn(item)
                if view and int(view.get("turn") or 0) == 1:
                    status = str(view.get("status") or status)
                if status in TERMINAL:
                    break
            # drain duplicate patches for the finished baseline before turn 2
            quiet_until = time.time() + 0.8
            while time.time() < quiet_until:
                try:
                    raw = ws.recv(timeout=0.3)
                except TimeoutError:
                    continue
                frames_in += 1
                trace(
                    {"ts": time.time(), "direction": "in",
                     "frame": json.loads(raw)}
                )
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            journal = client.get(f"/api/sessions/{session_id}/journal").json()
            entries = journal.get("entries") or []
            last = entries[-1] if entries else {}
            result["turn1"] = {
                "status": status,
                "elapsedMs": elapsed_ms,
                "firstTextMs": first_text_ms,
                "answerChars": len(answer),
                "journalStatus": last.get("status"),
                "answerCharsJournal": last.get("answer_chars"),
                "citations": len(last.get("citations") or []),
            }
            check("turn1_completed", status == "completed", status)
            check("turn1_has_text", len(answer) >= 8, len(answer))
            check("turn1_journal_ok", last.get("status") == "ok", last.get("status"))

            response = client.post(
                f"/api/harness/sessions/{session_id}/messages",
                json={"text": QUESTION_2},
            )
            check("submit2_accepted", response.status_code in (200, 202),
                  response.status_code)
            time.sleep(1.0)
            cancelled = False
            for _ in range(6):
                cancel = client.post(
                    f"/api/harness/sessions/{session_id}/cancel"
                )
                payload = cancel.json() if cancel.status_code < 300 else {}
                if payload.get("cancelled"):
                    cancelled = True
                    break
                time.sleep(0.5)
            check("cancel_requested", cancelled, cancelled)
            status2 = ""
            partial = ""
            seen_turn2 = False
            deadline = time.time() + TIMEOUT_S
            while time.time() < deadline:
                try:
                    raw = ws.recv(timeout=5)
                except TimeoutError:
                    continue
                frames_in += 1
                item = json.loads(raw)
                trace({"ts": time.time(), "direction": "in", "frame": item})
                view = latest_turn(item)
                if view and int(view.get("turn") or 0) == 2:
                    seen_turn2 = True
                    status2 = str(view.get("status") or status2)
                partial = assistant_text_for_turn(item, 2) or partial
                if seen_turn2 and status2 in TERMINAL:
                    break
            check("turn2_observed", seen_turn2, status2)
            result["turn2"] = {
                "status": status2,
                "partialChars": len(partial),
                "cancelled": cancelled,
            }
            check(
                "turn2_cancelled",
                status2 in {"aborted", "cancelled", "interrupted"},
                status2,
            )
            journal = client.get(f"/api/sessions/{session_id}/journal").json()
            last2 = (journal.get("entries") or [{}])[-1]
            result["turn2"]["journalStatus"] = last2.get("status")
            check(
                "turn2_journal_cancelled",
                last2.get("status") in {"cancelled", "interrupted"},
                last2.get("status"),
            )
    finally:
        try:
            client.delete(f"/api/harness/sessions/{session_id}")
            result["disposableSessionDeleted"] = True
        except Exception as error:
            result["disposableSessionDeleted"] = False
            result["deleteError"] = str(error)
        client.close()
    checks.append(
        {
            "check": "disposable_session_deleted",
            "ok": bool(result.get("disposableSessionDeleted")),
            "detail": result.get("deleteError", ""),
        }
    )
    result["framesIn"] = frames_in
    result["framesOut"] = frames_out
    result["frames"] = frames_in
    result["checks"] = checks
    result["status"] = "passed" if all(item["ok"] for item in checks) else "failed"
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--serve", action="store_true")
    args = parser.parse_args()
    port = args.port or 8765
    started = time.perf_counter()
    server, thread = start_app(port)
    try:
        if args.serve:
            print(f"SERVING {port}", flush=True)
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
            return 0
        result = run_flow(port)
        trace_bytes = TRACE_PATH.stat().st_size if TRACE_PATH.exists() else 0
        artifact = {
            "stage": "V1-11a",
            "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "provenance": provenance(),
            "status": result["status"],
            "elapsedMs": int((time.perf_counter() - started) * 1000),
            "result": result,
            "trace": {
                "file": TRACE_PATH.name,
                "frames": result["frames"],
                "framesIn": result["framesIn"],
                "framesOut": result["framesOut"],
                "bytes": trace_bytes,
            },
        }
        OUT_JSON.write_text(
            json.dumps(artifact, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(
            f"browser: {artifact['status']} frames={result['frames']} "
            f"turn1={result['turn1'].get('status')} "
            f"turn2={result['turn2'].get('status')}",
            flush=True,
        )
        print(f"artifact: {OUT_JSON.relative_to(ROOT)} status={artifact['status']}")
        return 0 if artifact["status"] == "passed" else 1
    finally:
        server.should_exit = True
        thread.join(timeout=15)


if __name__ == "__main__":
    raise SystemExit(main())
