from __future__ import annotations

import json
from pathlib import Path

from bookfriend.agent import QuestionResult
from bookfriend.library import BookRecord
from bookfriend.session import SessionStore
from bookfriend.sessions import SessionManager


def make_result(question: str, answer: str) -> QuestionResult:
    return QuestionResult(
        question=question,
        answer=answer,
        status="ok",
        elapsed_ms=1234,
        usage={
            "prompt_tokens": 100,
            "completion_tokens": 20,
            "reasoning_tokens": 0,
            "llm_calls": 1,
            "tool_calls": 0,
            "web_calls": 0,
        },
        tool_trace=[{"tool": "book_memory", "args": {}}],
        trace=[{"event": "question_start", "context_chars": 10}],
    )


def test_session_roundtrip_restores_messages_and_state(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "session.jsonl")
    state = {"goal": "聊透黄药师", "todos": ["查原文", "给判断"]}
    store.append(make_result("评价一下黄药师。", "他是个有情的暴君。"), state=state)
    store.append(make_result("那他配当师父吗？", "不配。"))

    assert store.messages() == [
        {"role": "user", "content": "评价一下黄药师。"},
        {"role": "assistant", "content": "他是个有情的暴君。"},
        {"role": "user", "content": "那他配当师父吗？"},
        {"role": "assistant", "content": "不配。"},
    ]
    assert store.last_state() == state
    assert store.context()["state"] == state
    assert len(store.turns()) == 2
    record = store.turns()[0]
    assert record["trace"][0]["event"] == "question_start"
    assert record["tool_trace"][0]["tool"] == "book_memory"


def test_session_turn_id_roundtrip(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "session.jsonl")
    result = make_result("q1", "a1")
    result.turn_id = "turn-12345678"
    store.append(result)

    stored = store.turn_by_id("turn-12345678")
    assert stored is not None
    assert stored["turn_id"] == "turn-12345678"
    assert store.turn_by_id("missing") is None


def test_session_resume_keeps_compaction_summary(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "session.jsonl")
    summary = {
        "role": "system",
        "content": "[早期对话摘要，自动压缩；具体原文可用工具重查]\n旧对话摘要",
    }
    first = make_result("q1", "a1")
    first.history = [
        summary,
        {"role": "user", "content": "q1"},
        {"role": "assistant", "content": "a1"},
    ]
    first.trace.append({"event": "compaction", "summary": "旧对话摘要"})
    store.append(first, state={"goal": "g"})
    store.append(make_result("q2", "a2"))

    messages = store.messages()
    assert messages[0] == summary
    assert messages[-2:] == [
        {"role": "user", "content": "q2"},
        {"role": "assistant", "content": "a2"},
    ]

    trimmed = store.messages(limit=2)
    assert trimmed[0] == summary
    assert trimmed[-2:] == [
        {"role": "user", "content": "q2"},
        {"role": "assistant", "content": "a2"},
    ]


def test_session_persists_full_reasoning_process_and_timings(
    tmp_path: Path,
) -> None:
    store = SessionStore(tmp_path / "session.jsonl")
    result = make_result("q", "a")
    result.reasoning = "完整思路" * 5000
    result.process = [
        {
            "id": "llm-1",
            "kind": "thinking",
            "label": "在翻书",
            "detail": "第 1 轮",
            "status": "done",
            "elapsed_ms": 1200,
        }
    ]
    result.timings = {"first_reasoning_ms": 300, "total_ms": 2400}
    result.protocol = "responses"
    store.append(result)

    turn = store.turns()[0]
    assert turn["reasoning"] == result.reasoning
    assert len(turn["reasoning"]) == 20000
    assert turn["process"][0]["label"] == "在翻书"
    assert turn["timings"]["first_reasoning_ms"] == 300
    assert turn["protocol"] == "responses"


