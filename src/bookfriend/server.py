from __future__ import annotations

import asyncio
import json
import os
import queue
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from novel_harness.config import (
    PROJECT_ROOT,
    get_model,
    get_provider_config,
)
from .agent import BookFriendAgent, QuestionResult
from .deep_read import run_deep_read
from .ingest import ingest_bytes
from .library import BookRecord, Library
from .profile import (
    BookProfile,
    apply_profile_note,
    load_profile,
    save_profile,
)
from .sessions import SessionManager, SessionMeta
from .state import chat_state

MODEL_ALIAS = os.environ.get("BOOKFRIEND_MODEL", "mimo-flash")
LIBRARY_ROOT = Path(
    os.environ.get(
        "BOOKFRIEND_LIBRARY_ROOT",
        str(PROJECT_ROOT / "data" / "library"),
    )
).expanduser()
MAX_UPLOAD_BYTES = 80 * 1024 * 1024


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except ValueError:
        return default


def _protocol_name() -> str:
    return (os.environ.get("BOOKFRIEND_PROTOCOL") or "responses").strip().lower()


app = FastAPI(title="Book Friend", version="0.3")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
library = Library(LIBRARY_ROOT)
_cancel_events: dict[str, threading.Event] = {}


class ChatIn(BaseModel):
    text: str


def _record_or_404(book_id: str) -> BookRecord:
    record = library.get(book_id)
    if record is None:
        raise HTTPException(status_code=404, detail="找不到这本书")
    return record


def _session_or_404(session_id: str) -> tuple[BookRecord, SessionMeta, SessionManager]:
    for record in library.list():
        manager = SessionManager(record)
        meta = manager.get(session_id)
        if meta is not None:
            return record, meta, manager
    raise HTTPException(status_code=404, detail="找不到这个会话")


def _profile_updater(
    record: BookRecord,
) -> Callable[[str, str, str], dict[str, Any]]:
    def update(kind: str, note: str, action: str) -> dict[str, Any]:
        current = load_profile(record.profile_path) or BookProfile(
            title=record.title,
            author=record.author,
        )
        updated = apply_profile_note(current, kind, note, action)
        if updated is None:
            return {
                "updated": False,
                "version": current.version,
                "note": (
                    "档案里没找到这条，可能已经删了或写法不同。"
                    if action == "remove"
                    else "这条已经在档案里了。"
                ),
            }
        save_profile(record.profile_path, updated)
        record.profile_version = updated.version
        record.save()
        return {
            "updated": True,
            "version": updated.version,
            "kind": kind,
            "action": action,
            "note": note,
        }

    return update


def _make_agent(record: BookRecord) -> BookFriendAgent:
    model = get_model(MODEL_ALIAS)
    provider = get_provider_config(model.provider)
    if not provider.api_key:
        raise RuntimeError("未配置模型 API key")
    book = record.book(library.root)
    profile = load_profile(record.profile_path)
    brief = ""
    if record.book_brief_path.is_file():
        try:
            brief = record.book_brief_path.read_text(encoding="utf-8")
        except OSError:
            brief = ""
    max_tokens = _env_int("BOOKFRIEND_MAX_OUTPUT_TOKENS", 0) or None
    return BookFriendAgent(
        book,
        provider,
        model,
        max_steps=_env_int("BOOKFRIEND_MAX_STEPS", 80),
        max_tool_calls=_env_int("BOOKFRIEND_MAX_TOOL_CALLS", 60),
        time_budget_s=_env_float("BOOKFRIEND_TIME_BUDGET_S", 900.0),
        max_tokens=max_tokens,
        temperature=float(os.environ.get("BOOKFRIEND_TEMPERATURE", "0.5")),
        compact_at_chars=_env_int("BOOKFRIEND_COMPACT_AT_CHARS", 180_000),
        compact_keep_chars=_env_int("BOOKFRIEND_COMPACT_KEEP_CHARS", 90_000),
        book_title=record.title,
        book_brief=brief,
        profile=profile,
        memory_root=record.memory_root,
        profile_update=_profile_updater(record),
    )


