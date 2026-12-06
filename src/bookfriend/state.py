from __future__ import annotations

from typing import Any

DEFAULT_GOAL = "和用户聊这本书，形成有依据、有立场的判断，不强行说服。"

CHAT_TODOS = [
    "判断这句话在事实层还是价值层",
    "需要时回原文核对",
    "给出判断或追问",
]


def chat_state(
    *,
    topic: str,
    turn: int,
    user_text: str,
    last_answer: str,
    last_tools: list[str],
    goal: str,
    book_title: str = "",
) -> dict[str, Any]:
    return {
        "topic": topic,
        "turn": turn,
        "user_position": user_text,
        "ai_last_stance": last_answer[:1500],
        "last_tools": last_tools[-8:],
        "goal": goal
        or (
            f"和用户聊《{book_title}》，形成有依据、有立场的判断，不强行说服。"
            if book_title
            else DEFAULT_GOAL
        ),
        "todos": list(CHAT_TODOS),
        "turn_rule": (
            "第一轮：最多 3 段；一个判断 + 一个场景 + 一个钩子；工具最多 3 次。"
            if turn == 1
            else "追问：每轮只推进一个点；先接住用户的新证据，再决定改不改。"
        ),
        "note": "保持立场；只在证据或论证真的改变时修改。",
    }
