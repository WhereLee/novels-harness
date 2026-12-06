from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from .agent import QuestionResult
from .runner import _new_agent
from .session import SessionStore
from .state import CHAT_TODOS, DEFAULT_GOAL, chat_state


class ChatSession:
    """One process-local chat loop backed by a resumable SessionStore."""

    def __init__(
        self,
        store: SessionStore,
        agent: Any,
        *,
        verify: bool = False,
        claim_check: bool = False,
        book_title: str = "",
    ):
        self.store = store
        self.agent = agent
        self.verify = verify
        self.claim_check = claim_check
        self.book_title = book_title
        self.turns = store.turns()
        self.history = store.messages()
        self.last_state = store.last_state()
        self.turn = len(self.turns) + 1
        self.topic = str(self.last_state.get("topic") or "自由聊天")
        default_goal = (
            f"和用户聊《{book_title}》，形成有依据、有立场的判断，不强行说服。"
            if book_title
            else DEFAULT_GOAL
        )
        self.goal = str(self.last_state.get("goal") or default_goal)
        self.last_answer = self._last_answer()
        self.last_tools = self._last_tools()

    def _last_answer(self) -> str:
        for turn in reversed(self.turns):
            answer = str(turn.get("answer", "")).strip()
            if answer:
                return answer
        return ""

    def _last_tools(self) -> list[str]:
        if not self.turns:
            return []
        trace = self.turns[-1].get("tool_trace", [])
        return [
            str(item.get("tool"))
            for item in trace
            if isinstance(item, dict)
        ]

    def ask(self, text: str) -> QuestionResult:
        state = chat_state(
            topic=self.topic,
            turn=self.turn,
            user_text=text,
            last_answer=self.last_answer,
            last_tools=self.last_tools,
            goal=self.goal,
            book_title=self.book_title,
        )
        result = self.agent.run_question(
            text,
            history=self.history,
            state=state,
            max_tool_calls=8,
            thinking="disabled",
            verify=self.verify,
            claim_check=self.claim_check,
        )
        self.store.append(result, state=state)
        self.history = result.history or [
            *self.history,
            {"role": "user", "content": text},
            *(
                [{"role": "assistant", "content": result.answer}]
                if result.answer
                else []
            ),
        ]
        self.turns = self.store.turns()
        self.turn += 1
        self.last_state = state
        self.last_tools = [
            str(item.get("tool"))
            for item in result.tool_trace
            if isinstance(item, dict)
        ]
        if result.answer:
            self.last_answer = result.answer
        return result

    def preview(self) -> dict[str, Any]:
        return {
            "topic": self.topic,
            "turn": self.turn,
            "goal": self.goal,
            "todos": list(CHAT_TODOS),
            "last_tools": self.last_tools,
        }


def run_chat(
    *,
    session_path: Path,
    model: str = "mimo-flash",
    verify: bool = False,
    claim_check: bool = False,
    book_title: str = "",
    agent: Any | None = None,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> ChatSession:
    store = SessionStore(session_path)
    turns = store.turns()
    if turns:
        output_fn(f"[resume] {len(turns)} turns · {session_path}")
    else:
        output_fn(f"[new] {session_path}")
    if agent is None:
        agent = _new_agent(model)
    chat = ChatSession(
        store,
        agent,
        verify=verify,
        claim_check=claim_check,
        book_title=book_title,
    )

    while True:
        try:
            text = input_fn("你> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text in ("/exit", "/quit"):
            break
        if text == "/state":
            output_fn(json.dumps(chat.preview(), ensure_ascii=False, indent=2))
            continue

        result = chat.ask(text)
        output_fn(f"\n书友> {result.answer}\n")
        output_fn(
            f"[{result.elapsed_ms / 1000:.1f}s · "
            f"tools={result.usage.get('tool_calls', 0)} · "
            f"status={result.status}]"
        )

    output_fn(f"[saved] {session_path}")
    return chat