def _profile_task(record: BookRecord) -> None:
    try:
        model = get_model(MODEL_ALIAS)
        provider = get_provider_config(model.provider)
        if not provider.api_key:
            profile = BookProfile(title=record.title, author=record.author)
            save_profile(record.profile_path, profile)
            record.status = "ready"
            record.profile_version = profile.version
            record.error = "未配置模型 API key，使用通用阅读模式"
            record.progress = {
                "phase": "ready",
                "message": "未配置模型，使用通用阅读模式",
                "completed": 0,
                "total": record.chapter_count,
                "failed": 0,
            }
            record.save()
            return
        book = record.book(library.root)
        deep_model = model
        deep_provider = provider
        deep_alias = os.environ.get(
            "BOOKFRIEND_DEEP_READ_MODEL", "deepseek-flash"
        )
        try:
            candidate_model = get_model(deep_alias)
            candidate_provider = get_provider_config(
                candidate_model.provider
            )
            if candidate_provider.api_key:
                deep_model = candidate_model
                deep_provider = candidate_provider
        except (KeyError, ValueError):
            pass
        record.status = "deep_reading"
        record.error = ""
        record.progress = {
            "phase": "chapter_summary",
            "message": "准备开始全书阅读",
            "detail": f"{record.chapter_count} 章",
            "completed": 0,
            "total": record.chapter_count,
            "failed": 0,
        }
        record.save()
        run_deep_read(
            record,
            book,
            provider=deep_provider,
            model=deep_model,
        )
    except Exception as exc:  # background job must not crash the server
        record.status = "ready"
        record.error = (
            f"整本书阅读失败：{type(exc).__name__}: {exc}"
        )[:300]
        profile = BookProfile(
            title=record.title,
            author=record.author,
            confidence="low",
            overlay="全书阅读失败；当前先用通用阅读模式，具体事实仍需回原文。",
        )
        try:
            save_profile(record.profile_path, profile)
            record.profile_version = profile.version
        except OSError:
            pass
        record.progress = {
            **(record.progress or {}),
            "phase": "error",
            "message": "全书阅读失败",
            "detail": record.error,
            "heartbeat_at": datetime.now(timezone.utc).isoformat(),
        }
    record.save()


def _last_answer(store: Any) -> str:
    for turn in reversed(store.turns()):
        answer = str(turn.get("answer", "")).strip()
        if answer:
            return answer
    return ""


def _last_tools(store: Any) -> list[str]:
    turns = store.turns()
    if not turns:
        return []
    trace = turns[-1].get("tool_trace", [])
    return [
        str(item.get("tool"))
        for item in trace
        if isinstance(item, dict)
    ]


