from __future__ import annotations

import json
from pathlib import Path

import pytest

from bookfriend.harness import (
    JsonlSessionStore,
    Session,
    SessionHeader,
    default_registry,
    derive_messages,
    import_legacy_session,
    load_session,
)


def make_session() -> Session:
    return Session(
        SessionHeader(
            id="session-1",
            created_at=1_700_000_000_000,
            book_id="book-1",
            title="新对话",
        )
    )


def test_append_derive_and_projection() -> None:
    session = make_session()
    session.append(
        "turn/start",
        {"turn": 0, "turn_id": "turn-1", "question": "郭靖最像谁？"},
    )
    session.append_surface(
        "user/message",
        {"content": "郭靖最像谁？", "source": {"kind": "user"}},
    )
    session.append_surface(
        "assistant/message",
        {
            "content": "像洪七公。",
            "status": "ok",
            "citations": [{"chapter": 1, "line": 2, "text": "原文"}],
            "ask": {"question": "还聊谁？"},
            "process": [{"id": "p1", "status": "done"}],
        },
    )
    session.append("turn/end", {"turn": 0, "reason": {"kind": "completed"}})

    assert derive_messages(session.events) == [
        {"role": "user", "content": "郭靖最像谁？", "source": {"kind": "user"}},
        {
            "role": "assistant",
            "content": "像洪七公。",
            "status": "ok",
            "citations": [{"chapter": 1, "line": 2, "text": "原文"}],
        },
    ]

    projections = default_registry().snapshot(session)
    answer = projections["transcript"]["messages"][-1]
    assert answer["content"] == "像洪七公。"
    assert answer["citations"] == [{"chapter": 1, "line": 2, "text": "原文"}]
    assert answer["process"] == [{"id": "p1", "status": "done"}]
    assert projections["sessionList"]["title"] == "郭靖最像谁？"
    assert projections["sessionList"]["answered_count"] == 1
    assert projections["activeTurn"] is None
    assert projections["latestTurn"]["status"] == "ok"
    assert projections["pendingAsk"] == {"question": "还聊谁？"}


def test_active_turn_folds_attempts_and_cancel_reason() -> None:
    session = make_session()
    session.append("turn/start", {"turn": 0, "turn_id": "t1", "question": "q"})
    session.append(
        "assistant/attempt",
        {
            "text": "写到一半",
            "reasoning": "想一下",
            "process": [{"id": "p", "status": "running"}],
            "status_text": "在翻书",
            "elapsed_ms": 1200,
        },
    )
    projections = default_registry().snapshot(session)
    assert projections["activeTurn"]["text"] == "写到一半"
    assert projections["activeTurn"]["process"][0]["status"] == "running"

    session.append_surface(
        "assistant/message",
        {"content": "写到一半", "status": "cancelled", "interrupted": True},
    )
    session.append("turn/end", {"turn": 0, "reason": {"kind": "aborted"}})
    projections = default_registry().snapshot(session)
    assert projections["activeTurn"] is None
    assert projections["latestTurn"]["status"] == "cancelled"
    assert projections["sessionList"]["status"] == "cancelled"
    assert projections["sessionList"]["active_turn_id"] == ""
    assert projections["pendingAsk"] is None


def test_append_requires_surface_op() -> None:
    session = make_session()
    with pytest.raises(ValueError):
        session.append("user/message", {"content": "hello"})
    with pytest.raises(TypeError):
        session.append("turn/start", {"turn": 0, "bad": {1, 2}})


def test_compaction_replaces_surface_and_keeps_log() -> None:
    session = make_session()
    session.append_surface("user/message", {"content": "旧问题"})
    session.append_surface("assistant/message", {"content": "旧回答"})
    before = session.seq
    session.compact(summary="之前聊过郭靖的师父。", start_seq=0, end_seq=1)
    messages = derive_messages(session.events)
    assert [item["content"] for item in messages] == ["之前聊过郭靖的师父。"]
    assert session.seq == before + 1
    assert len([event for event in session.events if event.type == "assistant/message"]) == 1
    assert session.events[-1].surface_op == "replace"