def test_cancelled_turn_keeps_process_but_not_model_history(
    tmp_path: Path,
) -> None:
    store = SessionStore(tmp_path / "session.jsonl")
    result = make_result("q", "")
    result.status = "cancelled"
    result.process = [
        {
            "id": "llm-1",
            "kind": "thinking",
            "label": "在翻书",
            "status": "running",
            "elapsed_ms": 0,
        }
    ]
    result.reasoning = "先找。"
    store.append(result)

    assert store.messages() == []
    turn = store.turns()[0]
    assert turn["status"] == "cancelled"
    assert turn["process"][0]["label"] == "在翻书"


def test_error_turn_keeps_process_but_not_model_history(
    tmp_path: Path,
) -> None:
    store = SessionStore(tmp_path / "session.jsonl")
    result = make_result("q", "")
    result.status = "error"
    result.error = "断流"
    result.process = [
        {
            "id": "llm-1",
            "kind": "thinking",
            "label": "在翻书",
            "status": "error",
            "elapsed_ms": 10,
        }
    ]
    result.reasoning = "先找。"
    store.append(result, state={"goal": "g"})

    assert store.messages() == []
    turn = store.turns()[0]
    assert turn["status"] == "error"
    assert turn["process"][0]["status"] == "error"


def test_ask_turn_enters_history_as_the_question_itself(
    tmp_path: Path,
) -> None:
    store = SessionStore(tmp_path / "session.jsonl")
    result = make_result("我想聊一个人物。", "")
    result.status = "ask"
    result.ask = {"question": "你想聊谁？", "options": ["林默", "纸条"]}
    store.append(result, state={"goal": "聊人物"})

    assert store.messages() == [
        {"role": "user", "content": "我想聊一个人物。"},
        {"role": "assistant", "content": "你想聊谁？"},
    ]


def test_session_ignores_corrupt_lines(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    good = {
        "type": "turn",
        "question": "q",
        "answer": "a",
        "state": {"goal": "g"},
    }
    path.write_text(
        "not json\n" + json.dumps(good, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    store = SessionStore(path)
    assert store.messages() == [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "a"},
    ]
    assert store.last_state() == {"goal": "g"}

def test_session_list_backfills_generic_title(tmp_path: Path) -> None:
    record = BookRecord(id="book-1", title="测试书").bind(tmp_path)
    manager = SessionManager(record)
    meta = manager.create()
    original_updated = meta.updated_at
    manager.store(meta).append(
        make_result("黄蓉第一次出场在哪一章？", "第七章。")
    )

    listed = manager.list()

    assert len(listed) == 1
    assert listed[0].title == "黄蓉第一次出场在哪一章？"
    assert listed[0].updated_at == original_updated


def test_active_turn_start_snapshot_and_close(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "session.jsonl")
    store.append_turn_start(
        "turn-open",
        "郭靖第一次到张家口遇到谁？",
        narration=False,
        corpus_fingerprint="fp",
    )
    store.append_turn_snapshot(
        "turn-open",
        status="running",
        status_text="在翻书",
        text="黄",
        narration="我先翻一下。",
        reasoning="",
        process=[{"id": "tool-1", "status": "running"}],
        last_event_seq=12,
        elapsed_ms=1800,
    )

    active = store.active_turn()
    assert active is not None
    assert active["turn_id"] == "turn-open"
    assert active["text"] == "黄"
    assert active["narration"] == "我先翻一下。"
    assert active["last_event_seq"] == 12
    assert active["narration_enabled"] is False
    assert store.turns() == []
    assert [item["turn_id"] for item in store.pending_turn_starts()] == [
        "turn-open"
    ]
    assert store.turn_snapshot("turn-open") is not None

    result = make_result("郭靖第一次到张家口遇到谁？", "黄蓉。")
    result.turn_id = "turn-open"
    store.append(result, corpus_fingerprint="fp")

    assert store.active_turn() is None
    assert store.pending_turn_starts() == []
    assert [turn["turn_id"] for turn in store.turns()] == ["turn-open"]
    assert store.turn_by_id("turn-open") is not None