def _citations_from_trace(
    record: BookRecord,
    tool_trace: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    book = record.book(library.root)
    citations: list[dict[str, Any]] = []
    seen: set[tuple[int, int, str]] = set()
    for item in tool_trace:
        tool = item.get("tool")
        args = item.get("args") if isinstance(item.get("args"), dict) else {}
        observation = item.get("observation")
        if tool == "read_chapter":
            chapter = int(args.get("chapter", 0) or 0)
            start = int(args.get("start", 1) or 1)
            if not chapter:
                continue
            try:
                title = book.section(chapter).title
            except KeyError:
                title = f"第 {chapter} 章"
            text = ""
            if isinstance(observation, dict):
                text = str(observation.get("text", ""))[:500]
            key = (chapter, start, text[:60])
            if key not in seen:
                seen.add(key)
                citations.append(
                    {
                        "chapter": chapter,
                        "title": title,
                        "line": start,
                        "text": text,
                    }
                )
        elif tool == "search_text" and isinstance(observation, dict):
            for hit in observation.get("hits", []) or []:
                if not isinstance(hit, dict):
                    continue
                chapter = int(hit.get("chapter", 0) or 0)
                line = int(hit.get("line", 0) or 0)
                text = str(hit.get("text", ""))[:300]
                key = (chapter, line, text[:60])
                if chapter and key not in seen:
                    seen.add(key)
                    citations.append(
                        {
                            "chapter": chapter,
                            "title": str(hit.get("title", "")),
                            "line": line,
                            "text": text,
                        }
                    )
    return citations


def _citations(record: BookRecord, result: Any) -> list[dict[str, Any]]:
    return _citations_from_trace(record, result.tool_trace)


def _status_message(event: dict[str, Any]) -> str:
    kind = event.get("event")
    if kind == "llm_start":
        return "在翻书"
    if kind == "compaction":
        return "翻回前面看看"
    if kind == "tool_nudge":
        return "准备收个尾"
    if kind == "ask_user":
        return "想问你一件事"
    if kind != "tool_start":
        return ""
    tool = str(event.get("tool", ""))
    args = event.get("args") if isinstance(event.get("args"), dict) else {}
    if tool == "search_text":
        return "在找原文"
    if tool == "read_chapter":
        chapter = args.get("chapter")
        return f"在翻第 {chapter} 章" if chapter else "在翻原文"
    if tool == "list_chapters":
        return "在看目录"
    if tool == "stats":
        return "在数一数"
    if tool == "book_memory":
        return "在翻人物卡"
    if tool == "web_search":
        return "在查书外资料"
    if tool == "research":
        return "在串几条线索"
    if tool == "ask_user":
        return "想问你一件事"
    if tool == "update_reading_profile":
        return "记一下你的偏好"
    return ""


def _sse(event: str, data: dict[str, Any]) -> str:
    return (
        f"event: {event}\n"
        f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
    )


@app.get("/api/health")
def health() -> dict[str, Any]:
    model = get_model(MODEL_ALIAS)
    provider = get_provider_config(model.provider)
    protocol = _protocol_name()
    return {
        "ok": True,
        "model": MODEL_ALIAS,
        "provider": model.provider,
        "protocol": protocol,
        "fallback": (
            os.environ.get("BOOKFRIEND_PROTOCOL_FALLBACK", "chat_completions")
            if protocol == "responses"
            else ""
        ),
        "api_key_configured": bool(provider.api_key),
        "web_built": _WEB_DIST.is_dir(),
        "library": str(LIBRARY_ROOT),
    }


@app.get("/health")
def health_alias() -> dict[str, Any]:
    return health()


@app.get("/v1/models")
def openai_models() -> dict[str, Any]:
    return {
        "object": "list",
        "data": [
            {
                "id": MODEL_ALIAS,
                "object": "model",
                "owned_by": "bookfriend",
            }
        ],
    }


@app.get("/api/books")
def list_books() -> list[dict[str, Any]]:
    return [record.to_dict() for record in library.list()]


@app.post("/api/books")
async def create_book(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(""),
    author: str = Form(""),
) -> dict[str, Any]:
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="文件是空的")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件太大（上限 80MB）")
    clean_title = title.strip() or Path(file.filename or "未命名").stem
    try:
        record = ingest_bytes(
            library,
            data=data,
            title=clean_title,
            author=author.strip(),
            source_file=file.filename or "",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail="读入这本书时出错了；文件没有丢，可以重试或换一个编码。",
        ) from exc
    background_tasks.add_task(_profile_task, record)
    return record.to_dict()


@app.get("/api/books/{book_id}")
def get_book(book_id: str) -> dict[str, Any]:
    record = _record_or_404(book_id)
    profile = load_profile(record.profile_path)
    book = record.book(library.root)
    return {
        "book": record.to_dict(),
        "profile": profile.to_dict() if profile else None,
        "chapters": book.describe().get("chapters", []),
    }


@app.get("/api/books/{book_id}/chapters/{seq}")
def read_chapter(
    book_id: str,
    seq: int,
    start: int = 1,
    end: int | None = None,
) -> dict[str, Any]:
    record = _record_or_404(book_id)
    book = record.book(library.root)
    try:
        return book.read(seq, start=start, end=end)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/books/{book_id}/sessions")