def test_jsonl_roundtrip_and_interrupted_repair(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    session = JsonlSessionStore.create(
        path,
        SessionHeader(id="s1", created_at=123, book_id="b1"),
    )
    session.append("turn/start", {"turn": 0, "turn_id": "t1", "question": "q"})
    session.append_surface("user/message", {"content": "q"})
    session.append_surface(
        "assistant/message",
        {
            "content": "partial",
            "status": "ok",
            "tool_calls": [{"id": "call-1", "name": "read_chapter"}],
        },
    )
    JsonlSessionStore(path).flush()

    restored = load_session(path)
    assert restored.header.id == "s1"
    assert restored.events[-1].type == "turn/end"
    assert restored.events[-1].data["reason"]["kind"] == "interrupted"
    assert any(
        event.type == "tool/result"
        and event.data["error"]["code"] == "TOOL_OUTCOME_UNKNOWN"
        for event in restored.events
    )
    messages = derive_messages(restored.events)
    assert any(item["role"] == "assistant" and item["content"] == "partial" for item in messages)
    assert messages[-1]["role"] == "tool"
    assert messages[-1]["is_error"] is True


def test_torn_tail_is_truncated_on_open(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    session = JsonlSessionStore.create(
        path,
        SessionHeader(id="s2", created_at=1),
    )
    session.append("turn/start", {"turn": 0, "turn_id": "t1", "question": "q"})
    session.append_surface("user/message", {"content": "q"})
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"seq": 2, "type": "turn/end"')

    restored = load_session(path)
    assert restored.seq == 3
    assert restored.events[-1].type == "turn/end"
    assert restored.events[-1].data["reason"]["kind"] == "interrupted"
    # The torn line is gone, so a later reopen sees the repaired prefix.
    again = load_session(path)
    assert again.seq == 3


def test_legacy_import_preserves_final_turn_and_open_turn(tmp_path: Path) -> None:
    legacy = tmp_path / "old.jsonl"
    records = [
        {
            "type": "turn",
            "turn_id": "t1",
            "question": "黄蓉是谁？",
            "answer": "黄药师的女儿。",
            "status": "ok",
            "elapsed_ms": 1200,
            "citations": [{"kind": "quoted", "chapter": 7}],
            "ts": "2026-12-10T00:00:00+00:00",
        },
        {
            "type": "turn_start",
            "turn_id": "t2",
            "question": "郭靖呢？",
            "ts": "2026-12-10T00:01:00+00:00",
        },
        {
            "type": "turn_snapshot",
            "turn_id": "t2",
            "text": "他还在",
            "ts": "2026-12-10T00:01:10+00:00",
        },
    ]
    legacy.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in records) + "\n",
        encoding="utf-8",
    )
    destination = tmp_path / "new.jsonl"
    session = import_legacy_session(legacy, destination, book_id="b1")

    messages = derive_messages(session.events)
    assert [item["content"] for item in messages] == [
        "黄蓉是谁？",
        "黄药师的女儿。",
        "郭靖呢？",
        "他还在",
    ]
    assert session.events[-1].data["reason"]["kind"] == "interrupted"
    assert session.header.book_id == "b1"
    restored = load_session(destination)
    assert restored.seq == session.seq


def test_import_legacy_turns_without_turn_ids(tmp_path: Path) -> None:
    legacy = tmp_path / "old.jsonl"
    records = [
        {
            "type": "turn",
            "question": "q1",
            "answer": "a1",
            "status": "ok",
            "ts": "2026-12-09T10:00:00+00:00",
        },
        {
            "type": "turn",
            "question": "q2",
            "answer": "a2",
            "status": "ok",
            "ts": "2026-12-09T10:01:00+00:00",
        },
    ]
    legacy.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in records) + "\n",
        encoding="utf-8",
    )
    session = import_legacy_session(
        legacy,
        tmp_path / "new.jsonl",
        session_id="old",
    )
    messages = derive_messages(session.events)
    assert [item["content"] for item in messages] == ["q1", "a1", "q2", "a2"]
    turn_ids = [
        event.data["turn_id"]
        for event in session.events
        if event.type == "turn/start"
    ]
    assert turn_ids == ["legacy-0", "legacy-1"]
