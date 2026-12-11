#!/usr/bin/env python3
"""V1-10b cutover wiring: real server + mux client end-to-end.

Default mode drives the production app the way web-next does (HTTP control
plane + WebSocket mux) and records journal/usage/trace evidence. ``--serve``
keeps the production app running so the in-app browser gate can click
through the same build afterwards.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _provenance() -> dict:
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=ROOT, text=True
            ).strip()
        )
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = "", None
    return {
        "commit": commit,
        "dirty": dirty,
        "command": "python scripts/" + Path(__file__).name
        + "".join(f" {arg}" for arg in sys.argv[1:]),
    }

QUESTION = os.environ.get(
    "BROWSER_QUESTION",
    "郭靖第一次见到黄蓉是在哪里？先给一句判断，再给一处原文依据。",
)
TIMEOUT_S = float(os.environ.get("BROWSER_TIMEOUT_S", "300"))
OUT_JSON = ROOT / "docs" / "harness-v1" / "V1-10b-browser.json"
TRACE_PATH = ROOT / "docs" / "harness-v1" / "V1-10b-trace.jsonl"
_TERMINAL = {"completed", "error", "interrupted", "aborted", "blocked"}


def _trace(record: dict) -> None:
    with TRACE_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _text_of(message: dict) -> str:
    blocks = message.get("content") or []
    return "".join(
        str(block.get("text") or "")
        for block in blocks
        if isinstance(block, dict) and block.get("type") == "text"
    )


def run_flow(port: int) -> dict:
    import httpx
    from websockets.sync.client import connect

    base = f"http://127.0.0.1:{port}"
    TRACE_PATH.write_text("", encoding="utf-8")
    client = httpx.Client(base_url=base, timeout=30)
    health = client.get("/api/health").json()
    books = client.get("/api/books").json()
    if not books:
        raise SystemExit("no books in data/library")
    book_id = books[0]["id"]
    created = client.post(f"/api/harness/books/{book_id}/sessions", json={}).json()
    session_id = created["id"]
    frames = 0
    transcript: list[dict] = []
    session_row: dict = {}
    status = "unknown"
    try:
        ws_url = f"ws://127.0.0.1:{port}/api/remote.mux"
        with connect(ws_url) as ws:
            ws.send(
                json.dumps(
                    {"type": "open", "streamId": "browser", "sessionId": session_id}
                )
            )
            opened = json.loads(ws.recv(timeout=30))
            _trace({"ts": time.time(), "direction": "in", "frame": opened})
            if opened.get("type") != "open":
                raise RuntimeError(f"mux open failed: {opened}")
            generation = opened["generation"]
            for key, entry in opened["snapshot"]["projections"].items():
                if key == "transcript":
                    transcript = list(entry["value"].get("messages") or [])
                elif key == "sessionList":
                    session_row = dict(entry["value"])
            ws.send(
                json.dumps(
                    {
                        "type": "accept",
                        "streamId": "browser",
                        "generation": generation,
                        "seq": opened["seq"],
                    }
                )
            )
            submit = client.post(
                f"/api/harness/sessions/{session_id}/messages",
                json={"text": QUESTION},
            )
            submit.raise_for_status()
            deadline = time.monotonic() + TIMEOUT_S
            answer = ""
            transcript_citations = 0
            while time.monotonic() < deadline:
                try:
                    frame = json.loads(ws.recv(timeout=2))
                except TimeoutError:
                    continue
                frames += 1
                _trace({"ts": time.time(), "direction": "in", "frame": frame})
                if frame.get("type") == "end":
                    status = "ended"
                    break
                if frame.get("type") != "item":
                    continue
                for patch in frame.get("patches") or []:
                    if patch.get("key") == "transcript":
                        transcript = list(patch["value"].get("messages") or [])
                    elif patch.get("key") == "sessionList":
                        session_row = dict(patch["value"])
                answer = ""
                for entry in transcript:
                    if entry.get("type") != "assistant/message":
                        continue
                    text = _text_of(entry.get("message") or {})
                    if text.strip():
                        answer = text
                        transcript_citations = len(
                            (entry.get("message") or {}).get("citations") or []
                        )
                live_status = str(session_row.get("status") or "")
                if live_status in _TERMINAL and session_row.get("active_turn") == 0:
                    status = live_status
                    break
        journal = client.get(f"/api/sessions/{session_id}/journal").json()
        rows = client.get(f"/api/harness/books/{book_id}/sessions").json()
        row = next((item for item in rows if item["id"] == session_id), {})
        entry = (journal.get("entries") or [{}])[-1]
        checks = {
            "muxOpened": True,
            "submitted": True,
            "turnFinished": status in _TERMINAL,
            "sessionListStatus": row.get("status", ""),
            "answered": bool(entry.get("answer_excerpt")),
            "journalStatusOk": entry.get("status") == "ok",
            "citationsAttached": bool(entry.get("citations")),
            "toolsUsed": bool(entry.get("tool_names")),
            "frames": frames,
        }
        passed = all(
            [
                checks["turnFinished"],
                checks["sessionListStatus"] in _TERMINAL,
                checks["answered"],
                checks["journalStatusOk"],
                checks["citationsAttached"],
            ]
        )
        return {
            "stage": "V1-10b",
            "mode": "script-ws",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "provenance": _provenance(),
            "page": base,
            "health": {
                "ok": health.get("ok"),
                "model": health.get("model"),
                "provider": health.get("provider"),
                "protocol": health.get("protocol"),
            },
            "bookId": book_id,
            "sessionId": session_id,
            "questionSha256": hashlib.sha256(QUESTION.encode("utf-8")).hexdigest()[:16],
            "status": "passed" if passed else "open",
            "checks": checks,
            "transcript": {
                "messages": len(transcript),
                "answerChars": len(answer),
                "citations": transcript_citations,
                "statusObserved": status,
            },
            "sessionRow": {
                "status": row.get("status"),
                "messageCount": row.get("message_count"),
                "answeredCount": row.get("answered_count"),
            },
            "journal": {
                "count": journal.get("count"),
                "status": entry.get("status"),
                "tools": entry.get("tool_names"),
                "citations": len(entry.get("citations") or []),
                "digest": journal.get("digest"),
            },
            "trace": {
                "path": str(TRACE_PATH.relative_to(ROOT)),
                "frames": frames,
                "bytes": TRACE_PATH.stat().st_size if TRACE_PATH.exists() else 0,
            },
        }
    finally:
        try:
            client.delete(f"/api/harness/sessions/{session_id}")
        except Exception:  # noqa: BLE001 - evidence over cleanup failure
            pass
        client.close()


def serve(port: int) -> None:
    import uvicorn

    from bookfriend.server import app

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=8767)
    args = parser.parse_args()
    if args.serve:
        serve(args.port)
        return 0
    if os.environ.get("RUN_LIVE_LLM") != "1":
        if OUT_JSON.is_file():
            try:
                if json.loads(OUT_JSON.read_text(encoding="utf-8")).get(
                    "status"
                ) == "passed":
                    print("browser wiring skipped: kept existing passed artifact")
                    return 0
            except (OSError, json.JSONDecodeError):
                pass
        payload = {
            "stage": "V1-10b",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "provenance": _provenance(),
            "status": "skipped",
            "reason": "RUN_LIVE_LLM!=1",
        }
        OUT_JSON.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print("browser wiring skipped: RUN_LIVE_LLM != 1")
        return 0

    import uvicorn

    from bookfriend.server import app

    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.1)
    if not server.started:
        raise SystemExit("server did not start")
    try:
        payload = run_flow(args.port)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
    OUT_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"browser wiring status={payload['status']} "
        f"frames={payload['trace']['frames']} -> {OUT_JSON}"
    )
    return 0 if payload["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
