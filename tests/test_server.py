from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from bookfriend.agent import QuestionResult
from bookfriend.library import Library
from bookfriend.profile import BookProfile, save_profile
from bookfriend import server


def make_client(tmp_path: Path, monkeypatch: Any) -> TestClient:
    monkeypatch.setattr(server, "library", Library(tmp_path / "library"))
    server.LIBRARY_ROOT = tmp_path / "library"

    def fake_profile(record: Any) -> None:
        save_profile(
            record.profile_path,
            BookProfile(title=record.title, confidence="low"),
        )
        record.status = "ready"
        record.save()

    monkeypatch.setattr(server, "_profile_task", fake_profile)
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

    monkeypatch.setattr(server, "_make_agent", lambda record: FakeAgent())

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
        server, "_make_agent", lambda record: ProcessAgent()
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
        server, "_make_agent", lambda record: ExplodingAgent()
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

    monkeypatch.setattr(server, "_make_agent", lambda record: AskAgent())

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
