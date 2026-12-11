#!/usr/bin/env python3
"""V1-11a performance budgets.

Three measurements, each with an explicit budget (design doc section 8):

* first frame: warm server, Playwright goto -> composer visible, <= 2000 ms
  (message-heavy session when the library has one);
* first token: live only (RUN_LIVE_LLM=1), POST -> first assistant text patch
  on the mux, <= 30000 ms;
* long session: synthetic 300-turn session in a temp root, projection
  snapshot <= 2000 ms, journal <= 1500 ms, list <= 500 ms.

Budgets fail on any single run; p50/last are recorded so averages cannot hide
an outlier.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from evidence_provenance import provenance  # noqa: E402

OUT = ROOT / "docs" / "harness-v1" / "V1-11a-perf.json"
BUDGETS = {
    "firstFrameMs": 2000,
    "firstTokenMs": 30000,
    "snapshotMs": 2000,
    "journalMs": 1500,
    "listMs": 500,
}


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_json(
    base: str, path: str, method: str = "GET", payload: dict | None = None
) -> dict:
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["content-type"] = "application/json"
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_server(base: str, timeout_s: float = 90.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            http_json(base, "/api/books")
            return True
        except Exception:
            time.sleep(0.5)
    return False


def start_server() -> tuple[object, threading.Thread, str, dict]:
    import uvicorn

    from bookfriend.server import app

    port = free_port()
    config = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning", lifespan="on"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    info: dict = {"port": port, "up": False, "health": {}}
    if wait_server(base):
        info["up"] = True
        try:
            info["health"] = http_json(base, "/api/health")
        except Exception:
            info["health"] = {}
    return server, thread, base, info


def redact_health(health: dict) -> dict:
    keep = {
        "ok", "model", "provider", "protocol", "fallback",
        "fallback_model", "api_key_configured", "web_built",
    }
    return {key: value for key, value in health.items() if key in keep}


def stop_server(server, thread: threading.Thread) -> None:
    try:
        server.should_exit = True
    finally:
        thread.join(timeout=15)


def p50(values: list[int]) -> int:
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def measure_first_frame(base: str) -> dict:
    books = http_json(base, "/api/books")
    if not books:
        return {"status": "failed", "budgetMs": BUDGETS["firstFrameMs"],
                "detail": "书库为空，无法测量首帧"}
    best = None
    for book in books:
        try:
            sessions = http_json(
                base,
                "/api/harness/books/"
                f"{urllib.parse.quote(str(book['id']), safe='')}/sessions",
            )
        except Exception:
            continue
        for session in sessions:
            count = int(session.get("message_count") or 0)
            if best is None or count > best[2]:
                best = (book["id"], session["id"], count)
    created = None
    if best is None:
        created = http_json(
            base,
            "/api/harness/books/"
            f"{urllib.parse.quote(str(books[0]['id']), safe='')}/sessions",
            method="POST",
            payload={},
        )
        best = (books[0]["id"], created["id"], 0)
    book_id, session_id, message_count = best
    nav_path = f"/books/{book_id}/sessions/{session_id}"
    display_path = f"/books/<book>/sessions/{session_id}"
    result: dict = {
        "budgetMs": BUDGETS["firstFrameMs"],
        "path": display_path,
        "messageCount": message_count,
    }
    samples: list[int] = []
    failures: list[str] = []
    for _ in range(3):
        proc = subprocess.run(
            [
                "node",
                "web-next/e2e/perf-first-frame.mjs",
                base,
                nav_path,
                os.environ.get("PLAYWRIGHT_CHANNEL", "chrome"),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        lines = [line for line in proc.stdout.strip().splitlines() if line.strip()]
        if proc.returncode == 0 and lines:
            try:
                samples.append(int(json.loads(lines[-1])["ms"]))
                continue
            except (KeyError, ValueError):
                pass
        failures.append((proc.stdout + proc.stderr)[-1500:])
    deleted = True
    if created is not None:
        try:
            http_json(
                base,
                "/api/harness/sessions/"
                f"{urllib.parse.quote(str(created['id']), safe='')}",
                method="DELETE",
            )
        except Exception as error:
            deleted = False
            result["deleteError"] = str(error)
        result["disposableSessionDeleted"] = deleted
    result["samplesMs"] = samples
    result["p50Ms"] = p50(samples) if samples else None
    result["maxMs"] = max(samples) if samples else None
    if failures:
        result["failures"] = failures
    result["status"] = (
        "passed"
        if len(samples) == 3
        and max(samples) <= BUDGETS["firstFrameMs"]
        and deleted
        else "failed"
    )
    return result


async def _first_token_ws(base: str, session_id: str, text: str) -> int | None:
    import websockets

    ws_url = base.replace("http://", "ws://") + "/api/remote.mux"
    async with websockets.connect(ws_url, open_timeout=15) as ws:
        await ws.send(
            json.dumps(
                {
                    "type": "open",
                    "streamId": "perf",
                    "sessionId": session_id,
                    "afterSeq": 0,
                }
            )
        )
        frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
        if frame.get("type") != "open":
            return None
        await ws.send(
            json.dumps(
                {
                    "type": "accept",
                    "streamId": "perf",
                    "generation": frame["generation"],
                    "seq": frame["seq"],
                }
            )
        )
        started = time.perf_counter()
        request = urllib.request.Request(
            f"{base}/api/harness/sessions/"
            f"{urllib.parse.quote(str(session_id), safe='')}/messages",
            data=json.dumps({"text": text}).encode("utf-8"),
            headers={"content-type": "application/json"},
            method="POST",
        )
        status = await asyncio.to_thread(
            lambda: urllib.request.urlopen(request, timeout=30).status
        )
        if status not in (200, 202):
            return None
        deadline = started + BUDGETS["firstTokenMs"] / 1000 + 5
        while time.perf_counter() < deadline:
            try:
                raw = await asyncio.wait_for(
                    ws.recv(), timeout=deadline - time.perf_counter()
                )
            except asyncio.TimeoutError:
                return None
            message = json.loads(raw)
            if message.get("type") != "item":
                continue
            for patch in message.get("patches", []):
                if patch.get("key") != "transcript":
                    continue
                entries = (patch.get("value") or {}).get("messages") or []
                for entry in entries:
                    if entry.get("type") != "assistant/message":
                        continue
                    content = (entry.get("message") or {}).get("content") or []
                    if any(
                        part.get("type") == "text" and str(part.get("text") or "").strip()
                        for part in content
                    ):
                        return int((time.perf_counter() - started) * 1000)
        return None


def measure_first_token(base: str, health: dict) -> dict:
    result: dict = {"budgetMs": BUDGETS["firstTokenMs"]}
    if os.environ.get("RUN_LIVE_LLM") != "1":
        result["status"] = "skipped"
        result["detail"] = "RUN_LIVE_LLM!=1（live gate），本阶段不计入通过"
        return result
    books = http_json(base, "/api/books")
    if not books:
        result["status"] = "failed"
        result["detail"] = "书库为空"
        return result
    samples: list[int | None] = []
    deleted = True
    for _ in range(3):
        created = http_json(
            base,
            "/api/harness/books/"
            f"{urllib.parse.quote(str(books[0]['id']), safe='')}/sessions",
            method="POST",
            payload={},
        )
        session_id = created["id"]
        try:
            samples.append(
                asyncio.run(_first_token_ws(base, session_id, "只回答两个字：你好"))
            )
        finally:
            try:
                http_json(
                    base,
                    "/api/harness/sessions/"
                    f"{urllib.parse.quote(str(session_id), safe='')}",
                    method="DELETE",
                )
            except Exception as error:
                deleted = False
                result["deleteError"] = str(error)
    measured = [value for value in samples if value is not None]
    result["samplesMs"] = samples
    result["p50Ms"] = p50(measured) if measured else None
    result["maxMs"] = max(measured) if measured else None
    result["disposableSessionDeleted"] = deleted
    result["provider"] = health.get("provider") or os.environ.get(
        "BOOKFRIEND_MODEL", "mimo-flash"
    )
    result["model"] = health.get("model") or os.environ.get(
        "BOOKFRIEND_MODEL", "mimo-flash"
    )
    result["status"] = (
        "passed"
        if len(measured) == 3
        and max(measured) <= BUDGETS["firstTokenMs"]
        and deleted
        else "failed"
    )
    if len(measured) < 3:
        result["detail"] = "30s 内未在全部 3 次采样收到含文本的 assistant 投影"
    return result


def measure_long_session() -> dict:
    from bookfriend.app.runtime import ProductionHarness
    from bookfriend.library import BookRecord

    class StubLibrary:
        def __init__(self, record: BookRecord) -> None:
            self.record = record

        def list(self) -> list[BookRecord]:
            return [self.record]

        def get(self, book_id: str) -> BookRecord | None:
            return self.record if book_id == self.record.id else None

    tmp = Path(tempfile.mkdtemp(prefix="v111a-perf-"))
    timings: dict[str, list[int]] = {"snapshotMs": [], "journalMs": [], "listMs": []}
    try:
        record = BookRecord(
            id="book-1", title="长会话书", corpus_fingerprint="fp-perf"
        ).bind(tmp / "library" / "book-1")
        record.sessions_dir.mkdir(parents=True, exist_ok=True)
        harness = ProductionHarness(StubLibrary(record), data_root=tmp / "data")
        harness.bootstrap()
        session_id = harness.create_session(record.id)["id"]
        handle = harness.persistence.open(session_id, access="write")
        for turn in range(1, 301):
            handle.session.append(
                "turn/start", {"turn": turn, "turn_id": f"t{turn}"}
            )
            handle.session.append(
                "user/message",
                {
                    "id": f"u{turn}",
                    "role": "user",
                    "content": [{"type": "text", "text": f"问题 {turn}"}],
                },
            )
            handle.session.append(
                "assistant/message",
                {
                    "turn": turn,
                    "step": 1,
                    "message": {
                        "role": "assistant",
                        "content": [
                            {"type": "text", "text": f"回答 {turn} " + "字" * 60}
                        ],
                    },
                    "stream": [
                        {"kind": "text", "text": f"回答 {turn}", "time": 1}
                    ],
                },
            )
            handle.session.append(
                "turn/end", {"turn": turn, "reason": {"kind": "completed"}}
            )
        handle.session.flush()
        handle.close()
        harness._register_read(session_id)

        def timed(fn) -> int:
            started = time.perf_counter()
            fn()
            return int((time.perf_counter() - started) * 1000)

        for _ in range(3):
            timings["snapshotMs"].append(
                timed(lambda: harness.service.snapshot(session_id))
            )
        for _ in range(3):
            timings["journalMs"].append(
                timed(lambda: harness.journal_entries(session_id))
            )
        for _ in range(3):
            timings["listMs"].append(
                timed(lambda: harness.book_sessions(record.id))
            )
        journal = harness.journal_entries(session_id)
        rows = harness.book_sessions(record.id)
        harness.close()
        checks = {
            "turns": len(journal["entries"]),
            "rowMessages": rows[0]["message_count"] if rows else 0,
        }
        ok = (
            checks["turns"] == 300
            and all(ms <= BUDGETS["snapshotMs"] for ms in timings["snapshotMs"])
            and all(ms <= BUDGETS["journalMs"] for ms in timings["journalMs"])
            and all(ms <= BUDGETS["listMs"] for ms in timings["listMs"])
        )
        return {
            "status": "passed" if ok else "failed",
            "budgets": {
                "snapshotMs": BUDGETS["snapshotMs"],
                "journalMs": BUDGETS["journalMs"],
                "listMs": BUDGETS["listMs"],
            },
            **timings,
            "p50": {key: sorted(values)[len(values) // 2] for key, values in timings.items()},
            "checks": checks,
        }
    except Exception as error:
        import traceback

        return {"status": "failed", "detail": traceback.format_exc()[-3000:],
                "error": str(error)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    started = time.perf_counter()
    server, thread, base, info = start_server()
    try:
        if not info["up"]:
            artifact = {
                "stage": "V1-11a",
                "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "provenance": provenance(),
                "status": "failed",
                "server": info,
                "detail": "服务器 90s 内未就绪",
            }
        else:
            first_frame = measure_first_frame(base)
            print(f"first_frame: {first_frame['status']}", flush=True)
            first_token = measure_first_token(base, info["health"])
            print(f"first_token: {first_token['status']}", flush=True)
            long_session = measure_long_session()
            print(f"long_session: {long_session['status']}", flush=True)
            gates = [first_frame, long_session]
            if first_token["status"] != "skipped":
                gates.append(first_token)
            status = "passed" if all(gate["status"] == "passed" for gate in gates) else "failed"
            artifact = {
                "stage": "V1-11a",
                "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "provenance": provenance(),
                "status": status,
                "server": {
                    **info,
                    "health": redact_health(info.get("health") or {}),
                },
                "firstFrame": first_frame,
                "firstToken": first_token,
                "longSession": long_session,
                "elapsedMs": int((time.perf_counter() - started) * 1000),
            }
    finally:
        stop_server(server, thread)
    OUT.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"artifact: {OUT.relative_to(ROOT)} status={artifact['status']}")
    return 0 if artifact["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
