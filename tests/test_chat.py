from __future__ import annotations

from pathlib import Path
from typing import Any

from bookfriend.agent import QuestionResult
from bookfriend.chat import ChatSession, run_chat
from bookfriend.session import SessionStore


class FakeAgent:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def run_question(
        self,
        question: str,
        *,
        history: list[dict[str, Any]] | None = None,
        state: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> QuestionResult:
        self.calls.append(
            {
                "question": question,
                "history": list(history or []),
                "state": state,
                **kwargs,
            }
        )
        answer = f"答：{question}"
        return QuestionResult(
            question=question,
            answer=answer,
            status="ok",
            elapsed_ms=10,
            usage={
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "reasoning_tokens": 0,
                "llm_calls": 1,
                "tool_calls": 1,
                "web_calls": 0,
            },
            tool_trace=[{"tool": "book_memory", "args": {}}],
            trace=[{"event": "question_end"}],
            history=[
                *(history or []),
                {"role": "user", "content": question},
                {"role": "assistant", "content": answer},
            ],
        )


def test_chat_session_persists_and_resumes(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    agent = FakeAgent()
    chat = ChatSession(SessionStore(path), agent)

    first = chat.ask("黄药师怎么样？")

    assert first.answer == "答：黄药师怎么样？"
    assert chat.turn == 2
    assert "max_tool_calls" not in agent.calls[0]
    assert "thinking" not in agent.calls[0]
    assert agent.calls[0]["claim_check"] is False
    assert agent.calls[0]["state"]["turn"] == 1
    assert len(SessionStore(path).turns()) == 1

    resumed = ChatSession(SessionStore(path), agent)
    assert resumed.turn == 2
    assert resumed.history == [
        {"role": "user", "content": "黄药师怎么样？"},
        {"role": "assistant", "content": "答：黄药师怎么样？"},
    ]
    assert resumed.last_answer == "答：黄药师怎么样？"

    resumed.ask("那他配当师父吗？")

    assert "max_tool_calls" not in agent.calls[-1]
    assert agent.calls[-1]["history"][-1]["content"] == "答：黄药师怎么样？"
    assert "答：黄药师怎么样？" in agent.calls[-1]["state"]["ai_last_stance"]
    assert SessionStore(path).last_state()["turn"] == 2
    assert [m["role"] for m in SessionStore(path).messages()] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]


def test_chat_passes_claim_check_flag(tmp_path: Path) -> None:
    agent = FakeAgent()
    chat = ChatSession(
        SessionStore(tmp_path / "session.jsonl"),
        agent,
        claim_check=True,
    )

    chat.ask("黄药师怎么样？")

    assert agent.calls[0]["claim_check"] is True


def test_run_chat_reads_until_exit_and_handles_state(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    inputs = iter(["黄药师怎么样？", "/state", "/exit"])
    lines: list[str] = []

    chat = run_chat(
        session_path=path,
        agent=FakeAgent(),
        input_fn=lambda _: next(inputs),
        output_fn=lines.append,
    )

    assert len(chat.store.turns()) == 1
    assert any("[new]" in line for line in lines)
    assert any("书友> 答：黄药师怎么样？" in line for line in lines)
    assert any('"turn": 2' in line for line in lines)
    assert any("[saved]" in line for line in lines)


def test_run_chat_announces_resume(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    agent = FakeAgent()
    first_inputs = iter(["黄药师怎么样？", "/exit"])
    run_chat(
        session_path=path,
        agent=agent,
        input_fn=lambda _: next(first_inputs),
        output_fn=lambda _: None,
    )
    lines: list[str] = []
    second_inputs = iter(["/exit"])

    run_chat(
        session_path=path,
        agent=agent,
        input_fn=lambda _: next(second_inputs),
        output_fn=lines.append,
    )

    assert any("[resume] 1 turns" in line for line in lines)
