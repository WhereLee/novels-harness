from __future__ import annotations

from pathlib import Path
from typing import Any
import threading

from fastapi.testclient import TestClient

from bookfriend.agent import QuestionResult
from bookfriend.context import ContextBudget
from bookfriend.journal import JournalStore
from bookfriend.knowledge import (
    KnowledgeStore,
    PriorVersion,
    ProbeCase,
    WikiEntry,
)
from bookfriend.library import BookRecord, Library
from bookfriend.session import SessionStore
from bookfriend.sessions import SessionMeta
from bookfriend import server


def test_looks_like_followup_markers() -> None:
    assert server._looks_like_followup("继续")
    assert server._looks_like_followup("为什么不是洪七公？")
    assert server._looks_like_followup("那江南六怪呢")
    assert not server._looks_like_followup("黄蓉第一次出场")


def make_client(tmp_path: Path, monkeypatch: Any) -> TestClient:
    monkeypatch.setattr(server, "library", Library(tmp_path / "library"))
    monkeypatch.setattr(server, "LIBRARY_ROOT", tmp_path / "library")
    # 上传会起后台线程生成阅读档案，测试里不能真的打模型。
    monkeypatch.setenv("BOOKFRIEND_AUTO_PROFILE", "off")
    return TestClient(server.app)


