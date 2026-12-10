from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, MutableMapping

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from novel_harness.config import (
    PROJECT_ROOT,
    get_model,
    get_provider_config,
    load_env,
)
from novel_harness.llm import make_client, make_resilient_client
from .agent import BookFriendAgent, QuestionResult
from .book_map import build_book_map, write_book_map
from .context import ContextBudget
from .evaluation import EvalRunner
from .evidence import (
    citations_from_spans,
    mark_quoted,
    rank_spans_for_answer,
    spans_from_tool_trace,
)
from .harness.legacy import materialize_legacy_session
from .harness.shadow import ShadowTurn, diff_legacy_messages, shadow_path
from .harness.store import load_session_readonly
from .harness.projections import default_registry
from .ingest import ingest_bytes, replace_book_text
from .internal_auth import InternalAuthMiddleware
from .journal import JournalEntry, JournalStore
from .knowledge import KnowledgeStore
from .knowledge_db import KnowledgeDB
from .librarian import LibrarianRunner
from .library import BookRecord, Library
from .logging_setup import (
    bind_request_id,
    configure_logging,
    get_request_id,
    new_request_id,
    reset_request_id,
)
from .metrics import MetricsStore, TurnMetrics
from .prior_selection import PriorSelectionRunner
from .probe_judge import ProbeJudge
from .profile import build_profile, load_profile, save_profile
from .reader import apply_reader_note, load_reader, save_reader
from .sessions import SessionManager, SessionMeta
from .state import chat_state
from .turns import TurnRuntime
from .usage import Usage

load_env()

MODEL_ALIAS = os.environ.get("BOOKFRIEND_MODEL", "mimo-flash")
CLAIM_CHECK = os.environ.get(
    "BOOKFRIEND_CLAIM_CHECK", "off"
).strip().lower() in ("1", "on", "true", "yes")
LIBRARY_ROOT = Path(
    os.environ.get(
        "BOOKFRIEND_LIBRARY_ROOT",
        str(PROJECT_ROOT / "data" / "library"),
    )
).expanduser()
MAX_UPLOAD_BYTES = 80 * 1024 * 1024
INTERNAL_AUTH_SECRET = os.environ.get(
    "BOOKFRIEND_INTERNAL_AUTH_SECRET", ""
).strip()

log = configure_logging()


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


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    try:
        await asyncio.to_thread(_recover_interrupted_turns)
    except Exception:  # noqa: BLE001 - startup must still serve the UI
        log.exception("bookfriend: 启动时恢复中断轮次失败")
    yield


app = FastAPI(title="Book Friend", version="0.3", lifespan=_lifespan)


