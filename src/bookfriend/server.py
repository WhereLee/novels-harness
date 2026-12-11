from __future__ import annotations

import asyncio
import json
import os
import threading
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, MutableMapping

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from novel_harness.config import (
    PROJECT_ROOT,
    get_model,
    get_provider_config,
    load_env,
)
from .app.routes import create_production_router
from .app.runtime import ProductionHarness
from .harness.api.fastapi import create_router as create_harness_router
from .harness.llm.compat import make_client, make_resilient_client
from .agent import BookFriendAgent
from .book_map import build_book_map, write_book_map
from .context import ContextBudget
from .evaluation import EvalRunner
from .ingest import ingest_bytes, replace_book_text
from .internal_auth import InternalAuthMiddleware
from .knowledge import KnowledgeStore
from .knowledge_db import KnowledgeDB
from .librarian import LibrarianRunner
from .library import BookRecord, Library
from .logging_setup import (
    bind_request_id,
    configure_logging,
    new_request_id,
    reset_request_id,
)
from .metrics import MetricsStore
from .prior_selection import PriorSelectionRunner
from .probe_judge import ProbeJudge
from .profile import build_profile, load_profile, save_profile
from .reader import apply_reader_note, load_reader, save_reader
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
        await asyncio.to_thread(production_harness.bootstrap)
    except Exception:  # noqa: BLE001 - legacy archives must not block startup
        log.exception("bookfriend: legacy session import failed")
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
library = Library(LIBRARY_ROOT)
production_harness = ProductionHarness(library)
app.include_router(create_harness_router(production_harness.service))
app.include_router(create_production_router(production_harness))
_metrics = MetricsStore()
_active_knowledge: set[str] = set()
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
        if book_id in _active_knowledge:
            return "这本书正在整理知识或建图，完成后再替换"
        busy = production_harness.begin_replace(book_id)
        if busy:
            return busy
        _replacing_books.add(book_id)
        return ""


def _end_book_replace(book_id: str) -> None:
    with _work_lock:
        _replacing_books.discard(book_id)
    production_harness.end_replace(book_id)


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
            try:
                production_harness.clear_pending_asks(record.id)
            except Exception:  # noqa: BLE001 - text is already replaced
                log.exception("bookfriend: 清理 pending ask 失败")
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


@app.get("/api/sessions/{session_id}/journal")
def get_session_journal(session_id: str) -> dict[str, Any]:
    from .harness.session.types import (
        CorruptSessionError,
        SessionNotFoundError,
        SessionValidationError,
    )

    try:
        return production_harness.journal_entries(session_id)
    except (KeyError, SessionNotFoundError, SessionValidationError):
        raise HTTPException(status_code=404, detail="找不到这个会话") from None
    except CorruptSessionError as error:
        raise HTTPException(status_code=500, detail=str(error)) from None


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
