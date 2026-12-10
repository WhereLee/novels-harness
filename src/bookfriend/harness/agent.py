"""Turn/step agent loop for the Phase 2 harness slice."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from .llm import GenerateRequest, LlmRuntime
from .session import Session
from .tools import ToolCall, ToolPipeline, ToolRegistry


@dataclass
class InboxMessage:
    content: str
    source: dict[str, Any] = field(default_factory=lambda: {"kind": "user"})


class Inbox:
    """Two durable-bound queues, in-memory until the projection phase.

    ``next_turn`` starts a new turn; ``next_step`` is consumed at the next
    step boundary of the current turn. This mirrors the DSH inbox split even
    though persistence arrives later.
    """

    def __init__(self) -> None:
        self.next_turn: list[InboxMessage] = []
        self.next_step: list[InboxMessage] = []

    def followup(self, text: str) -> None:
        self.next_turn.append(InboxMessage(text))

    def steer(self, text: str) -> None:
        self.next_step.append(InboxMessage(text))

    def has_pending(self) -> bool:
        return bool(self.next_turn or self.next_step)

    def claim_turn(self) -> list[InboxMessage]:
        claimed = list(self.next_step)
        self.next_step.clear()
        if self.next_turn:
            claimed.append(self.next_turn.pop(0))
        return claimed

    def claim_step(self) -> list[InboxMessage]:
        claimed = list(self.next_step)
        self.next_step.clear()
        return claimed


class _ToolContext:
    def __init__(self, loop: "AgentLoop"):
        self.loop = loop

    @property
    def cancelled(self) -> bool:
        return self.loop.cancelled()


class AgentLoop:
    """Drive turns and steps over one Session.

    The loop is intentionally synchronous in Phase 2. The LLM adapter may
    stream; tool execution is serial until the batch scheduler is ported.
    """

    def __init__(
        self,
        session: Session,
        llm: LlmRuntime,
        tools: ToolRegistry,
        *,
        system_prompt: str = "",
        max_steps: int = 8,
        cancel_event: threading.Event | None = None,
        on_delta: Callable[[str], None] | None = None,
    ):
        self.session = session
        self.llm = llm
        self.tools = tools
        self.pipeline = ToolPipeline(tools)
        self.system_prompt = system_prompt
        self.max_steps = max_steps
        self.cancel_event = cancel_event or threading.Event()
        self.on_delta = on_delta
        self.inbox = Inbox()
        self._tool_context = _ToolContext(self)
        self._system_written = any(
            event.type == "system/message" for event in session.events
        )

    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def followup(self, text: str) -> None:
        self.inbox.followup(text)

    def steer(self, text: str) -> None:
        self.inbox.steer(text)

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        while self.inbox.has_pending():
            if self.cancelled():
                return
            self._run_turn()

    def _turn_number(self) -> int:
        return sum(1 for event in self.session.events if event.type == "turn/start")

    def _run_turn(self) -> None:
        claimed = self.inbox.claim_turn()
        if not claimed:
            return
        turn = self._turn_number()
        turn_id = uuid.uuid4().hex
        self.session.append(
            "turn/start",
            {"turn": turn, "turn_id": turn_id},
        )
        if self.system_prompt and not self._system_written:
            self.session.append_surface(
                "system/message",
                {
                    "content": self.system_prompt,
                    "source": {"kind": "system-prompt", "name": "harness"},
                },
            )
            self._system_written = True
        for message in claimed:
            self.session.append_surface(
                "user/message",
                {"content": message.content, "source": message.source},
            )

        final_reason: dict[str, Any] = {"kind": "completed"}
        try:
            for step in range(1, self.max_steps + 1):
                if self.cancelled():
                    final_reason = {
                        "kind": "aborted",
                        "reason": {"kind": "user"},
                    }
                    break
                self.session.append("step/start", {"turn": turn, "step": step})
                text_parts: list[str] = []
                tool_calls: list[ToolCall] = []
                usage: dict[str, Any] = {}
                failed = False

                request = GenerateRequest(
                    messages=_project_messages(self.session.derive_messages()),
                    tools=self.tools.schemas(),
                    system=self.system_prompt,
                    cancel_check=self.cancelled,
                )
                for chunk in self.llm.stream(request):
                    if chunk.type == "text":
                        text_parts.append(chunk.text)
                        if self.on_delta is not None:
                            self.on_delta(chunk.text)
                    elif chunk.type == "tool_call" and chunk.tool_call is not None:
                        tool_calls.append(chunk.tool_call)
                    elif chunk.type == "usage" and chunk.usage is not None:
                        usage = dict(chunk.usage)
                    elif chunk.type == "error":
                        failed = True
                        final_reason = {
                            "kind": "error",
                            "error": {
                                "message": chunk.error or "model error",
                                "code": "UNKNOWN",
                            },
                        }
                        break
                    elif chunk.type == "finish":
                        if chunk.finish_reason == "max-tokens":
                            final_reason = {"kind": "max-tokens"}
                text = "".join(text_parts)

                if failed:
                    self.session.append(
                        "assistant/attempt",
                        {"content": text, "error": final_reason.get("error")},
                    )
                    self.session.append("step/end", {"turn": turn, "step": step})
                    break

                assistant_data: dict[str, Any] = {
                    "content": text,
                    "status": "ok",
                    "turn_id": turn_id,
                    "step": step,
                }
                if tool_calls:
                    assistant_data["tool_calls"] = [
                        {"id": call.id, "name": call.name, "arguments": call.arguments}
                        for call in tool_calls
                    ]
                if usage:
                    assistant_data["usage"] = usage
                self.session.append_surface("assistant/message", assistant_data)

                if tool_calls:
                    for call in tool_calls:
                        if self.cancelled():
                            break
                        self.session.append(
                            "tool/call",
                            {
                                "turn": turn,
                                "step": step,
                                "call_id": call.id,
                                "name": call.name,
                                "arguments": call.arguments,
                            },
                        )
                        result = self.pipeline.run(call, self._tool_context)
                        self.session.append_surface(
                            "tool/result",
                            result.to_event_data(),
                        )

                self.session.append("step/end", {"turn": turn, "step": step})
                if self.cancelled():
                    final_reason = {
                        "kind": "aborted",
                        "reason": {"kind": "user"},
                    }
                    break
                if not tool_calls and not self.inbox.next_step:
                    break
            else:
                final_reason = {
                    "kind": "error",
                    "error": {
                        "message": f"step limit {self.max_steps} reached",
                        "code": "STEP_LIMIT",
                    },
                }
        except Exception as exc:  # noqa: BLE001 - loop failures are model-visible
            final_reason = {
                "kind": "error",
                "error": {
                    "message": f"{type(exc).__name__}: {exc}",
                    "code": "UNKNOWN",
                },
            }
            self.session.append(
                "assistant/attempt",
                {
                    "content": "",
                    "error": final_reason["error"],
                    "turn_id": turn_id,
                },
            )
        finally:
            self.session.append("turn/end", {"turn": turn, "reason": final_reason})


def _project_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    allowed = {"role", "content", "tool_calls", "tool_call_id", "is_error"}
    return [
        {key: value for key, value in message.items() if key in allowed}
        for message in messages
    ]


__all__ = ["AgentLoop", "Inbox", "InboxMessage"]