def create_session(book_id: str) -> dict[str, Any]:
    record = _record_or_404(book_id)
    meta = SessionManager(record).create()
    return meta.to_dict()


@app.get("/api/books/{book_id}/sessions")
def list_sessions(book_id: str) -> list[dict[str, Any]]:
    record = _record_or_404(book_id)
    return [meta.to_dict() for meta in SessionManager(record).list()]


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> dict[str, Any]:
    record, meta, manager = _session_or_404(session_id)
    store = manager.store(meta)
    turns = store.turns()
    return {
        "session": meta.to_dict(),
        "book": record.to_dict(),
        "messages": store.messages(),
        "turns": [
            {
                "question": turn.get("question", ""),
                "answer": turn.get("answer", ""),
                "status": turn.get("status", ""),
                "elapsed_ms": turn.get("elapsed_ms", 0),
                "ask": turn.get("ask"),
                "reasoning": turn.get("reasoning", ""),
                "process": turn.get("process", []),
                "timings": turn.get("timings", {}),
                "protocol": turn.get("protocol", ""),
                "usage": turn.get("usage", {}),
                "citations": _citations_from_trace(
                    record,
                    turn.get("tool_trace", []),
                ),
            }
            for turn in turns
        ],
        "pending_ask": meta.pending_ask,
    }


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str) -> dict[str, Any]:
    record, meta, manager = _session_or_404(session_id)
    return {"deleted": manager.delete(meta.id)}


@app.post("/api/sessions/{session_id}/cancel")
def cancel_session(session_id: str) -> dict[str, Any]:
    _session_or_404(session_id)
    _cancel_events.setdefault(session_id, threading.Event()).set()
    return {"cancelled": True}


