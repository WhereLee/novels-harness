from __future__ import annotations

from bookfriend.challenges import CHALLENGES, _state


def test_challenges_have_four_cases() -> None:
    assert {item["id"] for item in CHALLENGES} == {
        "user-right",
        "ai-right",
        "partial",
        "ambiguous",
    }


def test_challenge_state_has_prior_stance() -> None:
    state = _state(CHALLENGES[0])
    assert state["turn"] == 2
    assert state["ai_last_stance"] == CHALLENGES[0]["history"][-1]["content"]
    assert "不要用" in state["turn_rule"]
    assert "核对" in state["goal"]
    assert state["todos"]
