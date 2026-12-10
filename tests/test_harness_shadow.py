from __future__ import annotations

from pathlib import Path

from bookfriend.agent import QuestionResult
from bookfriend.harness.shadow import ShadowTurn, diff_legacy_messages, shadow_path
from bookfriend.harness.store import load_session


def make_result(answer: str = "答案") -> QuestionResult:
    return QuestionResult(
        question="问题",
        answer=answer,
        status="ok",
        elapsed_ms=1200,
        usage={"prompt_tokens": 10},
        citations=[{"kind": "quoted", "chapter": 7}],
    )


def test_shadow_turn_writes_parallel_session(tmp_path: Path) -> None:
    path = shadow_path(tmp_path, "s1")
    shadow = ShadowTurn(
        path,
        session_id="s1",
        book_id="b1",
        title="新对话",
        turn_id="turn-1",
        question="问题",
    )
    shadow.finish(make_result())

    session = load_session(path)
    assert session.header.book_id == "b1"
    assert [event.type for event in session.events] == [
        "turn/start",
        "user/message",
        "assistant/message",
        "turn/end",
    ]
    assert session.derive_messages()[-1]["content"] == "答案"
    assert session.events[-1].data["reason"]["kind"] == "completed"


def test_shadow_finish_is_idempotent_and_handles_error(tmp_path: Path) -> None:
    path = shadow_path(tmp_path, "s2")
    shadow = ShadowTurn(
        path,
        session_id="s2",
        book_id="b1",
        title="",
        turn_id="turn-2",
        question="q",
    )
    result = make_result("")
    result.status = "error"
    result.error = "boom"
    shadow.finish(result)
    shadow.finish(result)

    session = load_session(path)
    assert session.events[-1].data["reason"]["kind"] == "error"
    assert len([event for event in session.events if event.type == "turn/end"]) == 1


def test_diff_legacy_messages_detects_match_and_mismatch(tmp_path: Path) -> None:
    path = shadow_path(tmp_path, "s3")
    shadow = ShadowTurn(
        path,
        session_id="s3",
        book_id="b1",
        title="",
        turn_id="turn-3",
        question="q",
    )
    shadow.finish(make_result("a"))
    session = load_session(path)

    assert diff_legacy_messages(
        [
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": "a"},
        ],
        session,
    )["ok"] is True

    mismatch = diff_legacy_messages(
        [
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": "different"},
        ],
        session,
    )
    assert mismatch["ok"] is False
    assert "content differs" in mismatch["mismatches"][0]