@app.post("/api/sessions/{session_id}/messages")
def send_message(session_id: str, payload: ChatIn) -> StreamingResponse:
    record, meta, manager = _session_or_404(session_id)
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="消息不能为空")
    store = manager.store(meta)
    cancel_event = _cancel_events.setdefault(
        session_id,
        threading.Event(),
    )
    cancel_event.clear()

    events: queue.Queue[tuple[str, Any]] = queue.Queue()
    process_snapshot: list[dict[str, Any]] = []
    reasoning_snapshot: list[str] = []
    agent_meta: dict[str, Any] = {}

    def sink(event: dict[str, Any]) -> None:
        events.put(("status", event))

    def on_process(step: dict[str, Any]) -> None:
        step_id = step.get("id")
        for index, current in enumerate(process_snapshot):
            if current.get("id") == step_id:
                process_snapshot[index] = step
                break
        else:
            process_snapshot.append(step)
        events.put(("process", step))

    def on_reasoning(text: str) -> None:
        reasoning_snapshot.append(text)
        events.put(("reasoning", text))

    def worker() -> None:
        turn_started = time.monotonic()
        state: dict[str, Any] | None = None
        try:
            history = store.messages()
            state = chat_state(
                topic=record.title,
                turn=len(store.turns()) + 1,
                user_text=text,
                last_answer=_last_answer(store),
                last_tools=_last_tools(store),
                goal="",
                book_title=record.title,
            )
            if meta.pending_ask:
                state["pending_ask"] = meta.pending_ask
            agent = _make_agent(record)
            agent_meta["protocol"] = getattr(agent, "protocol", "")
            result = agent.run_question(
                text,
                history=history,
                state=state,
                event_sink=sink,
                on_delta=lambda delta: events.put(("delta", delta)),
                on_reasoning=on_reasoning,
                on_process=on_process,
                cancel_check=cancel_event.is_set,
            )
            agent_meta["fallback_reason"] = str(
                getattr(getattr(agent, "client", None), "last_fallback_reason", "")
            )
            if cancel_event.is_set():
                result.status = "cancelled"
                result.error = result.error or "用户停止"
                if result.process or result.reasoning:
                    store.append(result, state=state)
                    meta.message_count = len(store.turns())
                    manager.save(meta)
                events.put(
                    (
                        "cancelled",
                        {
                            "process": result.process,
                            "reasoning": result.reasoning,
                        },
                    )
                )
                return
            store.append(result, state=state)
            meta.message_count = len(store.turns())
            meta.pending_ask = result.ask
            if meta.title == "新对话" and text:
                meta.title = " ".join(text.split())[:28]
            manager.save(meta)
            events.put(("result", result))
        except Exception as exc:
            traceback.print_exc()
            detail = f"{type(exc).__name__}: {exc}"[:300]
            if process_snapshot or reasoning_snapshot:
                failed = QuestionResult(
                    question=text,
                    answer="",
                    status="error",
                    elapsed_ms=int(
                        (time.monotonic() - turn_started) * 1000
                    ),
                    usage={},
                    process=list(process_snapshot),
                    reasoning="".join(reasoning_snapshot),
                    error=detail,
                )
                try:
                    store.append(failed, state=state or {})
                    meta.message_count = len(store.turns())
                    manager.save(meta)
                except Exception:  # noqa: BLE001 - keep original error visible
                    traceback.print_exc()
            events.put(
                (
                    "error",
                    {
                        "message": (
                            "这次请求没完成。可以重试，或者换一个问题。"
                        ),
                        "detail": detail,
                        "process": list(process_snapshot),
                        "reasoning": "".join(reasoning_snapshot),
                    },
                )
            )
        finally:
            events.put(("end", None))

    threading.Thread(target=worker, daemon=True).start()
    stream_started = time.monotonic()

    def next_event() -> tuple[str | None, Any]:
        try:
            return events.get(timeout=2.0)
        except queue.Empty:
            return None, None

    async def stream():
        while True:
            kind, data = await asyncio.to_thread(next_event)
            if kind is None:
                yield _sse(
                    "heartbeat",
                    {
                        "elapsed_ms": int(
                            (time.monotonic() - stream_started) * 1000
                        )
                    },
                )
                continue
            if kind == "status":
                message = _status_message(data)
                if message:
                    yield _sse(
                        "status",
                        {
                            "message": message,
                            "event": data.get("event"),
                            "tool": data.get("tool"),
                        },
                    )
            elif kind == "delta":
                yield _sse("delta", {"text": str(data)})
            elif kind == "reasoning":
                yield _sse("reasoning", {"text": str(data)})
            elif kind == "process":
                yield _sse("process", {"step": data})
            elif kind == "result":
                result = data
                yield _sse(
                    "done",
                    {
                        "answer": result.answer,
                        "status": result.status,
                        "elapsed_ms": result.elapsed_ms,
                        "usage": result.usage,
                        "ask": result.ask,
                        "citations": _citations(record, result),
                        "process": result.process,
                        "reasoning": result.reasoning,
                        "timings": result.timings,
                        "protocol": result.protocol or agent_meta.get("protocol", ""),
                        "profile_version": record.profile_version,
                        "fallback_reason": str(agent_meta.get("fallback_reason", "")),
                    },
                )
            elif kind == "error":
                payload = data if isinstance(data, dict) else {"message": str(data)[:300]}
                yield _sse(
                    "error",
                    {
                        "message": str(payload.get("message", ""))[:300],
                        "detail": str(payload.get("detail", ""))[:300],
                        "process": payload.get("process", []),
                        "reasoning": payload.get("reasoning", ""),
                    },
                )
            elif kind == "cancelled":
                payload = data if isinstance(data, dict) else {}
                yield _sse(
                    "cancelled",
                    {
                        "process": payload.get("process", []),
                        "reasoning": payload.get("reasoning", ""),
                    },
                )
                break
            else:
                break

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


_WEB_DIST = PROJECT_ROOT / "web" / "dist"
if _WEB_DIST.is_dir():
    app.mount("/", StaticFiles(directory=_WEB_DIST, html=True), name="web")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "bookfriend.server:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
    )