class RequestIdMiddleware:
    """给每个请求绑 request_id，并回写 X-Request-Id 响应头。

    纯 ASGI 实现，避免 BaseHTTPMiddleware 干扰 SSE 流。
    """

    def __init__(self, app: Any):
        self.app = app

    async def __call__(
        self,
        scope: MutableMapping[str, Any],
        receive: Any,
        send: Any,
    ) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        request_id = headers.get("x-request-id", "").strip() or new_request_id()
        token = bind_request_id(request_id)

        async def send_with_id(message: MutableMapping[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                response_headers = list(message.get("headers", []))
                response_headers.append(
                    (b"x-request-id", request_id.encode("latin-1"))
                )
                message = {**message, "headers": response_headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            reset_request_id(token)


app.add_middleware(RequestIdMiddleware)
if INTERNAL_AUTH_SECRET:
    app.add_middleware(InternalAuthMiddleware, secret=INTERNAL_AUTH_SECRET)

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
_TURN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
_TURN_SNAPSHOT_INTERVAL_S = max(
    0.2,
    _env_float("BOOKFRIEND_TURN_SNAPSHOT_INTERVAL_S", 0.75),
)
_turn_runtime_lock = threading.Lock()
_turn_runtimes: OrderedDict[str, TurnRuntime] = OrderedDict()
_active_turn_by_session: dict[str, str] = {}
_send_lock = threading.Lock()
_harness_lock = threading.Lock()
MAX_TURN_RUNTIMES = max(
    8,
    int(os.environ.get("BOOKFRIEND_TURN_RUNTIMES", "128")),
)

library = Library(LIBRARY_ROOT)
_metrics = MetricsStore()
_active_sessions: set[str] = set()
_active_knowledge: set[str] = set()
_active_book_counts: dict[str, int] = {}
_replacing_books: set[str] = set()
# One lock for book-level work state transitions: chat start, knowledge start,
# and corpus replacement. Actual work runs outside the lock.
_work_lock = threading.Lock()
_active_lock = _work_lock
_knowledge_lock = _work_lock
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()
MAX_JOBS = 50
_book_cache: OrderedDict[tuple[str, str], Any] = OrderedDict()
_book_cache_lock = threading.Lock()
_book_cache_size = max(
    1,
    int(os.environ.get("BOOKFRIEND_BOOK_CACHE_SIZE", "8")),
)
_session_books: dict[str, str] = {}
_session_books_lock = threading.Lock()


def _book_for(record: BookRecord) -> Any:
    key = (
        record.id,
        record.corpus_fingerprint or record.created_at,
    )
    with _book_cache_lock:
        book = _book_cache.get(key)
        if book is None:
            book = record.book(library.root)
            _book_cache[key] = book
        else:
            _book_cache.move_to_end(key)
        while len(_book_cache) > _book_cache_size:
            _book_cache.popitem(last=False)
        return book


def _begin_session_work(session_id: str, book_id: str) -> bool:
    with _work_lock:
        if book_id in _replacing_books:
            return False
        if session_id in _active_sessions:
            return False
        _active_sessions.add(session_id)
        _active_book_counts[book_id] = (
            _active_book_counts.get(book_id, 0) + 1
        )
        return True


def _end_session_work(session_id: str, book_id: str) -> None:
    with _work_lock:
        _active_sessions.discard(session_id)
        remaining = _active_book_counts.get(book_id, 0) - 1
        if remaining > 0:
            _active_book_counts[book_id] = remaining
        else:
            _active_book_counts.pop(book_id, None)


def _prune_turn_runtimes_locked() -> None:
    while len(_turn_runtimes) > MAX_TURN_RUNTIMES:
        oldest_id, oldest = next(iter(_turn_runtimes.items()))
        if oldest.status == "running":
            break
        _turn_runtimes.pop(oldest_id, None)


def _remember_turn(runtime: TurnRuntime) -> None:
    with _turn_runtime_lock:
        _turn_runtimes[runtime.turn_id] = runtime
        _turn_runtimes.move_to_end(runtime.turn_id)
        _prune_turn_runtimes_locked()


def _get_turn(turn_id: str) -> TurnRuntime | None:
    with _turn_runtime_lock:
        runtime = _turn_runtimes.get(turn_id)
        if runtime is not None:
            _turn_runtimes.move_to_end(turn_id)
        return runtime


def _set_active_turn(session_id: str, turn_id: str) -> None:
    with _turn_runtime_lock:
        _active_turn_by_session[session_id] = turn_id


def _clear_active_turn(session_id: str, turn_id: str) -> None:
    with _turn_runtime_lock:
        if _active_turn_by_session.get(session_id) == turn_id:
            _active_turn_by_session.pop(session_id, None)
        _prune_turn_runtimes_locked()


def _active_turn(session_id: str) -> TurnRuntime | None:
    with _turn_runtime_lock:
        turn_id = _active_turn_by_session.get(session_id)
        if not turn_id:
            return None
        runtime = _turn_runtimes.get(turn_id)
        if runtime is not None:
            _turn_runtimes.move_to_end(turn_id)
        return runtime


def _set_active_meta(
    meta: SessionMeta,
    turn_id: str,
    question: str,
    started_at: str,
) -> None:
    meta.active_turn_id = turn_id
    meta.active_question = question
    meta.active_started_at = started_at
    meta.active_status = "running"
    meta.pending_ask = None


def _clear_active_meta(meta: SessionMeta) -> None:
    meta.active_turn_id = ""
    meta.active_question = ""
    meta.active_started_at = ""
    meta.active_status = ""


def _finalize_meta(
    meta: SessionMeta,
    store: Any,
    manager: SessionManager,
) -> None:
    meta.message_count = len(store.turns())
    meta.answered_count = _answered_count(store)
    _clear_active_meta(meta)
    manager.save(meta)


def _elapsed_from_start(start_ts: str, snapshot: dict[str, Any]) -> int:
    saved = int(snapshot.get("elapsed_ms") or 0)
    if saved > 0:
        return saved
    try:
        started = datetime.fromisoformat(start_ts)
        return max(
            0,
            int((datetime.now(timezone.utc) - started).total_seconds() * 1000),
        )
    except (TypeError, ValueError):
        return 0


def _recover_pending_turn(
    record: BookRecord,
    meta: SessionMeta,
    manager: SessionManager,
    store: Any,
    start: dict[str, Any],
) -> bool:
    """Close a turn whose worker is gone as ``interrupted``.

    This is the local analogue of DSH's synthetic closers: the open turn stays
    in the log, partial reader-visible text is preserved, and the session gains
    a final record instead of silently losing the question.
    """

    turn_id = str(start.get("turn_id") or "")
    if not turn_id or store.turn_by_id(turn_id) is not None:
        return False
    snapshot = store.turn_snapshot(turn_id) or {}
    text = str(snapshot.get("text") or "")
    answer = text.strip()
    elapsed_ms = _elapsed_from_start(str(start.get("ts") or ""), snapshot)
    result = QuestionResult(
        question=str(start.get("question") or ""),
        answer=answer,
        status="interrupted",
        elapsed_ms=elapsed_ms,
        usage={},
        turn_id=turn_id,
        error="上一轮在服务重启时中断",
        reasoning=str(snapshot.get("reasoning") or ""),
        process=snapshot.get("process") or [],
        trace=[
            {
                "ts_ms": elapsed_ms,
                "event": "recovery_interrupted",
                "turn_id": turn_id,
            }
        ],
    )
    store.append(result, corpus_fingerprint=record.corpus_fingerprint)
    if meta.title == "新对话" and result.question:
        meta.title = " ".join(result.question.split())[:28]
    try:
        _append_journal(record, meta, store, result)
    except Exception:  # noqa: BLE001 - recovery must keep the turn readable
        log.exception("bookfriend: 写入中断轮次的 journal 失败")
    log.warning(
        "bookfriend: 恢复中断轮次 session=%s turn=%s",
        meta.id,
        turn_id,
    )
    return True


def _ensure_session_turn_state(
    record: BookRecord,
    meta: SessionMeta,
    manager: SessionManager,
    store: Any | None = None,
) -> bool:
    """Lazily close turns whose in-process runtime no longer exists."""

    runtime = _active_turn(meta.id)
    if runtime is not None and not runtime.closed:
        return False
    store = store or manager.store(meta)
    pending = store.pending_turn_starts()
    if not pending:
        if meta.active_turn_id or meta.active_status:
            _clear_active_meta(meta)
            manager.save(meta, touch=False)
        return False
    changed = False
    for start in pending:
        changed = _recover_pending_turn(record, meta, manager, store, start) or changed
    if changed:
        _finalize_meta(meta, store, manager)
    return changed


def _recover_interrupted_turns() -> None:
    """Startup scan: no open turn may outlive its worker silently."""

    for record in library.list():
        manager = SessionManager(record)
        for meta in manager.list():
            try:
                _ensure_session_turn_state(record, meta, manager)
            except Exception:  # noqa: BLE001 - one bad session must not block startup
                log.exception(
                    "bookfriend: 恢复会话 %s 的中断轮次失败",
                    meta.id,
                )


def _active_turn_payload(
    record: BookRecord,
    meta: SessionMeta,
    store: Any,
) -> dict[str, Any] | None:
    runtime = _active_turn(meta.id)
    if runtime is not None:
        if runtime.closed:
            return None
        snapshot = runtime.snapshot()
        start = store.active_turn() or {}
        return {
            "turn_id": runtime.turn_id,
            "question": runtime.question,
            "status": "running",
            "status_text": snapshot["status_text"],
            "text": snapshot["text"],
            "reasoning": snapshot["reasoning"],
            "process": snapshot["process"],
            "last_event_seq": snapshot["last_event_seq"],
            "elapsed_ms": snapshot["elapsed_ms"],
            "started_at": str(start.get("started_at") or ""),
            "interrupted": False,
        }
    active = store.active_turn()
    if active is None:
        return None
    return {
        **active,
        "status": "interrupted",
        "status_text": active.get("status_text") or "已中断",
        "interrupted": True,
    }


def _start_turn_snapshotter(
    store: Any,
    runtime: TurnRuntime,
    shadow: ShadowTurn | None = None,
) -> None:
    """Periodically project the live draft into the session log."""

    def loop() -> None:
        last_seq = -1
        while not runtime.closed:
            time.sleep(_TURN_SNAPSHOT_INTERVAL_S)
            snapshot = runtime.snapshot()
            seq = int(snapshot["last_event_seq"])
            if seq == last_seq:
                continue
            try:
                store.append_turn_snapshot(
                    runtime.turn_id,
                    status=str(snapshot["status"]),
                    status_text=str(snapshot["status_text"]),
                    text=str(snapshot["text"]),
                    reasoning=str(snapshot["reasoning"]),
                    process=list(snapshot["process"]),
                    last_event_seq=seq,
                    elapsed_ms=int(snapshot["elapsed_ms"]),
                )
                if shadow is not None:
                    shadow.attempt(
                        text=str(snapshot["text"]),
                        reasoning=str(snapshot["reasoning"]),
                        process=list(snapshot["process"]),
                        status_text=str(snapshot["status_text"]),
                        elapsed_ms=int(snapshot["elapsed_ms"]),
                        last_event_seq=seq,
                    )
                last_seq = seq
            except Exception:  # noqa: BLE001 - persistence must not kill the turn
                log.exception(
                    "bookfriend: 保存轮次快照失败 session=%s turn=%s",
                    runtime.session_id,
                    runtime.turn_id,
                )

    threading.Thread(target=loop, daemon=True).start()


def _start_shadow_turn(
    record: BookRecord,
    meta: SessionMeta,
    session_id: str,
    turn_id: str,
    question: str,
) -> ShadowTurn | None:
    """Best-effort parallel harness log; never break the legacy turn."""

    try:
        return ShadowTurn(
            shadow_path(record.sessions_dir, session_id),
            session_id=session_id,
            book_id=record.id,
            title=meta.title,
            turn_id=turn_id,
            question=question,
            corpus_fingerprint=record.corpus_fingerprint,
        )
    except Exception:  # noqa: BLE001 - shadow is diagnostic, not user-facing
        log.exception("bookfriend: 启动 harness shadow 失败")
        return None


def _finish_shadow_turn(
    shadow: ShadowTurn | None,
    result: QuestionResult,
) -> None:
    if shadow is None:
        return
    try:
        shadow.finish(result)
    except Exception:  # noqa: BLE001 - shadow is diagnostic, not user-facing
        log.exception("bookfriend: 写 harness shadow 失败")


def _last_event_id(request: Request) -> int:
    raw = request.headers.get("last-event-id", "").strip()
    if not raw:
        return 0
    try:
        return max(0, int(raw))
    except ValueError:
        return 0


_RETRY_EVENTS = frozenset(
    {
        "quote_retry",
        "quote_request_retry",
        "length_retry",
        "source_retry",
        "step_timeout",
        "turn_deadline",
        "planning_retry",
        "half_retry",
        "raw_tool_retry",
        "forced_quality_retry",
    }
)


def _record_turn_metrics(
    session_id: str,
    turn_id: str,
    result: QuestionResult,
    *,
    fallback_reason: str = "",
    error_kind: str = "",
) -> None:
    try:
        quoted = sum(
            1
            for citation in (result.citations or [])
            if citation.get("kind") == "quoted"
        )
        retries = sum(
            1
            for event in (result.trace or [])
            if event.get("event") in _RETRY_EVENTS
        )
        _metrics.record(
            TurnMetrics(
                ts=datetime.now(timezone.utc).isoformat(),
                session_id=session_id,
                turn_id=turn_id,
                status=result.status,
                elapsed_ms=int(result.elapsed_ms or 0),
                ttft_ms=int(result.timings.get("first_delta_ms", 0) or 0),
                llm_calls=int(result.usage.get("llm_calls", 0) or 0),
                tool_calls=int(result.usage.get("tool_calls", 0) or 0),
                quoted=quoted,
                chars=len(result.answer or ""),
                prompt_tokens=int(
                    result.usage.get("prompt_tokens", 0) or 0
                ),
                completion_tokens=int(
                    result.usage.get("completion_tokens", 0) or 0
                ),
                retries=retries,
                fallback_reason=fallback_reason,
                error_kind=error_kind,
            )
        )
    except Exception:  # noqa: BLE001 - metrics must never break a turn
        log.exception("bookfriend: metrics record failed")


def _begin_knowledge_run(book_id: str) -> bool:
    with _work_lock:
        if book_id in _replacing_books:
            return False
        if book_id in _active_knowledge:
            return False
        _active_knowledge.add(book_id)
        return True


def _end_knowledge_run(book_id: str) -> None:
    with _work_lock:
        _active_knowledge.discard(book_id)


def _begin_book_replace(book_id: str) -> str:
    with _work_lock:
        if book_id in _replacing_books:
            return "这本书正在替换正文"
        if _active_book_counts.get(book_id, 0):
            return "这本书还有正在进行的对话，结束或停止后再替换"
        if book_id in _active_knowledge:
            return "这本书正在整理知识或建图，完成后再替换"
        _replacing_books.add(book_id)
        return ""


def _end_book_replace(book_id: str) -> None:
    with _work_lock:
        _replacing_books.discard(book_id)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _prune_jobs_locked() -> None:
    if len(_jobs) <= MAX_JOBS:
        return
    finished = [
        item
        for item in _jobs.items()
        if item[1].get("status") != "running"
    ]
    ordered = sorted(
        finished,
        key=lambda item: str(item[1].get("created_at", "")),
    )
    for job_id, _job in ordered[: max(0, len(_jobs) - MAX_JOBS)]:
        _jobs.pop(job_id, None)


def _submit_job(
    book_id: str,
    kind: str,
    busy_detail: str,
    work: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    """把长任务放到后台线程，立即返回 job_id 供轮询。

    同步接口会占住线程池并可能撞上网关超时；异步模式下网关只需短超时。
    """
    if not _begin_knowledge_run(book_id):
        raise HTTPException(status_code=409, detail=busy_detail)
    job_id = uuid.uuid4().hex[:12]
    job: dict[str, Any] = {
        "job_id": job_id,
        "book_id": book_id,
        "kind": kind,
        "status": "running",
        "result": None,
        "error": "",
        "created_at": _now_iso(),
        "finished_at": "",
    }
    with _jobs_lock:
        _jobs[job_id] = job
        _prune_jobs_locked()

    def runner() -> None:
        try:
            job["result"] = work()
            job["status"] = "succeeded"
        except HTTPException as exc:
            job["status"] = "failed"
            job["error"] = str(exc.detail)[:300]
        except Exception as exc:  # noqa: BLE001 - job must report, not crash
            log.exception("bookfriend: 知识任务失败")
            job["status"] = "failed"
            job["error"] = f"{type(exc).__name__}: {exc}"[:300]
        finally:
            job["finished_at"] = _now_iso()
            _end_knowledge_run(book_id)

    threading.Thread(target=runner, daemon=True).start()
    return {
        "job_id": job_id,
        "kind": kind,
        "status": job["status"],
        "created_at": job["created_at"],
    }


def _read_json_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _knowledge_reports(record: BookRecord) -> dict[str, Any]:
    selection = _read_json_file(
        record.knowledge_root / "prior_selection.json"
    )
    evaluation = _read_json_file(record.knowledge_root / "eval_report.json")
    return {"selection": selection, "eval": evaluation}


def _make_probe_judge() -> ProbeJudge:
    model = get_model(MODEL_ALIAS)
    provider = get_provider_config(model.provider)
    if not provider.api_key:
        raise HTTPException(status_code=400, detail="未配置模型 API key")
    return ProbeJudge(make_client(provider, model))


def _knowledge_overview(record: BookRecord) -> dict[str, Any]:
    db = KnowledgeDB(record.knowledge_root)
    data = db.overview(record.id)
    reports = _knowledge_reports(record)
    selection = reports.get("selection") or {}
    evaluation = reports.get("eval") or {}
    data["last_selection"] = (
        {
            key: selection.get(key)
            for key in (
                "status",
                "approved",
                "winner_id",
                "reason",
                "selection_probes",
                "holdout_probes",
                "created_at",
            )
        }
        if selection
        else None
    )
    data["last_eval"] = (
        {
            key: evaluation.get(key)
            for key in (
                "status",
                "passed",
                "passed_count",
                "total",
                "pass_rate",
                "min_pass_rate",
                "previous_pass_rate",
                "delta",
                "created_at",
            )
        }
        if evaluation
        else None
    )
    return data


class ChatIn(BaseModel):
    text: str
    turn_id: str = ""


class KnowledgeRunIn(BaseModel):
    max_entries: int = 12


class BookMapRunIn(BaseModel):
    max_chapters: int = 24


class SelectionRunIn(BaseModel):
    max_candidates: int = 3


class EvalRunIn(BaseModel):
    min_pass_rate: float = 0.8


class WikiActionIn(BaseModel):
    reason: str = ""


def _record_or_404(book_id: str) -> BookRecord:
    record = library.get(book_id)
    if record is None:
        raise HTTPException(status_code=404, detail="找不到这本书")
    return record


def _invalidate_knowledge(record: BookRecord) -> None:
    """Archive book-level knowledge whose source coordinates changed."""

    knowledge = KnowledgeStore(record.knowledge_root)
    for entry in knowledge.wiki.entries():
        if entry.status != "archived":
            knowledge.wiki.archive(entry.id, "语料已替换")
    for prior in knowledge.priors.entries(book_id=record.id):
        if prior.status != "archived":
            knowledge.priors.archive(prior.id, "语料已替换")
    KnowledgeDB(record.knowledge_root).sync()


def _session_or_404(session_id: str) -> tuple[BookRecord, SessionMeta, SessionManager]:
    with _session_books_lock:
        cached_book_id = _session_books.get(session_id)
    if cached_book_id:
        record = library.get(cached_book_id)
        if record is not None:
            manager = SessionManager(record)
            meta = manager.get(session_id)
            if meta is not None:
                return record, meta, manager
        with _session_books_lock:
            _session_books.pop(session_id, None)
    for record in library.list():
        manager = SessionManager(record)
        meta = manager.get(session_id)
        if meta is not None:
            with _session_books_lock:
                _session_books[session_id] = record.id
            return record, meta, manager
    raise HTTPException(status_code=404, detail="找不到这个会话")


def _ensure_harness_session(
    record: BookRecord,
    meta: SessionMeta,
    manager: SessionManager,
) -> Path:
    """Return the harness log for a legacy session, backfilling it once.

    Backfill is a read-path migration: old sessions keep their turn-level JSONL
    as the import source, while every reader sees the same event projection.
    """

    path = shadow_path(record.sessions_dir, meta.id)
    if path.is_file():
        return path
    with _harness_lock:
        if not path.is_file():
            materialize_legacy_session(
                manager.store(meta).path,
                path,
                session_id=meta.id,
                book_id=record.id,
                title=meta.title,
            )
    return path


def _harness_view(
    record: BookRecord,
    meta: SessionMeta,
    session: Any,
) -> dict[str, Any]:
    view = default_registry().session_view(session)
    view["book"] = record.to_dict()
    projections = view["projections"]
    if projections.get("pendingAsk") is None and meta.pending_ask:
        projections["pendingAsk"] = meta.pending_ask
    current_fingerprint = record.corpus_fingerprint
    for message in projections["transcript"]["messages"]:
        if message.get("role") != "assistant":
            continue
        fingerprint = str(message.get("corpus_fingerprint") or "")
        message["stale_corpus"] = bool(
            current_fingerprint
            and fingerprint
            and fingerprint != current_fingerprint
        )
    return view


def _profile_updater(
    record: BookRecord,
) -> Callable[[str, str, str], dict[str, Any]]:
    def update(kind: str, note: str, action: str) -> dict[str, Any]:
        current = load_reader(
            record.root,
            record.id,
            legacy_profile_path=record.profile_path,
        )
        updated = apply_reader_note(current, kind, note, action)
        if updated is None:
            return {
                "updated": False,
                "version": current.version,
                "note": (
                    "阅读偏好里没找到这条，可能已经删了或写法不同。"
                    if action == "remove"
                    else "这条已经在阅读偏好里了。"
                ),
            }
        save_reader(record.root, updated)
        record.reader_version = updated.version
        record.save()
        return {
            "updated": True,
            "version": updated.version,
            "kind": kind,
            "action": action,
            "note": note,
        }

    return update


def _session_prior(
    record: BookRecord,
    meta: SessionMeta,
) -> tuple[str, str]:
    prior_id = str(getattr(meta, "prior_id", "") or "").strip()
    if not prior_id:
        return "", ""
    try:
        prior = KnowledgeStore(record.knowledge_root).priors.current(prior_id)
    except Exception:  # noqa: BLE001 - prior is optional context
        log.exception("bookfriend: 未处理异常")
        return "", ""
    if prior is None or prior.status not in ("active", "superseded"):
        return "", ""
    return prior.content, prior.id


def _make_agent(
    record: BookRecord,
    *,
    token_calibration: float = 1.0,
    reading_prior: str = "",
    reading_prior_id: str = "",
) -> BookFriendAgent:
    model = get_model(MODEL_ALIAS)
    provider = get_provider_config(model.provider)
    if not provider.api_key:
        raise RuntimeError("未配置模型 API key")
    book = _book_for(record)
    profile = load_profile(record.profile_path)
    reader_profile = load_reader(
        record.root,
        record.id,
        legacy_profile_path=record.profile_path,
    )
    max_tokens = _env_int("BOOKFRIEND_MAX_OUTPUT_TOKENS", 4_096) or None
    client = make_resilient_client(
        provider,
        model,
        os.environ.get("BOOKFRIEND_FALLBACK_MODEL", ""),
    )
    return BookFriendAgent(
        book,
        provider,
        model,
        client=client,
        max_steps=_env_int("BOOKFRIEND_MAX_STEPS", 12),
        max_tool_calls=_env_int("BOOKFRIEND_MAX_TOOL_CALLS", 12),
        time_budget_s=_env_float("BOOKFRIEND_TIME_BUDGET_S", 180.0),
        max_tokens=max_tokens,
        temperature=float(os.environ.get("BOOKFRIEND_TEMPERATURE", "0.5")),
        budget=ContextBudget.from_env(),
        token_calibration=token_calibration,
        reading_prior=reading_prior,
        reading_prior_id=reading_prior_id,
        book_title=record.title,
        profile=profile,
        reader_profile=reader_profile,
        memory_root=record.memory_root,
        knowledge=KnowledgeStore(record.knowledge_root),
        profile_update=_profile_updater(record),
    )


def _is_current_turn(
    turn: dict[str, Any],
    corpus_fingerprint: str | None,
    fallback_fingerprint: str,
) -> bool:
    if not corpus_fingerprint:
        return True
    turn_fingerprint = str(
        turn.get("corpus_fingerprint") or fallback_fingerprint or ""
    )
    return bool(turn_fingerprint and turn_fingerprint == corpus_fingerprint)


def _answered_count(store: Any) -> int:
    return sum(
        1
        for turn in store.turns()
        if turn.get("status") not in ("cancelled", "error")
    )


def _looks_like_followup(text: str) -> bool:
    """Heuristic: explicit continuations should keep the previous stance."""

    stripped = str(text or "").strip()
    if not stripped:
        return False
    if stripped in {
        "继续",
        "接着说",
        "然后呢",
        "展开",
        "详细说",
        "展开说说",
        "还有呢",
        "真的吗",
        "是吗",
        "怎么说",
    }:
        return True
    return stripped.startswith(
        (
            "继续",
            "接着",
            "然后",
            "那",
            "为什么",
            "怎么",
            "展开",
            "详细",
            "再说",
            "还有",
            "可是",
            "但是",
            "所以",
            "如果是",
            "有没有",
        )
    )


def _last_answer(
    store: Any,
    *,
    corpus_fingerprint: str | None = None,
    fallback_fingerprint: str = "",
) -> str:
    for turn in reversed(store.turns()):
        if turn.get("status") in ("cancelled", "error"):
            continue
        if not _is_current_turn(
            turn,
            corpus_fingerprint,
            fallback_fingerprint,
        ):
            continue
        answer = str(turn.get("answer", "")).strip()
        if answer:
            return answer
    return ""


def _last_tools(
    store: Any,
    *,
    corpus_fingerprint: str | None = None,
    fallback_fingerprint: str = "",
) -> list[str]:
    turns = store.turns()
    if not turns:
        return []
    last = turns[-1]
    if last.get("status") in ("cancelled", "error"):
        return []
    trace = last.get("tool_trace", [])
    if not _is_current_turn(
        last,
        corpus_fingerprint,
        fallback_fingerprint,
    ):
        return []
    return [
        str(item.get("tool"))
        for item in trace
        if isinstance(item, dict)
    ]


def _citations_from_trace(
    record: BookRecord,
    tool_trace: list[dict[str, Any]],
    answer: str = "",
) -> list[dict[str, Any]]:
    spans = spans_from_tool_trace(tool_trace)
    if answer:
        spans = mark_quoted(
            spans,
            BookFriendAgent.extract_quoted_texts(answer, min_len=8),
        )
    # Quoted spans are the answer's actual evidence.  Read/search spans are
    # useful as "what was checked", but a broad search can produce dozens of
    # them; rank by answer overlap and keep the panel bounded.
    selected = rank_spans_for_answer(spans, answer, limit=12)
    return citations_from_spans(selected, text_limit=500)


def _turn_fingerprint(turn: dict[str, Any], meta: SessionMeta) -> str:
    return str(turn.get("corpus_fingerprint") or meta.corpus_fingerprint)


def _turn_is_stale(
    record: BookRecord,
    turn: dict[str, Any],
    meta: SessionMeta,
) -> bool:
    if not record.corpus_fingerprint:
        return False
    return _turn_fingerprint(turn, meta) != record.corpus_fingerprint


def _turn_citations(
    record: BookRecord,
    turn: dict[str, Any],
    meta: SessionMeta,
) -> list[dict[str, Any]]:
    if turn.get("status") in ("cancelled", "error"):
        return []
    if _turn_is_stale(record, turn, meta):
        return []
    stored = turn.get("citations")
    if isinstance(stored, list) and stored:
        return stored
    return _citations_from_trace(
        record,
        turn.get("tool_trace", []),
        str(turn.get("answer", "")),
    )


def _citations(record: BookRecord, result: Any) -> list[dict[str, Any]]:
    stored = getattr(result, "citations", None)
    if isinstance(stored, list) and stored:
        return stored
    return _citations_from_trace(
        record,
        result.tool_trace,
        getattr(result, "answer", ""),
    )


def _journal_store(record: BookRecord) -> JournalStore:
    return JournalStore(record.knowledge_root / "journal.jsonl")


def _append_journal(
    record: BookRecord,
    meta: SessionMeta,
    store: Any,
    result: QuestionResult,
) -> None:
    try:
        turn = len(store.turns())
        tool_names = [
            str(item.get("tool"))
            for item in result.tool_trace
            if isinstance(item, dict) and item.get("tool")
        ]
        entry = JournalEntry(
            id=f"{meta.id}:{turn}",
            book_id=record.id,
            session_id=meta.id,
            turn=turn,
            status=result.status,
            question=result.question,
            answer_excerpt=result.answer,
            error=result.error,
            tool_names=tool_names,
            citations=(
                []
                if result.status in ("cancelled", "error")
                else (
                    result.citations
                    if getattr(result, "citations", None)
                    else _citations_from_trace(
                        record, result.tool_trace, result.answer
                    )
                )
            ),
            corpus_fingerprint=record.corpus_fingerprint,
        )
        _journal_store(record).append(entry)
    except Exception:  # noqa: BLE001 - journal must not fail a completed turn
        log.exception("bookfriend: 未处理异常")


def _backfill_journal(
    record: BookRecord,
    meta: SessionMeta,
    store: Any,
) -> None:
    try:
        journal = _journal_store(record)
        existing = {
            entry.id for entry in journal.entries(session_id=meta.id)
        }
        for index, turn in enumerate(store.turns(), 1):
            if not isinstance(turn, dict):
                continue
            question = str(turn.get("question", "")).strip()
            if not question:
                continue
            entry_id = f"{meta.id}:{index}"
            if entry_id in existing:
                continue
            status = str(turn.get("status", "ok"))
            paused = status in ("cancelled", "error")
            entry = JournalEntry(
                id=entry_id,
                book_id=record.id,
                session_id=meta.id,
                turn=index,
                status=status,
                question=question,
                answer_excerpt=(
                    "（已停止）"
                    if status == "cancelled"
                    else (
                        ""
                        if status == "error"
                        else str(turn.get("answer", ""))
                    )
                ),
                error=str(turn.get("error", "")),
                tool_names=[
                    str(item.get("tool"))
                    for item in turn.get("tool_trace", [])
                    if isinstance(item, dict) and item.get("tool")
                ],
                citations=(
                    []
                    if paused
                    else (
                        turn.get("citations")
                        if isinstance(turn.get("citations"), list)
                        and turn.get("citations")
                        else _citations_from_trace(
                            record,
                            turn.get("tool_trace", []),
                            str(turn.get("answer", "")),
                        )
                    )
                ),
                created_at=str(turn.get("ts", "")),
                corpus_fingerprint=str(
                    turn.get("corpus_fingerprint")
                    or meta.corpus_fingerprint
                ),
            )
            journal.append(entry)
    except Exception:  # noqa: BLE001 - backfill is best-effort
        log.exception("bookfriend: 未处理异常")


def _journal_anchors(
    record: BookRecord,
    session_id: str,
    fallback_fingerprint: str = "",
) -> dict[str, list[str]]:
    try:
        return _journal_store(record).anchors_by_question(
            session_id,
            corpus_fingerprint=record.corpus_fingerprint,
            fallback_fingerprint=fallback_fingerprint,
        )
    except Exception:  # noqa: BLE001 - anchors are best-effort
        log.exception("bookfriend: 未处理异常")
        return {}


def _status_message(event: dict[str, Any]) -> str:
    kind = event.get("event")
    if kind == "llm_start":
        return "在翻书"
    if kind == "rewrite":
        return "重新整理回答"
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
        return "在翻章节卡"
    if tool == "wiki_search":
        return "在翻知识库"
    if tool == "wiki_get":
        return "在展开知识条目"
    if tool == "web_search":
        return "在查书外资料"
    if tool == "research":
        return "在串几条线索"
    if tool == "ask_user":
        return "想问你一件事"
    if tool == "update_reading_profile":
        return "记一下你的偏好"
    return ""


def _sse(
    event: str,
    data: dict[str, Any],
    *,
    event_id: int | None = None,
) -> str:
    prefix = f"id: {event_id}\n" if event_id is not None else ""
    return (
        f"{prefix}event: {event}\n"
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
        "fallback_model": os.environ.get("BOOKFRIEND_FALLBACK_MODEL", ""),
        "api_key_configured": bool(provider.api_key),
        "web_built": _WEB_DIST.is_dir(),
        "library": str(LIBRARY_ROOT),
        "context": ContextBudget.from_env().to_dict(),
        "max_output_tokens": provider.max_output_tokens,
    }


@app.get("/api/metrics")
def metrics_snapshot() -> dict[str, object]:
    return _metrics.snapshot()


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


def _auto_profile_enabled() -> bool:
    return (
        os.environ.get("BOOKFRIEND_AUTO_PROFILE", "on").strip().lower()
        not in ("", "0", "off", "none", "false")
    )


def _use_prior() -> bool:
    """Whether new sessions should pin the book-level reading prior.

    The prior-selection loop is an experiment, not the product's main memory.
    Keep it opt-in so reader preferences and the book map are the defaults.
    """

    return (
        os.environ.get("BOOKFRIEND_USE_PRIOR", "off").strip().lower()
        not in ("", "0", "off", "none", "false")
    )


def _build_profile_async(record: BookRecord) -> None:
    """后台生成阅读档案。

    阅读档案是导航，不是证据；失败不影响聊天。可用
    BOOKFRIEND_AUTO_PROFILE=off 关闭（会消耗模型额度）。
    """
    if not _auto_profile_enabled():
        return
    try:
        model = get_model(MODEL_ALIAS)
        provider = get_provider_config(model.provider)
        if not provider.api_key:
            return
        client = make_client(provider, model)
        book = _book_for(record)
        profile = build_profile(
            client,
            book,
            title=record.title,
            author=record.author,
            usage=Usage(),
        )
        # The book may have been replaced while the model call was running.
        # Check and write under the work lock so a concurrent replacement
        # cannot slip between the fingerprint check and record.save().
        with _work_lock:
            latest = library.get(record.id)
            if (
                latest is None
                or latest.corpus_fingerprint != record.corpus_fingerprint
            ):
                return
            record = latest
            existing = load_profile(record.profile_path)
            if existing is not None:
                profile.overlay = existing.overlay
                profile.boundaries = existing.boundaries
                profile.angles = existing.angles
                profile.version = existing.version + 1
            save_profile(record.profile_path, profile)
            record.profile_version = profile.version
            record.save()
    except Exception:  # noqa: BLE001 - profile is optional context
        log.exception("bookfriend: 生成阅读档案失败")


@app.post("/api/books")
async def create_book(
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
        record = await run_in_threadpool(
            ingest_bytes,
            library,
            data=data,
            title=clean_title,
            author=author.strip(),
            source_file=file.filename or "",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        log.exception("bookfriend: 未处理异常")
        raise HTTPException(
            status_code=500,
            detail="读入这本书时出错了；文件没有丢，可以重试或换一个编码。",
        ) from exc
    threading.Thread(
        target=_build_profile_async,
        args=(record,),
        daemon=True,
    ).start()
    return record.to_dict()


@app.post("/api/books/{book_id}/replace")
async def replace_book(
    book_id: str,
    file: UploadFile = File(...),
    title: str = Form(""),
    author: str = Form(""),
) -> dict[str, Any]:
    _record_or_404(book_id)
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="文件是空的")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件太大（上限 80MB）")
    busy = _begin_book_replace(book_id)
    if busy:
        raise HTTPException(status_code=409, detail=busy)
    try:
        # Re-read after acquiring the guard: the record may have changed while
        # the upload was being read.
        record = _record_or_404(book_id)
        previous_fingerprint = record.corpus_fingerprint
        try:
            record = await run_in_threadpool(
                replace_book_text,
                record,
                data=data,
                title=title.strip() or None,
                author=author.strip() if author.strip() else None,
                source_file=file.filename or "",
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            log.exception("bookfriend: 替换正文失败")
            raise HTTPException(
                status_code=500,
                detail="替换正文失败；旧正文已尽量保留，可以重试。",
            ) from exc
        changed = record.corpus_fingerprint != previous_fingerprint
        if changed:
            manager = SessionManager(record)
            for meta in manager.list():
                if (
                    meta.corpus_fingerprint != record.corpus_fingerprint
                    and meta.pending_ask is not None
                ):
                    meta.pending_ask = None
                    manager.save(meta)
            try:
                _invalidate_knowledge(record)
            except Exception:  # noqa: BLE001 - book text is already replaced
                log.exception("bookfriend: 替换后归档知识失败")
            threading.Thread(
                target=_build_profile_async,
                args=(record,),
                daemon=True,
            ).start()
        return get_book(book_id)
    finally:
        _end_book_replace(book_id)


@app.get("/api/books/{book_id}")
def get_book(book_id: str) -> dict[str, Any]:
    record = _record_or_404(book_id)
    profile = load_profile(record.profile_path)
    reader = load_reader(
        record.root,
        record.id,
        legacy_profile_path=record.profile_path,
    )
    book = _book_for(record)
    return {
        "book": record.to_dict(),
        "profile": profile.to_dict() if profile else None,
        "reader_profile": reader.to_dict(),
        "chapters": book.describe().get("chapters", []),
    }


@app.post("/api/books/{book_id}/book-map/build")
def build_book_map_endpoint(
    book_id: str,
    payload: BookMapRunIn,
    async_mode: bool = Query(False, alias="async"),
) -> dict[str, Any]:
    record = _record_or_404(book_id)
    if async_mode:
        return _submit_job(
            book_id,
            "book_map",
            "这本书正在建阅读地图",
            lambda: _do_build_book_map(record, payload),
        )
    return _run_knowledge_sync(
        book_id,
        "这本书正在建阅读地图",
        "建阅读地图失败",
        lambda: _do_build_book_map(record, payload),
    )


@app.get("/api/books/{book_id}/knowledge/overview")
def knowledge_overview(book_id: str) -> dict[str, Any]:
    record = _record_or_404(book_id)
    return _knowledge_overview(record)


@app.get("/api/books/{book_id}/knowledge/wiki")
def knowledge_wiki(
    book_id: str,
    q: str = "",
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    record = _record_or_404(book_id)
    db = KnowledgeDB(record.knowledge_root)
    if q.strip():
        return db.search_wiki(
            record.id,
            q,
            status=status or "",
            limit=limit,
        )
    return db.list_wiki(record.id, status=status, limit=limit)


@app.get("/api/books/{book_id}/knowledge/priors")
def knowledge_priors(
    book_id: str,
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    record = _record_or_404(book_id)
    return KnowledgeDB(record.knowledge_root).list_priors(
        record.id,
        status=status,
        limit=limit,
    )


@app.get("/api/books/{book_id}/knowledge/probes")
def knowledge_probes(
    book_id: str,
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    record = _record_or_404(book_id)
    return KnowledgeDB(record.knowledge_root).list_probes(
        record.id,
        status=status,
        limit=limit,
    )


@app.get("/api/books/{book_id}/knowledge/reports")
def knowledge_reports(book_id: str) -> dict[str, Any]:
    record = _record_or_404(book_id)
    return _knowledge_reports(record)


@app.post("/api/books/{book_id}/knowledge/wiki/{entry_id}/promote")
def knowledge_wiki_promote(
    book_id: str,
    entry_id: str,
) -> dict[str, Any]:
    record = _record_or_404(book_id)
    try:
        entry = KnowledgeStore(record.knowledge_root).wiki.promote(entry_id)
        KnowledgeDB(record.knowledge_root).sync()
        return entry.to_dict()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="找不到这条 Wiki") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/books/{book_id}/knowledge/wiki/{entry_id}/quarantine")
def knowledge_wiki_quarantine(
    book_id: str,
    entry_id: str,
    payload: WikiActionIn,
) -> dict[str, Any]:
    record = _record_or_404(book_id)
    try:
        entry = KnowledgeStore(record.knowledge_root).wiki.quarantine(
            entry_id,
            payload.reason or "手动隔离",
        )
        KnowledgeDB(record.knowledge_root).sync()
        return entry.to_dict()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="找不到这条 Wiki") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/books/{book_id}/knowledge/wiki/{entry_id}/archive")
def knowledge_wiki_archive(
    book_id: str,
    entry_id: str,
    payload: WikiActionIn,
) -> dict[str, Any]:
    record = _record_or_404(book_id)
    try:
        entry = KnowledgeStore(record.knowledge_root).wiki.archive(
            entry_id,
            payload.reason or "手动归档",
        )
        KnowledgeDB(record.knowledge_root).sync()
        return entry.to_dict()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="找不到这条 Wiki") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _do_build_book_map(
    record: BookRecord,
    payload: BookMapRunIn,
) -> dict[str, Any]:
    model = get_model(MODEL_ALIAS)
    provider = get_provider_config(model.provider)
    if not provider.api_key:
        raise HTTPException(status_code=400, detail="未配置模型 API key")
    client = make_client(provider, model)
    book = _book_for(record)
    usage = Usage()
    data = build_book_map(
        client,
        book,
        title=record.title,
        author=record.author,
        usage=usage,
        max_chapters=max(1, int(payload.max_chapters)),
        complete_chapters=True,
    )
    write_book_map(record.root, data)
    record.save()
    return {
        "status": "ok",
        "chapters": len(data.get("chapters", [])),
        "characters": len(data.get("characters", [])),
        "scenes": len(data.get("scenes", [])),
        "sample_chars": data.get("sample_chars", 0),
        "summary_batches": data.get("summary_batches", 0),
        "usage": usage.as_dict(),
    }


def _do_consolidate(record: BookRecord, payload: KnowledgeRunIn) -> dict[str, Any]:
    model = get_model(MODEL_ALIAS)
    provider = get_provider_config(model.provider)
    if not provider.api_key:
        raise HTTPException(status_code=400, detail="未配置模型 API key")
    client = make_client(provider, model)
    book = _book_for(record)
    runner = LibrarianRunner(
        book,
        record,
        client,
        model_alias=MODEL_ALIAS,
        max_entries=payload.max_entries,
    )
    result = runner.run(max_entries=payload.max_entries)
    KnowledgeDB(record.knowledge_root).sync()
    return result.to_dict()


def _do_select_prior(
    record: BookRecord,
    payload: SelectionRunIn,
) -> dict[str, Any]:
    runner = PriorSelectionRunner(
        record,
        lambda prior_text, prior_id: _make_agent(
            record,
            reading_prior=prior_text,
            reading_prior_id=prior_id,
        ),
        judge=_make_probe_judge(),
    )
    report = runner.run(max_candidates=payload.max_candidates)
    KnowledgeDB(record.knowledge_root).sync()
    return report.to_dict()


def _do_eval(record: BookRecord, payload: EvalRunIn) -> dict[str, Any]:
    runner = EvalRunner(
        record,
        lambda prior_text, prior_id: _make_agent(
            record,
            reading_prior=prior_text,
            reading_prior_id=prior_id,
        ),
        min_pass_rate=payload.min_pass_rate,
        judge=_make_probe_judge(),
    )
    report = runner.run()
    KnowledgeDB(record.knowledge_root).sync()
    return report.to_dict()


def _run_knowledge_sync(
    book_id: str,
    busy_detail: str,
    failure_prefix: str,
    work: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    if not _begin_knowledge_run(book_id):
        raise HTTPException(status_code=409, detail=busy_detail)
    try:
        return work()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - return a readable UI error
        log.exception("bookfriend: 知识任务失败")
        raise HTTPException(
            status_code=500,
            detail=f"{failure_prefix}：{type(exc).__name__}: {exc}"[:300],
        ) from exc
    finally:
        _end_knowledge_run(book_id)


@app.post("/api/books/{book_id}/knowledge/consolidate")
def knowledge_consolidate(
    book_id: str,
    payload: KnowledgeRunIn,
    async_mode: bool = Query(False, alias="async"),
) -> dict[str, Any]:
    record = _record_or_404(book_id)
    if async_mode:
        return _submit_job(
            book_id,
            "consolidate",
            "这本书正在整理中",
            lambda: _do_consolidate(record, payload),
        )
    return _run_knowledge_sync(
        book_id,
        "这本书正在整理中",
        "整理失败",
        lambda: _do_consolidate(record, payload),
    )


@app.post("/api/books/{book_id}/knowledge/select-prior")
def knowledge_select_prior(
    book_id: str,
    payload: SelectionRunIn,
    async_mode: bool = Query(False, alias="async"),
) -> dict[str, Any]:
    record = _record_or_404(book_id)
    if async_mode:
        return _submit_job(
            book_id,
            "select_prior",
            "这本书正在评估中",
            lambda: _do_select_prior(record, payload),
        )
    return _run_knowledge_sync(
        book_id,
        "这本书正在评估中",
        "先验评估失败",
        lambda: _do_select_prior(record, payload),
    )


@app.post("/api/books/{book_id}/knowledge/eval")
def knowledge_eval(
    book_id: str,
    payload: EvalRunIn,
    async_mode: bool = Query(False, alias="async"),
) -> dict[str, Any]:
    record = _record_or_404(book_id)
    if async_mode:
        return _submit_job(
            book_id,
            "eval",
            "这本书正在评测中",
            lambda: _do_eval(record, payload),
        )
    return _run_knowledge_sync(
        book_id,
        "这本书正在评测中",
        "评测失败",
        lambda: _do_eval(record, payload),
    )


@app.get("/api/books/{book_id}/knowledge/jobs/{job_id}")
def knowledge_job(book_id: str, job_id: str) -> dict[str, Any]:
    _record_or_404(book_id)
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None or job.get("book_id") != book_id:
        raise HTTPException(status_code=404, detail="找不到这个任务")
    return dict(job)


@app.get("/api/books/{book_id}/chapters/{seq}")
def read_chapter(
    book_id: str,
    seq: int,
    start: int = 1,
    end: int | None = None,
) -> dict[str, Any]:
    record = _record_or_404(book_id)
    book = _book_for(record)
    try:
        return book.read(seq, start=start, end=end)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/books/{book_id}/sessions")
def create_session(book_id: str) -> dict[str, Any]:
    record = _record_or_404(book_id)
    manager = SessionManager(record)
    with _work_lock:
        if book_id in _replacing_books:
            raise HTTPException(status_code=409, detail="这本书正在替换正文")
        meta = manager.create()
    with _session_books_lock:
        _session_books[meta.id] = record.id
    if _use_prior():
        try:
            active = KnowledgeStore(record.knowledge_root).priors.active(
                record.id
            )
        except Exception:  # noqa: BLE001 - prior is optional
            log.exception("bookfriend: 未处理异常")
            active = None
        if active is not None:
            meta.prior_id = active.id
            manager.save(meta)
    return meta.to_dict()


@app.get("/api/books/{book_id}/sessions")
def list_sessions(book_id: str) -> list[dict[str, Any]]:
    record = _record_or_404(book_id)
    manager = SessionManager(record)
    out: list[dict[str, Any]] = []
    for meta in manager.list():
        if meta.active_turn_id or meta.active_status:
            try:
                _ensure_session_turn_state(record, meta, manager)
            except Exception:  # noqa: BLE001 - list must stay readable
                log.exception("bookfriend: 恢复会话 %s 的中断轮次失败", meta.id)
        out.append(meta.to_dict())
    return out


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> dict[str, Any]:
    record, meta, manager = _session_or_404(session_id)
    store = manager.store(meta)
    _ensure_session_turn_state(record, meta, manager, store)
    turns = store.turns()
    return {
        "session": meta.to_dict(),
        "book": record.to_dict(),
        "messages": store.messages(
            corpus_fingerprint=record.corpus_fingerprint,
            fallback_fingerprint=meta.corpus_fingerprint,
        ),
        "turns": [
            {
                "question": turn.get("question", ""),
                "answer": turn.get("answer", ""),
                "turn_id": turn.get("turn_id", ""),
                "status": turn.get("status", ""),
                "error": turn.get("error", ""),
                "elapsed_ms": turn.get("elapsed_ms", 0),
                "ask": turn.get("ask"),
                "reasoning": turn.get("reasoning", ""),
                "process": turn.get("process", []),
                "timings": turn.get("timings", {}),
                "protocol": turn.get("protocol", ""),
                "usage": turn.get("usage", {}),
                "observed_spans": turn.get("observed_spans"),
                "stale_corpus": _turn_is_stale(record, turn, meta),
                "citations": _turn_citations(record, turn, meta),
            }
            for turn in turns
        ],
        "active_turn": _active_turn_payload(record, meta, store),
        "pending_ask": meta.pending_ask,
    }


@app.get("/api/books/{book_id}/harness/sessions")
def list_harness_sessions(book_id: str) -> list[dict[str, Any]]:
    """Session-list projection for the new runtime."""

    record = _record_or_404(book_id)
    manager = SessionManager(record)
    out: list[dict[str, Any]] = []
    for meta in manager.list():
        try:
            _ensure_session_turn_state(record, meta, manager)
            path = _ensure_harness_session(record, meta, manager)
            session = load_session_readonly(path)
            row = default_registry().snapshot(session)["sessionList"]
            if not row.get("pending_ask") and meta.pending_ask:
                row["pending_ask"] = meta.pending_ask
            out.append(row)
        except Exception:  # noqa: BLE001 - one bad row must not hide the book
            log.exception("bookfriend: 读取会话投影失败 session=%s", meta.id)
    out.sort(key=lambda row: int(row.get("updated_at") or 0), reverse=True)
    return out


@app.get("/api/sessions/{session_id}/projections")
def get_session_projections(session_id: str) -> dict[str, Any]:
    """The harness read model for one session, including backfilled history."""

    record, meta, manager = _session_or_404(session_id)
    _ensure_session_turn_state(record, meta, manager)
    path = _ensure_harness_session(record, meta, manager)
    session = load_session_readonly(path)
    return _harness_view(record, meta, session)


@app.get("/api/sessions/{session_id}/harness")
def get_session_harness(session_id: str) -> dict[str, Any]:
    """Read-only projection of the parallel harness shadow log."""

    record, meta, manager = _session_or_404(session_id)
    path = shadow_path(record.sessions_dir, session_id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="这一轮还没有 harness shadow")
    session = load_session_readonly(path)
    view = default_registry().session_view(session)
    view["diff"] = diff_legacy_messages(
        manager.store(meta).messages(
            corpus_fingerprint=record.corpus_fingerprint,
            fallback_fingerprint=meta.corpus_fingerprint,
        ),
        session,
    )
    return view


@app.get("/api/sessions/{session_id}/journal")
def get_session_journal(session_id: str) -> dict[str, Any]:
    record, meta, manager = _session_or_404(session_id)
    _backfill_journal(record, meta, manager.store(meta))
    store = _journal_store(record)
    current_fingerprint = record.corpus_fingerprint
    fallback_fingerprint = meta.corpus_fingerprint

    def current_entry(entry: Any) -> bool:
        if not current_fingerprint:
            return True
        fingerprint = (
            entry.corpus_fingerprint or fallback_fingerprint or ""
        )
        return bool(
            fingerprint and fingerprint == current_fingerprint
        )

    entries = [
        entry
        for entry in store.entries(session_id=session_id)
        if current_entry(entry)
    ]
    return {
        "entries": [entry.to_dict() for entry in entries],
        "digest": store.digest(
            session_id,
            limit=8,
            corpus_fingerprint=current_fingerprint,
            fallback_fingerprint=fallback_fingerprint,
        ),
        "count": len(entries),
    }


@app.get("/api/sessions/{session_id}/context")
def get_session_context(session_id: str) -> dict[str, Any]:
    record, meta, manager = _session_or_404(session_id)
    store = manager.store(meta)
    history = store.messages(
        corpus_fingerprint=record.corpus_fingerprint,
        fallback_fingerprint=meta.corpus_fingerprint,
    )
    prior_text, prior_id = _session_prior(record, meta)
    agent = _make_agent(
        record,
        token_calibration=store.token_calibration(),
        reading_prior=prior_text,
        reading_prior_id=prior_id,
    )
    snapshot = agent.context_snapshot(history)
    last = store.last_compaction()
    compaction = (
        {
            key: last.get(key)
            for key in (
                "ts",
                "before_tokens",
                "after_tokens",
                "covered_turns",
                "kept_messages",
                "dropped_messages",
                "summary",
                "summary_chars",
                "mode",
                "manual",
            )
        }
        if last
        else None
    )
    return {
        **snapshot,
        "turns": len(store.turns()),
        "message_count": len(history),
        "last_compaction": compaction,
    }


@app.post("/api/sessions/{session_id}/compact")
def compact_session(session_id: str) -> dict[str, Any]:
    record, meta, manager = _session_or_404(session_id)
    if not _begin_session_work(session_id, record.id):
        raise HTTPException(status_code=409, detail="这个会话正在处理中")
    try:
        store = manager.store(meta)
        _backfill_journal(record, meta, store)
        history = store.messages(
            corpus_fingerprint=record.corpus_fingerprint,
            fallback_fingerprint=meta.corpus_fingerprint,
        )
        if not history:
            return {
                "compacted": False,
                "reason": "这个会话还没有可压缩的对话",
                "before_tokens": 0,
                "after_tokens": 0,
            }
        prior_text, prior_id = _session_prior(record, meta)
        agent = _make_agent(
            record,
            token_calibration=store.token_calibration(),
            reading_prior=prior_text,
            reading_prior_id=prior_id,
        )
        before = agent.context_snapshot(history)
        compacted, compaction, usage = agent.compact_history(
            history,
            force=True,
            memory_anchors=_journal_anchors(
                record,
                session_id,
                meta.corpus_fingerprint,
            ),
        )
        if not compaction:
            after = agent.context_snapshot(compacted)
            return {
                "compacted": False,
                "reason": "最近对话还在保留预算内，没有更早内容可压",
                "before_tokens": before["tokens"],
                "after_tokens": after["tokens"],
                "budget": before["budget"],
            }
        if compaction["after_tokens"] >= compaction["before_tokens"]:
            return {
                "compacted": False,
                "reason": "这段对话压不出更短的摘要，保留原样",
                "before_tokens": compaction["before_tokens"],
                "after_tokens": compaction["after_tokens"],
                "budget": before["budget"],
            }
        saved = store.append_compaction(
            {
                "manual": True,
                "history": compacted,
                "before_tokens": compaction["before_tokens"],
                "after_tokens": compaction["after_tokens"],
                "covered_turns": compaction.get("covered_turns", 0),
                "kept_messages": compaction.get("kept_messages", 0),
                "dropped_messages": compaction.get("dropped_messages", 0),
                "summary": compaction["summary"],
                "summary_chars": compaction.get("summary_chars", 0),
                "mode": compaction.get("mode", ""),
                "model": MODEL_ALIAS,
                "usage": usage,
                "error": compaction.get("error", ""),
                "corpus_fingerprint": record.corpus_fingerprint,
            }
        )
        manager.save(meta)
        return {
            "compacted": True,
            "before_tokens": compaction["before_tokens"],
            "after_tokens": compaction["after_tokens"],
            "covered_turns": compaction.get("covered_turns", 0),
            "kept_messages": compaction.get("kept_messages", 0),
            "dropped_messages": compaction.get("dropped_messages", 0),
            "summary": compaction["summary"],
            "summary_chars": compaction.get("summary_chars", 0),
            "mode": compaction.get("mode", ""),
            "created_at": saved.get("ts", ""),
            "usage": usage,
            "budget": before["budget"],
        }
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - return a readable UI error
        log.exception("bookfriend: 未处理异常")
        raise HTTPException(
            status_code=500,
            detail=f"压缩失败：{type(exc).__name__}: {exc}"[:300],
        ) from exc
    finally:
        _end_session_work(session_id, record.id)


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str) -> dict[str, Any]:
    record, meta, manager = _session_or_404(session_id)
    if not _begin_session_work(session_id, record.id):
        raise HTTPException(status_code=409, detail="会话正在处理中")
    try:
        removed = _journal_store(record).delete_session(session_id)
        deleted = manager.delete(meta.id)
        with _session_books_lock:
            _session_books.pop(session_id, None)
        with _turn_runtime_lock:
            _active_turn_by_session.pop(session_id, None)
            for turn_id, runtime in list(_turn_runtimes.items()):
                if runtime.session_id == session_id:
                    _turn_runtimes.pop(turn_id, None)
        return {"deleted": deleted, "journal_entries_removed": removed}
    finally:
        _end_session_work(session_id, record.id)


def _done_payload(
    record: BookRecord,
    result: QuestionResult,
    *,
    fallback_reason: str = "",
) -> dict[str, Any]:
    return {
        "answer": result.answer,
        "status": result.status,
        "elapsed_ms": result.elapsed_ms,
        "usage": result.usage,
        "ask": result.ask,
        "citations": _citations(record, result),
        "observed_spans": result.observed_spans,
        "process": result.process,
        "reasoning": result.reasoning,
        "timings": result.timings,
        "protocol": result.protocol,
        "profile_version": record.profile_version,
        "fallback_reason": fallback_reason,
        "turn_id": result.turn_id,
    }


def _stored_done_payload(
    record: BookRecord,
    meta: SessionMeta,
    turn: dict[str, Any],
) -> dict[str, Any]:
    return {
        "answer": turn.get("answer", ""),
        "status": turn.get("status", "ok"),
        "elapsed_ms": turn.get("elapsed_ms", 0),
        "usage": turn.get("usage", {}),
        "ask": turn.get("ask"),
        "citations": _turn_citations(record, turn, meta),
        "observed_spans": turn.get("observed_spans", 0),
        "process": turn.get("process", []),
        "reasoning": turn.get("reasoning", ""),
        "timings": turn.get("timings", {}),
        "protocol": turn.get("protocol", ""),
        "profile_version": record.profile_version,
        "fallback_reason": "",
        "turn_id": turn.get("turn_id", ""),
    }


def _stored_turn_response(
    record: BookRecord,
    meta: SessionMeta,
    turn: dict[str, Any],
) -> StreamingResponse:
    if turn.get("status") == "error":
        payload = {
            "message": "这次请求没完成。可以重试，或者换一个问题。",
            "detail": str(turn.get("error", ""))[:300],
            "process": turn.get("process", []),
            "reasoning": turn.get("reasoning", ""),
            "usage": turn.get("usage", {}),
            "request_id": "",
        }

        async def stream_error():
            yield _sse("error", payload, event_id=1)

        return StreamingResponse(
            stream_error(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "X-Turn-ID": str(turn.get("turn_id", "")),
            },
        )

    payload = _stored_done_payload(record, meta, turn)

    async def stream_done():
        yield _sse("done", payload, event_id=1)

    return StreamingResponse(
        stream_done(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Turn-ID": str(turn.get("turn_id", "")),
        },
    )


def _turn_stream_response(
    runtime: TurnRuntime,
    request: Request,
    last_event_id: int,
) -> StreamingResponse:
    async def stream():
        cursor = last_event_id
        while True:
            if await request.is_disconnected():
                # A dropped client is not a cancel.  The worker keeps writing
                # to the event log so a reconnect can resume.
                break
            events = runtime.events_after(cursor)
            if not events:
                if runtime.closed:
                    terminal = runtime.terminal_event
                    if terminal is not None:
                        yield _sse(
                            terminal.kind,
                            terminal.data,
                            event_id=terminal.seq,
                        )
                    break
                events = await asyncio.to_thread(
                    runtime.wait_after,
                    cursor,
                    2.0,
                )
                if not events:
                    yield _sse(
                        "heartbeat",
                        {
                            "elapsed_ms": int(
                                (time.monotonic() - runtime.created) * 1000
                            )
                        },
                    )
                    continue
            for event in events:
                cursor = event.seq
                yield _sse(
                    event.kind,
                    event.data,
                    event_id=event.seq,
                )
                if event.kind in TurnRuntime.TERMINAL:
                    return

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Turn-ID": runtime.turn_id,
        },
    )


def _terminal_turn_response(runtime: TurnRuntime) -> StreamingResponse:
    terminal = runtime.terminal_event
    if terminal is None:
        raise HTTPException(
            status_code=500,
            detail="turn 已结束但没有终态事件",
        )

    async def stream_terminal():
        yield _sse(terminal.kind, terminal.data, event_id=terminal.seq)

    return StreamingResponse(
        stream_terminal(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Turn-ID": runtime.turn_id,
        },
    )


@app.post("/api/sessions/{session_id}/cancel")
def cancel_session(session_id: str) -> dict[str, Any]:
    _session_or_404(session_id)
    runtime = _active_turn(session_id)
    if runtime is None:
        return {"cancelled": False, "settled": True}
    runtime.cancel_event.set()
    settled = runtime.done_event.wait(timeout=2.0)
    return {
        "cancelled": True,
        "settled": settled,
        "turn_id": runtime.turn_id,
    }


@app.get("/api/sessions/{session_id}/turns/{turn_id}/stream")
def resume_turn(
    session_id: str,
    turn_id: str,
    request: Request,
) -> StreamingResponse:
    record, meta, manager = _session_or_404(session_id)
    runtime = _get_turn(turn_id)
    if runtime is not None:
        if runtime.session_id != session_id:
            raise HTTPException(status_code=409, detail="turn 不属于这个会话")
        if runtime.closed:
            return _terminal_turn_response(runtime)
        return _turn_stream_response(
            runtime,
            request,
            _last_event_id(request),
        )
    stored = manager.store(meta).turn_by_id(turn_id)
    if stored is None:
        raise HTTPException(status_code=404, detail="找不到这一轮")
    return _stored_turn_response(record, meta, stored)


@app.post("/api/sessions/{session_id}/messages")
def send_message(
    session_id: str,
    payload: ChatIn,
    request: Request,
) -> StreamingResponse:
    record, meta, manager = _session_or_404(session_id)
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="消息不能为空")
    turn_id = (payload.turn_id or "").strip() or uuid.uuid4().hex
    if not _TURN_ID_RE.match(turn_id):
        raise HTTPException(status_code=400, detail="turn_id 格式不合法")
    store = manager.store(meta)

    with _send_lock:
        runtime = _get_turn(turn_id)
        if runtime is not None:
            if runtime.session_id != session_id:
                raise HTTPException(
                    status_code=409,
                    detail="turn_id 已属于另一个会话",
                )
            if runtime.question != text:
                raise HTTPException(
                    status_code=409,
                    detail="turn_id 已用于另一个问题",
                )
            if runtime.closed:
                return _terminal_turn_response(runtime)
            return _turn_stream_response(
                runtime,
                request,
                _last_event_id(request),
            )

        stored = store.turn_by_id(turn_id)
        if stored is not None:
            if str(stored.get("question", "")).strip() != text:
                raise HTTPException(
                    status_code=409,
                    detail="turn_id 已用于另一个问题",
                )
            return _stored_turn_response(record, meta, stored)

        _ensure_session_turn_state(record, meta, manager, store)
        if not _begin_session_work(session_id, record.id):
            raise HTTPException(status_code=409, detail="这个会话正在处理中")

        try:
            start_record = store.append_turn_start(
                turn_id,
                text,
                corpus_fingerprint=record.corpus_fingerprint,
            )
            _set_active_meta(
                meta,
                turn_id,
                text,
                str(start_record.get("ts") or ""),
            )
            meta.message_count = len(store.turns()) + 1
            if meta.title == "新对话" and text:
                meta.title = " ".join(text.split())[:28]
            manager.save(meta)
        except Exception as exc:
            _end_session_work(session_id, record.id)
            log.exception("bookfriend: 保存 turn_start 失败")
            raise HTTPException(
                status_code=500,
                detail="这一轮的起始状态没保存成功，请重试。",
            ) from exc

        runtime = TurnRuntime(turn_id, session_id, text)
        _remember_turn(runtime)
        _set_active_turn(session_id, turn_id)
        shadow = _start_shadow_turn(
            record,
            meta,
            session_id,
            turn_id,
            text,
        )
        _start_turn_snapshotter(store, runtime, shadow)

        process_snapshot: list[dict[str, Any]] = []
        reasoning_snapshot: list[str] = []
        agent_meta: dict[str, Any] = {}
        request_id = get_request_id() or new_request_id()
        delta_seen = False

        def sink(event: dict[str, Any]) -> None:
            nonlocal delta_seen
            # Prose that accompanies a tool call is planning, not reader text.
            # Drop the provisional draft so it cannot leak into the answer.
            if event.get("event") == "llm_end" and event.get("tool_calls"):
                if delta_seen:
                    runtime.publish("delta_reset", {})
                delta_seen = False
            if event.get("event") == "llm_start" and delta_seen:
                runtime.publish("delta_reset", {})
                runtime.publish(
                    "status",
                    {"message": "重新整理回答", "event": "rewrite"},
                )
                delta_seen = False
                # Keep the rewrite status visible for the duration of the new
                # turn instead of immediately replacing it with "在翻书".
                return
            message = _status_message(event)
            if message:
                runtime.publish(
                    "status",
                    {
                        "message": message,
                        "event": event.get("event"),
                        "tool": event.get("tool"),
                    },
                )

        def on_process(step: dict[str, Any]) -> None:
            step_id = step.get("id")
            for index, current in enumerate(process_snapshot):
                if current.get("id") == step_id:
                    process_snapshot[index] = step
                    break
            else:
                process_snapshot.append(step)
            runtime.publish("process", {"step": step})

        def on_delta(text_delta: str) -> None:
            nonlocal delta_seen
            delta_seen = True
            runtime.publish("delta", {"text": text_delta})

        def on_reasoning(text_delta: str) -> None:
            reasoning_snapshot.append(text_delta)
            runtime.publish("reasoning", {"text": text_delta})

        request_turn_started = time.monotonic()

        def worker() -> None:
            turn_started = time.monotonic()
            state: dict[str, Any] | None = None
            agent_ref: list[Any] = []
            try:
                # threading.Thread 不继承 contextvars，这里显式带上 request_id。
                # 必须放在 try 内：任何异常都要走到 finally，否则 SSE 收不到 end，
                # 会话锁也不会释放。
                bind_request_id(request_id)
                _backfill_journal(record, meta, store)
                history = store.messages(
                    corpus_fingerprint=record.corpus_fingerprint,
                    fallback_fingerprint=meta.corpus_fingerprint,
                )
                state = chat_state(
                    topic=record.title,
                    turn=len(store.turns()) + 1,
                    user_text=text,
                    last_answer=_last_answer(
                        store,
                        corpus_fingerprint=record.corpus_fingerprint,
                        fallback_fingerprint=meta.corpus_fingerprint,
                    ),
                    last_tools=_last_tools(
                        store,
                        corpus_fingerprint=record.corpus_fingerprint,
                        fallback_fingerprint=meta.corpus_fingerprint,
                    ),
                    goal="",
                    book_title=record.title,
                )
                if meta.pending_ask:
                    state["pending_ask"] = meta.pending_ask
                prior_answers = [
                    turn
                    for turn in store.turns()
                    if turn.get("status") == "ok"
                    and str(turn.get("question", "")).strip() == text
                    and str(turn.get("answer", "")).strip()
                ]
                if prior_answers:
                    state["prior_stance"] = str(
                        prior_answers[-1].get("answer", "")
                    ).strip()[:800]
                elif _looks_like_followup(text):
                    state["prior_stance"] = str(
                        state.get("ai_last_stance", "")
                    ).strip()[:800]
                prior_text, prior_id = _session_prior(record, meta)
                agent = _make_agent(
                    record,
                    token_calibration=store.token_calibration(),
                    reading_prior=prior_text,
                    reading_prior_id=prior_id,
                )
                agent_ref.append(agent)
                agent_meta["protocol"] = getattr(agent, "protocol", "")
                result = agent.run_question(
                    text,
                    history=history,
                    state=state,
                    event_sink=sink,
                    on_delta=on_delta,
                    on_reasoning=on_reasoning,
                    on_process=on_process,
                    cancel_check=runtime.cancel_event.is_set,
                    claim_check=CLAIM_CHECK,
                    memory_anchors=_journal_anchors(
                        record,
                        session_id,
                        meta.corpus_fingerprint,
                    ),
                )
                result.turn_id = turn_id
                agent_meta["fallback_reason"] = str(
                    getattr(
                        getattr(agent, "client", None),
                        "last_fallback_reason",
                        "",
                    )
                )
                if runtime.cancel_event.is_set():
                    result.status = "cancelled"
                    result.error = result.error or "用户停止"
                    # Keep whatever the reader already saw, but mark the turn
                    # as unfinished.
                    partial = str(result.answer or "").strip()
                    if partial and partial != "（已停止）":
                        result.answer = partial + "\n\n（已停止，未完成）"
                    else:
                        result.answer = "（已停止）"
                        result.citations = []
                    store.append(
                        result,
                        state=state,
                        corpus_fingerprint=record.corpus_fingerprint,
                    )
                    _finish_shadow_turn(shadow, result)
                    _append_journal(record, meta, store, result)
                    if meta.title == "新对话" and text:
                        meta.title = " ".join(text.split())[:28]
                    meta.pending_ask = None
                    _finalize_meta(meta, store, manager)
                    runtime.publish(
                        "cancelled",
                        {
                            "process": result.process,
                            "reasoning": result.reasoning,
                            "usage": result.usage,
                        },
                    )
                    _record_turn_metrics(
                        session_id,
                        turn_id,
                        result,
                        fallback_reason=str(
                            agent_meta.get("fallback_reason", "")
                        ),
                        error_kind="cancelled",
                    )
                    return

                store.append(
                    result,
                    state=state,
                    corpus_fingerprint=record.corpus_fingerprint,
                )
                _finish_shadow_turn(shadow, result)
                _append_journal(record, meta, store, result)
                meta.pending_ask = result.ask
                if meta.title == "新对话" and text:
                    meta.title = " ".join(text.split())[:28]
                _finalize_meta(meta, store, manager)
                runtime.publish(
                    "done",
                    _done_payload(
                        record,
                        result,
                        fallback_reason=str(
                            agent_meta.get("fallback_reason", "")
                        ),
                    ),
                )
                _record_turn_metrics(
                    session_id,
                    turn_id,
                    result,
                    fallback_reason=str(
                        agent_meta.get("fallback_reason", "")
                    ),
                )
            except Exception as exc:
                log.exception("bookfriend: 未处理异常")
                detail = f"{type(exc).__name__}: {exc}"[:300]
                partial_usage = {}
                if agent_ref:
                    partial_usage = dict(
                        getattr(agent_ref[0], "last_usage", {}) or {}
                    )
                failed = QuestionResult(
                    question=text,
                    answer="",
                    status="error",
                    elapsed_ms=int(
                        (time.monotonic() - turn_started) * 1000
                    ),
                    usage=partial_usage,
                    process=list(process_snapshot),
                    reasoning="".join(reasoning_snapshot),
                    error=detail,
                    turn_id=turn_id,
                )
                try:
                    store.append(failed, state=state or {})
                    _finish_shadow_turn(shadow, failed)
                    _append_journal(record, meta, store, failed)
                    if meta.title == "新对话" and text:
                        meta.title = " ".join(text.split())[:28]
                    meta.pending_ask = None
                    _finalize_meta(meta, store, manager)
                except Exception:  # noqa: BLE001 - keep original error visible
                    log.exception("bookfriend: 未处理异常")
                runtime.publish(
                    "error",
                    {
                        "message": (
                            "这次请求没完成。可以重试，或者换一个问题。"
                        ),
                        "detail": detail,
                        "process": list(process_snapshot),
                        "reasoning": "".join(reasoning_snapshot),
                        "usage": partial_usage,
                        "request_id": request_id,
                        "kind": str(getattr(exc, "kind", "unknown")),
                    },
                )
                _record_turn_metrics(
                    session_id,
                    turn_id,
                    failed,
                    fallback_reason=str(
                        agent_meta.get("fallback_reason", "")
                    ),
                    error_kind=str(getattr(exc, "kind", "unknown")),
                )
            finally:
                try:
                    if meta.active_turn_id == turn_id:
                        _clear_active_meta(meta)
                        manager.save(meta, touch=False)
                except Exception:  # noqa: BLE001 - cleanup must not hide the turn
                    log.exception("bookfriend: 清理活动轮次元数据失败")
                try:
                    _clear_active_turn(session_id, turn_id)
                    _end_session_work(session_id, record.id)
                finally:
                    if not runtime.closed:
                        runtime.publish(
                            "error",
                            {
                                "message": "这次请求没有正常结束。",
                                "detail": "worker exited without a terminal event",
                                "process": list(process_snapshot),
                                "reasoning": "".join(reasoning_snapshot),
                                "usage": {},
                                "request_id": request_id,
                                "kind": "worker_exit",
                            },
                        )

        try:
            threading.Thread(target=worker, daemon=True).start()
        except Exception as exc:
            _clear_active_turn(session_id, turn_id)
            _end_session_work(session_id, record.id)
            failed = QuestionResult(
                question=text,
                answer="",
                status="error",
                elapsed_ms=int((time.monotonic() - request_turn_started) * 1000),
                usage={},
                turn_id=turn_id,
                error=f"{type(exc).__name__}: {exc}"[:300],
            )
            try:
                store.append(
                    failed,
                    corpus_fingerprint=record.corpus_fingerprint,
                )
                meta.pending_ask = None
                _finalize_meta(meta, store, manager)
            except Exception:  # noqa: BLE001 - keep the SSE error visible
                log.exception("bookfriend: 保存启动失败的轮次失败")
            runtime.publish(
                "error",
                {
                    "message": "这次请求没有启动。",
                    "detail": f"{type(exc).__name__}: {exc}"[:300],
                    "request_id": request_id,
                    "kind": "worker_start",
                },
            )

    return _turn_stream_response(
        runtime,
        request,
        _last_event_id(request),
    )

_WEB_DIST = Path(
    os.environ.get(
        "BOOKFRIEND_WEB_DIST",
        str(PROJECT_ROOT / "web-next" / "dist"),
    )
)
_LEGACY_WEB_DIST = PROJECT_ROOT / "web" / "dist"
if _LEGACY_WEB_DIST.is_dir():
    app.mount(
        "/legacy",
        StaticFiles(directory=_LEGACY_WEB_DIST, html=True),
        name="legacy-web",
    )


@app.get("/{full_path:path}")
async def spa_fallback(full_path: str) -> FileResponse:
    if full_path.startswith(("api/", "v1/", "health")):
        raise HTTPException(status_code=404, detail="not found")
    if _WEB_DIST.is_dir():
        root = _WEB_DIST.resolve()
        candidate = (_WEB_DIST / full_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            raise HTTPException(status_code=404, detail="not found") from None
        if candidate.is_file():
            return FileResponse(candidate)
        index = _WEB_DIST / "index.html"
        if index.is_file():
            return FileResponse(index)
    raise HTTPException(status_code=404, detail="前端还没有构建")