def upload_book(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/books",
        files={
            "file": (
                "测试小说.txt",
                "第一章 开端\n张三走进房间。\n第二章 转折\n李四离开。\n".encode(
                    "utf-8"
                ),
                "text/plain",
            )
        },
        data={"title": "测试小说", "author": "某人"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_book_cache_reuses_one_reader_per_fingerprint(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    record = server.library.get(book["id"])
    assert record is not None

    first = server._book_for(record)
    second = server._book_for(record)

    assert first is second


def test_get_session_recovers_interrupted_turn(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    record = server.library.get(book["id"])
    assert record is not None
    session = client.post(f"/api/books/{book['id']}/sessions").json()
    manager = server.SessionManager(record)
    meta = manager.get(session["id"])
    assert meta is not None
    store = manager.store(meta)
    store.append_turn_start(
        "turn-interrupted",
        "张三在哪里？",
        corpus_fingerprint=record.corpus_fingerprint,
    )
    store.append_turn_snapshot(
        "turn-interrupted",
        status="running",
        status_text="在翻书",
        text="话还没说完",
        reasoning="",
        process=[],
        last_event_seq=7,
        elapsed_ms=900,
    )
    meta.active_turn_id = "turn-interrupted"
    meta.active_question = "张三在哪里？"
    meta.active_started_at = "2026-12-10T00:00:00+00:00"
    meta.active_status = "running"
    manager.save(meta)

    response = client.get(f"/api/sessions/{session['id']}")

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["active_turn"] is None
    interrupted = [
        turn for turn in data["turns"] if turn["turn_id"] == "turn-interrupted"
    ]
    assert len(interrupted) == 1
    assert interrupted[0]["status"] == "interrupted"
    assert "话还没说完" in interrupted[0]["answer"]
    assert data["session"]["active_turn_id"] == ""
    assert data["session"]["active_status"] == ""
    assert data["session"]["message_count"] == 1


def test_active_turn_is_visible_and_then_finalized(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    session = client.post(f"/api/books/{book['id']}/sessions").json()
    started = threading.Event()
    release = threading.Event()
    response_box: dict[str, Any] = {}

    class SlowAgent:
        def run_question(
            self,
            text: str,
            history: list[dict[str, Any]] | None = None,
            **kwargs: Any,
        ) -> QuestionResult:
            on_delta = kwargs.get("on_delta")
            if on_delta:
                on_delta("先写到一半")
            started.set()
            release.wait(timeout=3)
            return QuestionResult(
                question=text,
                answer="先写到一半，然后答完。",
                status="ok",
                elapsed_ms=20,
                usage={},
                history=[
                    *(history or []),
                    {"role": "user", "content": text},
                    {"role": "assistant", "content": "先写到一半，然后答完。"},
                ],
            )

    monkeypatch.setattr(
        server, "_make_agent", lambda record, **kwargs: SlowAgent()
    )

    def post_message() -> None:
        response_box["response"] = client.post(
            f"/api/sessions/{session['id']}/messages",
            json={"text": "张三在哪里？", "turn_id": "active-turn-test"},
        )

    thread = threading.Thread(target=post_message)
    thread.start()
    try:
        assert started.wait(timeout=3)
        active = client.get(f"/api/sessions/{session['id']}").json()[
            "active_turn"
        ]
        assert active is not None
        assert active["turn_id"] == "active-turn-test"
        assert active["question"] == "张三在哪里？"
        assert active["status"] == "running"
        assert active["text"] == "先写到一半"
        assert active["last_event_seq"] >= 1
        meta = client.get(f"/api/books/{book['id']}/sessions").json()[0]
        assert meta["active_turn_id"] == "active-turn-test"
        assert meta["active_status"] == "running"
        threading.Event().wait(1.1)
        record = server.library.get(book["id"])
        assert record is not None
        meta_obj = server.SessionManager(record).get(session["id"])
        assert meta_obj is not None
        snapshot = server.SessionManager(record).store(meta_obj).turn_snapshot(
            "active-turn-test"
        )
        assert snapshot is not None
        assert snapshot["text"] == "先写到一半"
    finally:
        release.set()
        thread.join(timeout=5)

    assert response_box["response"].status_code == 200
    data = client.get(f"/api/sessions/{session['id']}").json()
    assert data["active_turn"] is None
    assert data["turns"][-1]["status"] == "ok"
    assert data["turns"][-1]["answer"] == "先写到一半，然后答完。"
    assert data["session"]["active_turn_id"] == ""


def test_replace_book_text_keeps_sessions_and_archives_knowledge(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    record = server.library.get(book["id"])
    assert record is not None
    session = client.post(f"/api/books/{book['id']}/sessions").json()
    old_fingerprint = record.corpus_fingerprint
    meta = server.SessionManager(record).get(session["id"])
    assert meta is not None
    server.SessionManager(record).store(meta).append(
        QuestionResult(
            question="旧问题",
            answer="旧回答",
            status="ok",
            elapsed_ms=10,
            usage={},
            tool_trace=[],
            trace=[],
        ),
        corpus_fingerprint=old_fingerprint,
    )

    knowledge = KnowledgeStore(record.knowledge_root)
    wiki = knowledge.wiki.create(
        WikiEntry(
            id="wiki-old",
            book_id=record.id,
            page="张三",
            claim="走进房间",
            sources=[{"chapter": 1, "start": 1, "end": 1, "quote": "张三"}],
        )
    )
    knowledge.wiki.promote(wiki.id)
    prior = knowledge.priors.create(
        PriorVersion(
            id="prior-old",
            book_id=record.id,
            content="旧阅读先验",
        )
    )
    knowledge.priors.promote(prior.id)

    response = client.post(
        f"/api/books/{book['id']}/replace",
        files={
            "file": (
                "新版.txt",
                (
                    "第一章 新开端\n王五走进新房间。\n"
                    "第二章 新转折\n赵六离开新房间。\n"
                ).encode("utf-8"),
                "text/plain",
            )
        },
        data={"title": "新版书名", "author": "新作者"},
    )

    assert response.status_code == 200, response.text
    replaced = server.library.get(book["id"])
    assert replaced is not None
    assert replaced.title == "新版书名"
    assert replaced.author == "新作者"
    assert replaced.corpus_fingerprint != old_fingerprint
    assert not replaced.profile_path.exists()
    assert replaced.raw_root.joinpath("001_第一章_新开端.txt").is_file()
    sessions = client.get(f"/api/books/{book['id']}/sessions").json()
    assert any(item["id"] == session["id"] for item in sessions)
    detail = client.get(f"/api/sessions/{session['id']}").json()
    old_turn = next(
        turn for turn in detail["turns"] if turn["question"] == "旧问题"
    )
    assert old_turn["stale_corpus"] is True

    archived_wiki = KnowledgeStore(replaced.knowledge_root).wiki.current(
        "wiki-old"
    )
    archived_prior = KnowledgeStore(replaced.knowledge_root).priors.current(
        "prior-old"
    )
    assert archived_wiki is not None and archived_wiki.status == "archived"
    assert archived_prior is not None and archived_prior.status == "archived"


def test_citations_mark_spans_that_the_answer_actually_quotes() -> None:
    trace = [
        {
            "tool": "read_chapter",
            "args": {"chapter": 1, "start": 1},
            "observation": {
                "chapter": 1,
                "start": 1,
                "end": 3,
                "title": "第一章",
                "text": "他早已自恨当年太过心急躁怒，重罚了四名无辜的弟子。",
            },
        },
        {
            "tool": "search_text",
            "args": {"pattern": "无关"},
            "observation": {
                "hits": [
                    {
                        "chapter": 1,
                        "line": 9,
                        "title": "第一章",
                        "text": "这是一条搜索命中，但没有被回答引用。",
                    }
                ]
            },
        },
    ]

    citations = server._citations_from_trace(
        None,  # type: ignore[arg-type]
        trace,
        "原文说“他早已自恨当年太过心急躁怒”。",
    )

    by_chapter = {(item["chapter"], item["line"]): item for item in citations}
    assert by_chapter[(1, 1)]["kind"] == "quoted"
    assert by_chapter[(1, 9)]["kind"] == "search"


def test_citations_are_bounded_and_quoted_first() -> None:
    trace = [
        {
            "tool": "search_text",
            "args": {"pattern": "宽泛搜索"},
            "observation": {
                "hits": [
                    {
                        "chapter": 1,
                        "line": index,
                        "title": "第一章",
                        "text": f"搜索命中 {index}",
                    }
                    for index in range(1, 60)
                ]
            },
        },
        {
            "tool": "read_chapter",
            "args": {"chapter": 2, "start": 1},
            "observation": {
                "chapter": 2,
                "start": 1,
                "end": 2,
                "title": "第二章",
                "text": "回答真正引用的原文。",
            },
        },
    ]

    citations = server._citations_from_trace(
        None,  # type: ignore[arg-type]
        trace,
        "原文说“回答真正引用的原文”。",
    )

    assert len(citations) <= 12
    assert citations[0]["kind"] == "quoted"
    assert citations[0]["chapter"] == 2


def test_backfill_uses_the_session_corpus_fingerprint(tmp_path: Path) -> None:
    root = tmp_path / "book-1"
    root.mkdir()
    record = BookRecord(
        id="book-1",
        title="测试书",
        status="ready",
        corpus_fingerprint="current",
    ).bind(root)
    meta = SessionMeta(
        id="session-1",
        book_id="book-1",
        corpus_fingerprint="old",
    )
    store = SessionStore(record.sessions_dir / "session-1.jsonl")
    store.append(
        QuestionResult(
            question="张三在哪？",
            answer="房间里。",
            status="ok",
            elapsed_ms=1,
            usage={},
            tool_trace=[
                {
                    "tool": "read_chapter",
                    "args": {"chapter": 1, "start": 1},
                    "observation": {
                        "chapter": 1,
                        "start": 1,
                        "end": 2,
                        "text": "张三走进房间。",
                    },
                }
            ],
        )
    )

    server._backfill_journal(record, meta, store)

    entries = JournalStore(record.knowledge_root / "journal.jsonl").entries()
    assert entries[0].corpus_fingerprint == "old"


def test_health_reports_setup_state(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    data = client.get("/api/health").json()

    assert data["ok"] is True
    assert data["model"]
    assert isinstance(data["api_key_configured"], bool)
    assert isinstance(data["web_built"], bool)
    assert data["library"].endswith("library")


def test_upload_book_and_list(tmp_path: Path, monkeypatch: Any) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)

    assert book["title"] == "测试小说"
    assert book["chapter_count"] == 2
    books = client.get("/api/books").json()
    assert any(item["id"] == book["id"] for item in books)
    detail = client.get(f"/api/books/{book['id']}").json()
    assert detail["book"]["status"] == "ready"
    assert len(detail["chapters"]) == 2


def test_session_and_chat_stream(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    session = client.post(
        f"/api/books/{book['id']}/sessions"
    ).json()

    class FakeAgent:
        def run_question(
            self,
            text: str,
            history: list[dict[str, Any]] | None = None,
            state: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> QuestionResult:
            sink = kwargs.get("event_sink")
            if sink:
                sink(
                    {
                        "event": "tool_start",
                        "tool": "search_text",
                        "args": {"pattern": "张三"},
                    }
                )
            return QuestionResult(
                question=text,
                answer="张三在第一段出场。",
                status="ok",
                elapsed_ms=12,
                usage={
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "reasoning_tokens": 0,
                    "llm_calls": 1,
                    "tool_calls": 1,
                    "web_calls": 0,
                },
                tool_trace=[
                    {
                        "tool": "search_text",
                        "args": {"pattern": "张三"},
                        "observation": {
                            "hits": [
                                {
                                    "chapter": 1,
                                    "line": 1,
                                    "title": "第一章 开端",
                                    "text": "张三走进房间。",
                                }
                            ]
                        },
                    }
                ],
                history=[
                    *(history or []),
                    {"role": "user", "content": text},
                    {"role": "assistant", "content": "张三在第一段出场。"},
                ],
            )

    monkeypatch.setattr(
        server, "_make_agent", lambda record, **kwargs: FakeAgent()
    )

    response = client.post(
        f"/api/sessions/{session['id']}/messages",
        json={"text": "张三什么时候出场？"},
    )

    assert response.status_code == 200
    assert "event: status" in response.text
    assert "在找原文" in response.text
    assert "event: done" in response.text
    assert "张三在第一段出场" in response.text
    assert "第一章 开端" in response.text

    session_data = client.get(f"/api/sessions/{session['id']}").json()
    assert [message["role"] for message in session_data["messages"]] == [
        "user",
        "assistant",
    ]
    assert session_data["session"]["message_count"] == 1

    journal = client.get(f"/api/sessions/{session['id']}/journal").json()
    assert journal["count"] == 1
    entry = journal["entries"][0]
    assert entry["question"] == "张三什么时候出场？"
    assert entry["status"] == "ok"
    assert entry["tool_names"] == ["search_text"]
    assert entry["citations"][0]["chapter"] == 1
    assert entry["citations"][0]["line"] == 1
    assert journal["digest"]

    shadow = (
        server.library.get(book["id"]).sessions_dir / f"{session['id']}.harness.jsonl"
    )
    assert shadow.is_file()
    from bookfriend.harness.store import load_session

    shadow_session = load_session(shadow)
    assert [event.type for event in shadow_session.events] == [
        "turn/start",
        "user/message",
        "assistant/message",
        "turn/end",
    ]
    assert shadow_session.derive_messages()[-1]["content"] == "张三在第一段出场。"

    harness = client.get(f"/api/sessions/{session['id']}/harness")
    assert harness.status_code == 200, harness.text
    harness_data = harness.json()
    assert harness_data["diff"]["ok"] is True
    assert harness_data["projections"]["sessionList"]["answered_count"] == 1

    projections = client.get(f"/api/sessions/{session['id']}/projections")
    assert projections.status_code == 200, projections.text
    projection_data = projections.json()
    assert projection_data["projections"]["transcript"]["messages"][-1][
        "content"
    ] == "张三在第一段出场。"
    assert projection_data["projections"]["pendingAsk"] is None

    rows = client.get(f"/api/books/{book['id']}/harness/sessions").json()
    assert [row["id"] for row in rows] == [session["id"]]
    assert rows[0]["title"] == "张三什么时候出场？"
    assert rows[0]["status"] == "ok"

    # Old sessions are backfilled from the turn-level log on first read.
    shadow.unlink()
    backfilled = client.get(f"/api/sessions/{session['id']}/projections").json()
    assert backfilled["projections"]["transcript"]["messages"][-1][
        "content"
    ] == "张三在第一段出场。"
    assert shadow.is_file()

    deleted = client.delete(f"/api/sessions/{session['id']}").json()
    assert deleted["deleted"] is True
    assert shadow.exists() is False
    assert deleted["journal_entries_removed"] == 1


def test_journal_backfills_existing_turns(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    session = client.post(
        f"/api/books/{book['id']}/sessions"
    ).json()
    record = server.library.get(book["id"])
    assert record is not None
    manager = server.SessionManager(record)
    meta = manager.get(session["id"])
    assert meta is not None
    manager.store(meta).append(
        QuestionResult(
            question="旧问题",
            answer="旧回答",
            status="ok",
            elapsed_ms=1,
            usage={},
            tool_trace=[
                {
                    "tool": "read_chapter",
                    "args": {"chapter": 1, "start": 1, "end": 2},
                    "observation": {
                        "chapter": 1,
                        "start": 1,
                        "end": 2,
                        "text": "张三走进房间。",
                    },
                }
            ],
        )
    )

    journal = client.get(f"/api/sessions/{session['id']}/journal").json()

    assert journal["count"] == 1
    assert journal["entries"][0]["question"] == "旧问题"
    assert journal["entries"][0]["tool_names"] == ["read_chapter"]
    assert journal["entries"][0]["citations"][0]["chapter"] == 1


def test_chat_stream_emits_reasoning_and_process_and_persists(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    session = client.post(
        f"/api/books/{book['id']}/sessions"
    ).json()

    class ProcessAgent:
        def run_question(
            self,
            text: str,
            history: list[dict[str, Any]] | None = None,
            state: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> QuestionResult:
            on_process = kwargs.get("on_process")
            on_reasoning = kwargs.get("on_reasoning")
            on_delta = kwargs.get("on_delta")
            step = {
                "id": "llm-1",
                "kind": "thinking",
                "label": "在翻书",
                "detail": "第 1 轮",
                "status": "running",
                "started_ms": 0,
                "elapsed_ms": 0,
            }
            if on_process:
                on_process(step)
            if on_reasoning:
                on_reasoning("先看张三。")
            if on_delta:
                on_delta("张三在第一段出场。")
            step = {**step, "status": "done", "elapsed_ms": 123}
            if on_process:
                on_process(step)
            return QuestionResult(
                question=text,
                answer="张三在第一段出场。",
                status="ok",
                elapsed_ms=456,
                usage={},
                reasoning="先看张三。",
                process=[step],
                timings={"first_reasoning_ms": 10, "total_ms": 456},
                protocol="responses",
                history=[
                    *(history or []),
                    {"role": "user", "content": text},
                    {"role": "assistant", "content": "张三在第一段出场。"},
                ],
            )

    monkeypatch.setattr(
        server,
        "_make_agent",
        lambda record, **kwargs: ProcessAgent(),
    )

    response = client.post(
        f"/api/sessions/{session['id']}/messages",
        json={"text": "张三什么时候出场？"},
    )

    assert response.status_code == 200
    assert "event: reasoning" in response.text
    assert "先看张三。" in response.text
    assert "event: process" in response.text
    assert '"protocol": "responses"' in response.text
    session_data = client.get(f"/api/sessions/{session['id']}").json()
    turn = session_data["turns"][0]
    assert turn["reasoning"] == "先看张三。"
    assert turn["process"][0]["label"] == "在翻书"
    assert turn["protocol"] == "responses"


def test_failed_turn_persists_process_for_refresh(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    session = client.post(
        f"/api/books/{book['id']}/sessions"
    ).json()

    class ExplodingAgent:
        def run_question(
            self,
            text: str,
            history: list[dict[str, Any]] | None = None,
            state: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> QuestionResult:
            on_process = kwargs.get("on_process")
            on_reasoning = kwargs.get("on_reasoning")
            if on_process:
                on_process(
                    {
                        "id": "llm-1",
                        "kind": "thinking",
                        "label": "在翻书",
                        "detail": "第 1 轮",
                        "status": "running",
                        "started_ms": 0,
                        "elapsed_ms": 0,
                    }
                )
            if on_reasoning:
                on_reasoning("先看张三。")
            raise RuntimeError("断流")

    monkeypatch.setattr(
        server,
        "_make_agent",
        lambda record, **kwargs: ExplodingAgent(),
    )

    response = client.post(
        f"/api/sessions/{session['id']}/messages",
        json={"text": "张三什么时候出场？"},
    )

    assert response.status_code == 200
    assert "event: error" in response.text
    assert "event: process" in response.text
    session_data = client.get(f"/api/sessions/{session['id']}").json()
    turn = session_data["turns"][0]
    assert turn["status"] == "error"
    assert turn["process"][0]["label"] == "在翻书"
    assert turn["reasoning"] == "先看张三。"
    assert session_data["messages"] == []


def test_ask_result_is_exposed(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    session = client.post(
        f"/api/books/{book['id']}/sessions"
    ).json()

    class AskAgent:
        def run_question(
            self,
            text: str,
            history: list[dict[str, Any]] | None = None,
            state: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> QuestionResult:
            return QuestionResult(
                question=text,
                answer="",
                status="ask",
                elapsed_ms=8,
                usage={},
                ask={
                    "question": "你读到哪了？",
                    "options": ["刚开始", "读完了"],
                },
            )

    monkeypatch.setattr(
        server, "_make_agent", lambda record, **kwargs: AskAgent()
    )

    response = client.post(
        f"/api/sessions/{session['id']}/messages",
        json={"text": "我想聊这本书。"},
    )

    assert "event: done" in response.text
    assert "你读到哪了" in response.text
    session_data = client.get(f"/api/sessions/{session['id']}").json()
    assert session_data["pending_ask"]["question"] == "你读到哪了？"
    assert session_data["messages"][-1]["role"] == "assistant"
    assert session_data["messages"][-1]["content"] == "你读到哪了？"


def test_knowledge_action_endpoints_are_wired(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)

    class FakeProvider:
        name = "fake"
        api_key = "test-key"
        max_output_tokens = 65536

    class FakeResult:
        def to_dict(self) -> dict[str, Any]:
            return {"status": "ok"}

    class FakeLibrarian:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def run(self, **kwargs: Any) -> FakeResult:
            return FakeResult()

    class FakeSelection:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def run(self, **kwargs: Any) -> FakeResult:
            return FakeResult()

    class FakeEval:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def run(self, **kwargs: Any) -> FakeResult:
            return FakeResult()

    monkeypatch.setattr(server, "get_provider_config", lambda provider: FakeProvider())
    monkeypatch.setattr(server, "make_client", lambda *args, **kwargs: object())
    monkeypatch.setattr(server, "LibrarianRunner", FakeLibrarian)
    monkeypatch.setattr(server, "PriorSelectionRunner", FakeSelection)
    monkeypatch.setattr(server, "EvalRunner", FakeEval)

    assert client.post(
        f"/api/books/{book['id']}/knowledge/consolidate",
        json={"max_entries": 1},
    ).json() == {"status": "ok"}
    assert client.post(
        f"/api/books/{book['id']}/knowledge/select-prior",
        json={"max_candidates": 1},
    ).json() == {"status": "ok"}
    assert client.post(
        f"/api/books/{book['id']}/knowledge/eval",
        json={"min_pass_rate": 0.8},
    ).json() == {"status": "ok"}


def test_knowledge_endpoints_read_wiki_priors_and_probes(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    record = server.library.get(book["id"])
    assert record is not None
    knowledge = KnowledgeStore(record.knowledge_root)
    knowledge.wiki.create(
        WikiEntry(
            id="wiki-1",
            book_id=record.id,
            page="一灯",
            claim="使用一阳指",
            sources=[
                {
                    "chapter": 1,
                    "start": 1,
                    "end": 2,
                    "quote": "张三走进房间。",
                }
            ],
        )
    )
    knowledge.wiki.promote("wiki-1")
    knowledge.wiki.create(
        WikiEntry(
            id="wiki-2",
            book_id=record.id,
            page="黄药师",
            claim="会弹指神通",
            sources=[
                {
                    "chapter": 1,
                    "start": 1,
                    "end": 2,
                    "quote": "张三走进房间。",
                }
            ],
        )
    )
    knowledge.priors.create(
        PriorVersion(
            id="prior-1",
            book_id=record.id,
            content="这是一段阅读先验。",
        )
    )
    knowledge.priors.promote("prior-1")
    knowledge.probes.create(
        ProbeCase(
            id="probe-1",
            book_id=record.id,
            question="张三做了什么？",
            expect={"must_include": ["张三"]},
        )
    )

    overview = client.get(
        f"/api/books/{book['id']}/knowledge/overview"
    ).json()
    assert overview["wiki"]["active"] == 1
    assert overview["priors"]["active"] == 1
    assert overview["active_prior"]["id"] == "prior-1"

    wiki = client.get(
        f"/api/books/{book['id']}/knowledge/wiki",
        params={"q": "一阳指"},
    ).json()
    assert wiki[0]["id"] == "wiki-1"
    promoted = client.post(
        f"/api/books/{book['id']}/knowledge/wiki/wiki-2/promote"
    )
    assert promoted.status_code == 200
    assert promoted.json()["status"] == "active"
    priors = client.get(
        f"/api/books/{book['id']}/knowledge/priors"
    ).json()
    assert priors[0]["id"] == "prior-1"
    probes = client.get(
        f"/api/books/{book['id']}/knowledge/probes"
    ).json()
    assert probes[0]["id"] == "probe-1"
    reports = client.get(
        f"/api/books/{book['id']}/knowledge/reports"
    ).json()
    assert reports == {"selection": None, "eval": None}


def test_session_pins_active_prior_and_agent_receives_it(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    old_session = client.post(
        f"/api/books/{book['id']}/sessions"
    ).json()
    assert old_session["prior_id"] == ""

    record = server.library.get(book["id"])
    assert record is not None
    knowledge = KnowledgeStore(record.knowledge_root)
    knowledge.priors.create(
        PriorVersion(
            id="prior-1",
            book_id=record.id,
            content="这是一段阅读先验。",
        )
    )
    knowledge.priors.promote("prior-1")
    monkeypatch.setenv("BOOKFRIEND_USE_PRIOR", "on")

    new_session = client.post(
        f"/api/books/{book['id']}/sessions"
    ).json()
    assert new_session["prior_id"] == "prior-1"

    captured: dict[str, Any] = {}

    class PriorAgent:
        def run_question(
            self,
            text: str,
            history: list[dict[str, Any]] | None = None,
            state: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> QuestionResult:
            captured.update(kwargs)
            return QuestionResult(
                question=text,
                answer="回答。",
                status="ok",
                elapsed_ms=1,
                usage={},
                history=[
                    *(history or []),
                    {"role": "user", "content": text},
                    {"role": "assistant", "content": "回答。"},
                ],
            )

    def make_prior_agent(record: Any, **kwargs: Any) -> PriorAgent:
        captured.update(kwargs)
        return PriorAgent()

    monkeypatch.setattr(server, "_make_agent", make_prior_agent)
    response = client.post(
        f"/api/sessions/{new_session['id']}/messages",
        json={"text": "测试阅读先验。"},
    )

    assert response.status_code == 200
    assert captured["reading_prior"] == "这是一段阅读先验。"
    assert captured["reading_prior_id"] == "prior-1"

    old_response = client.post(
        f"/api/sessions/{old_session['id']}/messages",
        json={"text": "旧会话没有先验。"},
    )
    assert old_response.status_code == 200
    assert captured["reading_prior"] == ""
    assert captured["reading_prior_id"] == ""


def test_manual_compaction_persists_history(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = make_client(tmp_path, monkeypatch)
    book = upload_book(client)
    session = client.post(
        f"/api/books/{book['id']}/sessions"
    ).json()
    record = server.library.get(book["id"])
    assert record is not None
    manager = server.SessionManager(record)
    meta = manager.get(session["id"])
    assert meta is not None
    store = manager.store(meta)
    store.append(
        QuestionResult(
            question="旧问题",
            answer="旧回答",
            status="ok",
            elapsed_ms=1,
            usage={},
            history=[
                {"role": "user", "content": "旧问题"},
                {"role": "assistant", "content": "旧回答"},
            ],
        )
    )

    class CompactAgent:
        def context_snapshot(
            self,
            history: list[dict[str, Any]],
        ) -> dict[str, Any]:
            return {
                "tokens": 1000,
                "raw_tokens": 900.0,
                "calibration": 1.0,
                "messages": len(history),
                "system_chars": 10,
                "budget": ContextBudget().to_dict(),
            }

        def compact_history(
            self,
            history: list[dict[str, Any]],
            *,
            force: bool = True,
            memory_anchors: list[str] | None = None,
        ) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, int]]:
            compacted = [
                {
                    "role": "system",
                    "content": (
                        "[早期对话摘要，手动压缩；具体原文可用工具重查]\n"
                        "旧对话摘要"
                    ),
                },
                {"role": "user", "content": "最近问题"},
            ]
            return (
                compacted,
                {
                    "before_tokens": 1000,
                    "after_tokens": 100,
                    "covered_turns": 1,
                    "kept_messages": 1,
                    "dropped_messages": 2,
                    "summary": "旧对话摘要",
                    "summary_chars": 5,
                    "mode": "model",
                    "error": "",
                },
                {
                    "prompt_tokens": 500,
                    "completion_tokens": 50,
                    "llm_calls": 1,
                },
            )

    monkeypatch.setattr(
        server,
        "_make_agent",
        lambda record, **kwargs: CompactAgent(),
    )

    response = client.post(f"/api/sessions/{session['id']}/compact")

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["compacted"] is True
    assert data["before_tokens"] == 1000
    assert data["after_tokens"] == 100
    assert data["summary"] == "旧对话摘要"
    assert store.last_compaction() is not None

    session_data = client.get(f"/api/sessions/{session['id']}").json()
    assert session_data["messages"][0]["content"].startswith("[早期对话摘要")
    assert session_data["messages"][-1] == {
        "role": "user",
        "content": "最近问题",
    }
