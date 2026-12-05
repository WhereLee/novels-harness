from __future__ import annotations

from bookfriend.agent import QuestionResult
from bookfriend.dialogue import _state


def test_dialogue_state_contains_position_and_stance() -> None:
    previous = QuestionResult(
        question="评价一下黄药师。",
        answer="他是个有情的暴君。",
        status="ok",
        elapsed_ms=1000,
        usage={},
        tool_trace=[{"tool": "book_memory"}],
    )
    state = _state("黄药师", 2, "他根本不配当师父。", previous)
    assert state["topic"] == "黄药师"
    assert state["turn"] == 2
    assert state["user_position"] == "他根本不配当师父。"
    assert "有情的暴君" in state["ai_last_stance"]
    assert state["last_tools"] == ["book_memory"]
    assert "黄药师" in state["goal"]
    assert state["todos"]
