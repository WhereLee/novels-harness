from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bookfriend import ingest as ingest_module
from bookfriend import server
from bookfriend.agent import BookFriendAgent, QuestionResult
from bookfriend.context import ContextBudget, TokenEstimator
from bookfriend.evaluation import EvalRunner
from bookfriend.ingest import ingest_bytes
from bookfriend.internal_auth import (
    HEADER_NONCE,
    HEADER_SIGNATURE,
    HEADER_TIMESTAMP,
    InternalAuthMiddleware,
    sign,
    verify,
)
from bookfriend.journal import JournalEntry, JournalStore
from bookfriend.knowledge import (
    KnowledgeStore,
    ProbeCase,
    WikiEntry,
    WikiStore,
)
from bookfriend.librarian import LibrarianRunner
from bookfriend.library import BookRecord, Library
from bookfriend.session import SessionStore
from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from novel_harness.llm import LLMResponse, ResponsesClient, ToolCall


# --------------------------------------------------------------------------
# 夹具
# --------------------------------------------------------------------------


def _provider() -> ProviderConfig:
    return ProviderConfig(
        name="fake",
        api_key="",
        base_url="http://127.0.0.1",
        timeout=1,
        max_retries=1,
        max_output_tokens=1024,
    )


def _model() -> ModelSpec:
    return ModelSpec(alias="fake", provider="fake", model="fake")


def _temp_book(tmp_path: Path) -> Book:
    raw = tmp_path / "测试书" / "raw"
    raw.mkdir(parents=True)
    text = "一灯用一阳指。\n王重阳传先天功。\n"
    (raw / "001_第一章.txt").write_text(text, encoding="utf-8")
    (raw / "manifest.json").write_text(
        json.dumps(
            {
                "sections": [
                    {
                        "seq": 1,
                        "kind": "chapter",
                        "title": "第一章",
                        "file": "001_第一章.txt",
                        "chars": len(text),
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return Book(tmp_path, "测试书")


def _tiny_budget(**overrides: Any) -> ContextBudget:
    values: dict[str, Any] = {
        "context_tokens": 10_000,
        "output_reserve_tokens": 1_000,
        "compact_at_tokens": 200,
        "keep_recent_tokens": 90,
        "tool_result_tokens": 5_000,
        "compaction_summary_tokens": 100,
    }
    values.update(overrides)
    return ContextBudget(**values)


def _long_messages() -> list[dict[str, Any]]:
    return [
        {"role": "user", "content": "u1" + "x" * 120},
        {"role": "assistant", "content": "a1" + "y" * 120},
        {"role": "user", "content": "u2" + "x" * 120},
        {"role": "assistant", "content": "a2" + "y" * 120},
    ]


def _make_record(tmp_path: Path) -> BookRecord:
    root = tmp_path / "book-1"
    raw = root / "raw"
    raw.mkdir(parents=True)
    text = "一灯用一阳指。\n"
    (raw / "001_第一章.txt").write_text(text, encoding="utf-8")
    (raw / "manifest.json").write_text(
        json.dumps(
            {
                "sections": [
                    {
                        "seq": 1,
                        "kind": "chapter",
                        "title": "第一章",
                        "file": "001_第一章.txt",
                        "chars": len(text),
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return BookRecord(id="book-1", title="测试书", status="ready").bind(root)


def _server_client(tmp_path: Path, monkeypatch: Any) -> TestClient:
    monkeypatch.setattr(server, "library", Library(tmp_path / "library"))
    monkeypatch.setattr(server, "LIBRARY_ROOT", tmp_path / "library")
    monkeypatch.setenv("BOOKFRIEND_AUTO_PROFILE", "off")
    return TestClient(server.app)


def _upload(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/books",
        files={
            "file": (
                "测试小说.txt",
                "第一章 开端\n张三走进房间。\n".encode("utf-8"),
                "text/plain",
            )
        },
        data={"title": "测试小说", "author": "某人"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _sse_events(text: str) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        name = ""
        data = ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = line[len("data: ") :]
        if name and data:
            try:
                out.append((name, json.loads(data)))
            except json.JSONDecodeError:
                continue
    return out


# --------------------------------------------------------------------------
# A1 Responses 协议补 temperature
# --------------------------------------------------------------------------


def test_responses_payload_sends_temperature(monkeypatch: Any) -> None:
    client = ResponsesClient(_provider(), _model())
    messages = [{"role": "user", "content": "你好"}]

    payload = client._payload(
        messages,
        tools=None,
        tool_choice=None,
        max_tokens=None,
        extra_body=None,
        stream=False,
        temperature=0.5,
    )
    assert payload["temperature"] == 0.5

    monkeypatch.setenv("BOOKFRIEND_RESPONSES_TEMPERATURE", "off")
    payload = client._payload(
        messages,
        tools=None,
        tool_choice=None,
        max_tokens=None,
        extra_body=None,
        stream=False,
        temperature=0.5,
    )
    assert "temperature" not in payload


def test_responses_payload_drops_chat_only_thinking_switch() -> None:
    client = ResponsesClient(_provider(), _model())

    payload = client._payload(
        [{"role": "user", "content": "你好"}],
        tools=None,
        tool_choice=None,
        max_tokens=None,
        extra_body={"thinking": {"type": "disabled"}},
        stream=False,
        temperature=0.2,
    )

    assert "thinking" not in payload


# --------------------------------------------------------------------------
# A2 输出预留参与预算
# --------------------------------------------------------------------------


def test_budget_rejects_compact_at_plus_output_reserve_overflow() -> None:
    with pytest.raises(ValueError):
        ContextBudget(
            context_tokens=10_000,
            output_reserve_tokens=9_000,
            compact_at_tokens=5_000,
        )


def test_compact_trigger_leaves_room_for_output() -> None:
    budget = ContextBudget()

    assert budget.compact_trigger_tokens == budget.compact_at_tokens
    assert (
        budget.compact_trigger_tokens + budget.output_reserve_tokens
        <= budget.context_tokens
    )
    assert budget.to_dict()["compact_trigger_tokens"] == budget.compact_at_tokens


# --------------------------------------------------------------------------
# A4 工具结果压缩
# --------------------------------------------------------------------------


def test_tool_compaction_covers_any_tool_and_protects_recent() -> None:
    agent = BookFriendAgent.__new__(BookFriendAgent)
    agent.budget = _tiny_budget(tool_result_tokens=100)
    agent.estimator = TokenEstimator()
    big = "x" * 5000
    messages: list[dict[str, Any]] = [
        {"role": "tool", "name": "research", "content": json.dumps({"brief": big})},
        {
            "role": "tool",
            "name": "wiki_get",
            "content": json.dumps({"entry": {"claim": big}}),
        },
        {
            "role": "tool",
            "name": "read_chapter",
            "content": json.dumps({"text": big}),
        },
        {
            "role": "tool",
            "name": "read_chapter",
            "content": json.dumps({"text": big}),
        },
    ]

    meta = agent._compact_tool_messages(messages)

    assert meta is not None
    assert meta["compacted_messages"] == 2
    assert json.loads(messages[0]["content"])["compacted"] is True
    assert json.loads(messages[1]["content"])["compacted"] is True
    # 最近两条是模型当前在用的证据，必须保持完整。
    assert json.loads(messages[2]["content"])["text"] == big
    assert json.loads(messages[3]["content"])["text"] == big


def test_tool_compaction_is_a_noop_within_budget() -> None:
    agent = BookFriendAgent.__new__(BookFriendAgent)
    agent.budget = _tiny_budget(tool_result_tokens=9_000)
    agent.estimator = TokenEstimator()
    messages = [{"role": "tool", "name": "stats", "content": json.dumps({"total": 1})}]

    assert agent._compact_tool_messages(messages) is None


# --------------------------------------------------------------------------
# A6 评测回归判定绑定探针集合
# --------------------------------------------------------------------------


class _FixedAgent:
    def __init__(self, answer: str):
        self.answer = answer

    def run_question(self, question: str) -> QuestionResult:
        return QuestionResult(
            question=question,
            answer=self.answer,
            status="ok",
            elapsed_ms=1,
            usage={"tool_calls": 1},
            tool_trace=[
                {
                    "tool": "read_chapter",
                    "args": {"chapter": 1, "start": 1},
                    "observation": {"chapter": 1, "text": "原文"},
                }
            ],
        )


def test_eval_drops_previous_rate_when_probe_set_changes(tmp_path: Path) -> None:
    record = _make_record(tmp_path)
    knowledge = KnowledgeStore(record.knowledge_root)
    knowledge.probes.create(
        ProbeCase(
            id="p1",
            book_id="book-1",
            question="一灯用什么功夫？",
            expect={"must_include": ["一阳指"]},
        )
    )

    first = EvalRunner(record, lambda prior, prior_id: _FixedAgent("一阳指")).run()
    assert first.passed is True

    knowledge.probes.create(
        ProbeCase(
            id="p2",
            book_id="book-1",
            question="一灯还用什么？",
            expect={"must_include": ["一阳指"]},
        )
    )
    second = EvalRunner(record, lambda prior, prior_id: _FixedAgent("一阳指")).run()

    assert second.probe_set_hash != first.probe_set_hash
    assert second.previous_pass_rate is None
    assert second.delta is None
    assert second.passed is True


def test_eval_vetoes_regression_on_the_same_probe_set(tmp_path: Path) -> None:
    record = _make_record(tmp_path)
    knowledge = KnowledgeStore(record.knowledge_root)
    knowledge.probes.create(
        ProbeCase(
            id="p1",
            book_id="book-1",
            question="一灯用什么功夫？",
            expect={"must_include": ["一阳指"]},
        )
    )

    first = EvalRunner(record, lambda prior, prior_id: _FixedAgent("一阳指")).run()
    assert first.passed is True

    second = EvalRunner(record, lambda prior, prior_id: _FixedAgent("不知道")).run()

    assert second.probe_set_hash == first.probe_set_hash
    assert second.previous_pass_rate == 1.0
    assert second.delta is not None and second.delta < 0
    assert second.passed is False


# --------------------------------------------------------------------------
# B2 压缩 + ask_user 同轮不丢消息
# --------------------------------------------------------------------------


class _AskClient:
    def __init__(self) -> None:
        self.calls = 0

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResponse:
        self.calls += 1
        if kwargs.get("tools"):
            return LLMResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="c1",
                        name="ask_user",
                        arguments=json.dumps(
                            {"question": "你读到哪了？"},
                            ensure_ascii=False,
                        ),
                    )
                ],
                annotations=[],
                prompt_tokens=10,
                completion_tokens=5,
                finish_reason="tool_calls",
            )
        return LLMResponse(
            content="旧对话摘要",
            tool_calls=[],
            annotations=[],
            prompt_tokens=10,
            completion_tokens=5,
            finish_reason="stop",
        )


def test_ask_question_survives_a_compacted_history(tmp_path: Path) -> None:
    agent = BookFriendAgent(
        _temp_book(tmp_path),
        _provider(),
        _model(),
        max_steps=5,
        max_tool_calls=3,
        time_budget_s=10,
        budget=_tiny_budget(),
    )
    agent.client = _AskClient()  # type: ignore[assignment]

    result = agent.run_question("我想聊这本书。", history=_long_messages())

    assert result.status == "ask"
    assert result.history[-1] == {
        "role": "assistant",
        "content": "你读到哪了？",
    }

    store = SessionStore(tmp_path / "session.jsonl")
    store.append(result, state={})
    assert {"role": "assistant", "content": "你读到哪了？"} in store.messages()


# --------------------------------------------------------------------------
# B5 上传失败不留孤儿书目
# --------------------------------------------------------------------------


def test_failed_ingest_removes_the_book_directory(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    library = Library(tmp_path / "library")

    def boom(title: str, seq: int) -> str:
        raise RuntimeError("磁盘写失败")

    monkeypatch.setattr(ingest_module, "_safe_filename", boom)

    with pytest.raises(RuntimeError):
        ingest_bytes(
            library,
            data="第一章 开端\n正文内容。\n".encode("utf-8"),
            title="测试书",
        )

    assert list((tmp_path / "library").glob("*/book.json")) == []
    assert list((tmp_path / "library").glob("*")) == []


def test_successful_ingest_records_corpus_fingerprint(tmp_path: Path) -> None:
    library = Library(tmp_path / "library")

    record = ingest_bytes(
        library,
        data="第一章 开端\n正文内容。\n".encode("utf-8"),
        title="测试书",
    )

    assert record.corpus_fingerprint
    reloaded = library.get(record.id)
    assert reloaded is not None
    assert reloaded.corpus_fingerprint == record.corpus_fingerprint


# --------------------------------------------------------------------------
# D1 JSONL 缓存感知外部写入
# --------------------------------------------------------------------------


def _wiki_entry(entry_id: str, claim: str, line: int) -> WikiEntry:
    return WikiEntry(
        id=entry_id,
        book_id="b1",
        page="人物",
        claim=claim,
        sources=[{"chapter": 1, "start": line, "end": line, "quote": "q"}],
    )


def test_jsonl_cache_sees_external_append(tmp_path: Path) -> None:
    path = tmp_path / "wiki.jsonl"
    store = WikiStore(path)
    store.create(_wiki_entry("w1", "甲", 1))
    assert {entry.id for entry in store.entries()} == {"w1"}

    external = _wiki_entry("w2", "乙", 2)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(external.to_dict(), ensure_ascii=False) + "\n")

    assert {entry.id for entry in store.entries()} == {"w1", "w2"}


def test_journal_cache_sees_external_append(tmp_path: Path) -> None:
    path = tmp_path / "journal.jsonl"
    store = JournalStore(path)
    store.append(
        JournalEntry(
            id="s1:1",
            book_id="b1",
            session_id="s1",
            turn=1,
            status="ok",
            question="问题一",
        )
    )
    assert len(store.entries()) == 1

    external = JournalEntry(
        id="s1:2",
        book_id="b1",
        session_id="s1",
        turn=2,
        status="ok",
        question="问题二",
    )
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(external.to_dict(), ensure_ascii=False) + "\n")

    assert [entry.question for entry in store.entries()] == ["问题一", "问题二"]


# --------------------------------------------------------------------------
# D3 知识任务异步
# --------------------------------------------------------------------------


def _patch_knowledge_runners(monkeypatch: Any) -> None:
    class FakeProvider:
        name = "fake"
        api_key = "test-key"
        max_output_tokens = 65536

    class FakeResult:
        def to_dict(self) -> dict[str, Any]:
            return {"status": "ok"}

    class FakeRunner:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def run(self, **kwargs: Any) -> FakeResult:
            return FakeResult()

    monkeypatch.setattr(
        server, "get_provider_config", lambda provider: FakeProvider()
    )
    monkeypatch.setattr(server, "make_client", lambda *a, **k: object())
    monkeypatch.setattr(server, "LibrarianRunner", FakeRunner)
    monkeypatch.setattr(server, "PriorSelectionRunner", FakeRunner)
    monkeypatch.setattr(server, "EvalRunner", FakeRunner)


def test_knowledge_job_runs_async_and_can_be_polled(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = _server_client(tmp_path, monkeypatch)
    book = _upload(client)
    _patch_knowledge_runners(monkeypatch)

    submit = client.post(
        f"/api/books/{book['id']}/knowledge/consolidate?async=1",
        json={"max_entries": 1},
    )
    assert submit.status_code == 200, submit.text
    job_id = submit.json()["job_id"]
    assert submit.json()["status"] == "running"

    job: dict[str, Any] = {}
    for _ in range(200):
        job = client.get(
            f"/api/books/{book['id']}/knowledge/jobs/{job_id}"
        ).json()
        if job["status"] != "running":
            break
        time.sleep(0.02)

    assert job["status"] == "succeeded"
    assert job["result"] == {"status": "ok"}
    assert job["finished_at"]


def test_knowledge_job_rejects_unknown_id(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = _server_client(tmp_path, monkeypatch)
    book = _upload(client)

    response = client.get(
        f"/api/books/{book['id']}/knowledge/jobs/does-not-exist"
    )

    assert response.status_code == 404


def test_knowledge_sync_mode_still_returns_result(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = _server_client(tmp_path, monkeypatch)
    book = _upload(client)
    _patch_knowledge_runners(monkeypatch)

    response = client.post(
        f"/api/books/{book['id']}/knowledge/eval",
        json={"min_pass_rate": 0.8},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# --------------------------------------------------------------------------
# D4 服务间鉴权
# --------------------------------------------------------------------------


def test_internal_auth_accepts_a_valid_signature() -> None:
    secret = "s3cret"
    body = b'{"text":"hi"}'
    timestamp = str(int(time.time()))
    nonce = "n" * 16
    signature = sign(secret, "POST", "/api/x", timestamp, nonce, body)

    ok, reason = verify(
        secret, "POST", "/api/x", timestamp, nonce, signature, body
    )

    assert ok is True
    assert reason == ""


def test_internal_auth_rejects_replay() -> None:
    secret = "s3cret"
    body = b"{}"
    timestamp = str(int(time.time()))
    nonce = "r" * 16
    signature = sign(secret, "POST", "/api/x", timestamp, nonce, body)

    assert verify(secret, "POST", "/api/x", timestamp, nonce, signature, body)[0]
    ok, reason = verify(
        secret, "POST", "/api/x", timestamp, nonce, signature, body
    )

    assert ok is False
    assert "nonce" in reason


def test_internal_auth_rejects_tampering_and_skew() -> None:
    secret = "s3cret"
    body = b'{"text":"hi"}'
    timestamp = str(int(time.time()))
    nonce = "t" * 16
    signature = sign(secret, "POST", "/api/x", timestamp, nonce, body)

    tampered = verify(
        secret, "POST", "/api/x", timestamp, nonce, signature, b'{"text":"no"}'
    )
    assert tampered[0] is False

    old = str(int(time.time()) - 3600)
    stale = verify(
        secret,
        "POST",
        "/api/x",
        old,
        nonce,
        sign(secret, "POST", "/api/x", old, nonce, body),
        body,
    )
    assert stale[0] is False

    short_nonce = verify(
        secret,
        "POST",
        "/api/x",
        timestamp,
        "abc",
        sign(secret, "POST", "/api/x", timestamp, "abc", body),
        body,
    )
    assert short_nonce[0] is False


def test_internal_auth_middleware_buffers_and_replays_the_body() -> None:
    app = FastAPI()

    @app.post("/echo")
    def echo(payload: dict[str, Any]) -> dict[str, Any]:
        return payload

    app.add_middleware(InternalAuthMiddleware, secret="s3cret")
    client = TestClient(app)
    body = b'{"text":"hi"}'

    assert client.post("/echo", json={"text": "hi"}).status_code == 401

    timestamp = str(int(time.time()))
    nonce = "m" * 16
    signature = sign("s3cret", "POST", "/echo", timestamp, nonce, body)
    response = client.post(
        "/echo",
        content=body,
        headers={
            "Content-Type": "application/json",
            HEADER_TIMESTAMP: timestamp,
            HEADER_NONCE: nonce,
            HEADER_SIGNATURE: signature,
        },
    )

    assert response.status_code == 200
    assert response.json() == {"text": "hi"}


def test_internal_auth_middleware_skips_health() -> None:
    app = FastAPI()

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True}

    app.add_middleware(InternalAuthMiddleware, secret="s3cret")
    client = TestClient(app)

    assert client.get("/api/health").status_code == 200


# --------------------------------------------------------------------------
# D6 语料指纹
# --------------------------------------------------------------------------


def test_librarian_skips_journal_from_a_different_corpus(tmp_path: Path) -> None:
    record = _make_record(tmp_path)
    record.corpus_fingerprint = "current-fingerprint"
    journal = JournalStore(record.knowledge_root / "journal.jsonl")
    journal.append(
        JournalEntry(
            id="s1:1",
            book_id="book-1",
            session_id="s1",
            turn=1,
            status="ok",
            question="一灯用什么功夫？",
            citations=[
                {
                    "chapter": 1,
                    "line": 1,
                    "title": "第一章",
                    "text": "一灯用一阳指。",
                }
            ],
            corpus_fingerprint="stale-fingerprint",
        )
    )

    runner = LibrarianRunner(record.book(tmp_path), record, object())
    result = runner.run()

    assert result.status == "noop"
    assert any("语料指纹" in warning for warning in result.warnings)


def test_librarian_keeps_journal_with_matching_fingerprint(tmp_path: Path) -> None:
    record = _make_record(tmp_path)
    record.corpus_fingerprint = "same-fingerprint"
    journal = JournalStore(record.knowledge_root / "journal.jsonl")
    journal.append(
        JournalEntry(
            id="s1:1",
            book_id="book-1",
            session_id="s1",
            turn=1,
            status="ok",
            question="一灯用什么功夫？",
            citations=[
                {
                    "chapter": 1,
                    "line": 1,
                    "title": "第一章",
                    "text": "一灯用一阳指。",
                }
            ],
            corpus_fingerprint="same-fingerprint",
        )
    )

    runner = LibrarianRunner(record.book(tmp_path), record, object())
    result = runner.run(dry_run=True)

    assert result.status == "dry_run"
    assert not any("语料指纹" in warning for warning in result.warnings)


# --------------------------------------------------------------------------
# D7 / D8 usage 与 request_id 上报
# --------------------------------------------------------------------------


def test_error_event_carries_usage_and_request_id(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = _server_client(tmp_path, monkeypatch)
    book = _upload(client)
    session = client.post(f"/api/books/{book['id']}/sessions").json()

    class ExplodingAgent:
        last_usage = {"prompt_tokens": 123, "llm_calls": 2}

        def run_question(
            self,
            text: str,
            history: list[dict[str, Any]] | None = None,
            state: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> QuestionResult:
            raise RuntimeError("断流")

    monkeypatch.setattr(
        server, "_make_agent", lambda record, **kwargs: ExplodingAgent()
    )

    response = client.post(
        f"/api/sessions/{session['id']}/messages",
        json={"text": "张三什么时候出场？"},
    )

    events = dict(_sse_events(response.text))
    assert "error" in events
    assert events["error"]["usage"] == {"prompt_tokens": 123, "llm_calls": 2}
    assert events["error"]["request_id"]


def test_cancelled_event_carries_usage(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = _server_client(tmp_path, monkeypatch)
    book = _upload(client)
    session = client.post(f"/api/books/{book['id']}/sessions").json()
    session_id = session["id"]

    class SlowAgent:
        last_usage = {"prompt_tokens": 7}

        def run_question(
            self,
            text: str,
            history: list[dict[str, Any]] | None = None,
            state: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> QuestionResult:
            time.sleep(0.4)
            return QuestionResult(
                question=text,
                answer="半截回答",
                status="ok",
                elapsed_ms=1,
                usage={"prompt_tokens": 7},
            )

    monkeypatch.setattr(
        server, "_make_agent", lambda record, **kwargs: SlowAgent()
    )

    def cancel() -> None:
        time.sleep(0.1)
        client.post(f"/api/sessions/{session_id}/cancel")

    canceller = threading.Thread(target=cancel, daemon=True)
    canceller.start()
    response = client.post(
        f"/api/sessions/{session_id}/messages",
        json={"text": "张三什么时候出场？"},
    )
    canceller.join(timeout=5)

    events = dict(_sse_events(response.text))
    assert "cancelled" in events
    assert events["cancelled"]["usage"] == {"prompt_tokens": 7}


def test_every_response_carries_a_request_id(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = _server_client(tmp_path, monkeypatch)

    response = client.get("/api/health")

    assert response.headers["x-request-id"]


def test_request_id_is_propagated_from_the_caller(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    client = _server_client(tmp_path, monkeypatch)

    response = client.get("/api/health", headers={"X-Request-Id": "abc123"})

    assert response.headers["x-request-id"] == "abc123"
