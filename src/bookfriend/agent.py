from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from novel_harness.book import Book
from novel_harness.config import PROJECT_ROOT, ModelSpec, ProviderConfig
from novel_harness.llm import ChatClient

from .memory import BookMemory
from .prompts import SYSTEM_PROMPT
from .tools import BOOK_TOOL_SCHEMAS, BookTools, WebSearcher, parse_tool_arguments
from .usage import Usage
from .verify import AnswerVerifier

_REFUSAL_MARKERS = (
    "high risk",
    "request was rejected",
    "considered high risk",
    "无法提供",
    "不能提供",
    "cannot assist",
    "can't assist",
)


def _is_refusal(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _REFUSAL_MARKERS)


@dataclass
class QuestionResult:
    question: str
    answer: str
    status: str
    elapsed_ms: int
    usage: dict[str, int]
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""


class BookFriendAgent:
    def __init__(
        self,
        book: Book,
        provider: ProviderConfig,
        model: ModelSpec,
        *,
        max_steps: int = 25,
        max_tool_calls: int = 15,
        time_budget_s: float = 240.0,
        max_tokens: int = 16384,
        temperature: float = 0.5,
    ):
        self.book = book
        self.provider = provider
        self.model = model
        self.client = ChatClient(provider, model)
        self.max_steps = max_steps
        self.max_tool_calls = max_tool_calls
        self.time_budget_s = time_budget_s
        self.max_tokens = max_tokens
        self.temperature = temperature

    def run_question(
        self,
        question: str,
        history: list[dict[str, Any]] | None = None,
        state: dict[str, Any] | None = None,
        *,
        max_tool_calls: int | None = None,
        thinking: str | None = None,
        verify: bool = False,
    ) -> QuestionResult:
        started = time.monotonic()
        usage = Usage()
        tool_limit = max_tool_calls or self.max_tool_calls
        extra_body = (
            {"thinking": {"type": thinking}}
            if thinking in ("enabled", "disabled")
            else None
        )
        web = WebSearcher(self.provider, self.model, usage)
        memory = BookMemory(PROJECT_ROOT / "data" / "book_memory")
        tools = BookTools(self.book, web, usage, memory=memory)
        user_content = question
        if state:
            user_content += (
                "\n\n[内部对话账本，只用于保持立场，不要复述]\n"
                + json.dumps(state, ensure_ascii=False, indent=2)
            )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *(history or []),
            {"role": "user", "content": user_content},
        ]
        trace: list[dict[str, Any]] = []

        def log(**fields: Any) -> None:
            trace.append(
                {
                    "ts_ms": int((time.monotonic() - started) * 1000),
                    **fields,
                }
            )

        log(
            event="question_start",
            context_chars=self._context_chars(messages),
            tool_limit=tool_limit,
            thinking=thinking or "default",
        )
        last_content = ""
        force_next = False
        refusal_retries = 0

        for step in range(1, self.max_steps + 1):
            elapsed = time.monotonic() - started
            if elapsed >= self.time_budget_s:
                force_next = True

            if force_next:
                if last_content:
                    answer = last_content
                    refused = _is_refusal(answer)
                    return self._finalize(
                        question,
                        answer,
                        "refused" if refused else "ok",
                        started,
                        usage,
                        trace,
                        tools,
                        verify,
                        "模型触发内容过滤" if refused else "",
                    )
                log(
                    event="llm_start",
                    step=step,
                    forced=True,
                    context_chars=self._context_chars(messages),
                )
                llm_started = time.monotonic()
                response = self.client.chat(
                    messages,
                    tools=None,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                    extra_body=extra_body,
                )
                log(
                    event="llm_end",
                    step=step,
                    forced=True,
                    elapsed_ms=int((time.monotonic() - llm_started) * 1000),
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                    reasoning_tokens=response.reasoning_tokens,
                    finish_reason=response.finish_reason,
                )
                usage.add(response)
                answer = response.content.strip()
                refused = _is_refusal(answer)
                return self._finalize(
                    question,
                    answer,
                    "refused" if refused else ("ok" if answer else "failed"),
                    started,
                    usage,
                    trace,
                    tools,
                    verify,
                    "模型触发内容过滤"
                    if refused
                    else ("" if answer else "模型没有给出最终回答"),
                )

            log(
                event="llm_start",
                step=step,
                forced=False,
                context_chars=self._context_chars(messages),
            )
            llm_started = time.monotonic()
            response = self.client.chat(
                messages,
                tools=BOOK_TOOL_SCHEMAS,
                tool_choice="auto",
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                extra_body=extra_body,
            )
            log(
                event="llm_end",
                step=step,
                forced=False,
                elapsed_ms=int((time.monotonic() - llm_started) * 1000),
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                reasoning_tokens=response.reasoning_tokens,
                finish_reason=response.finish_reason,
                tool_calls=[call.name for call in response.tool_calls],
            )
            usage.add(response)

            if response.content.strip():
                last_content = response.content.strip()

            if not response.tool_calls:
                if response.content.strip():
                    if _is_refusal(response.content) and refusal_retries < 1:
                        refusal_retries += 1
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "请用文学评论的方式回答：只写服饰、神态、语言、"
                                    "气质和叙事手法，避免未成年角色的身体/亲密细节。"
                                ),
                            }
                        )
                        last_content = ""
                        continue
                    return self._finalize(
                        question,
                        response.content.strip(),
                        "ok" if not _is_refusal(response.content) else "refused",
                        started,
                        usage,
                        trace,
                        tools,
                        verify,
                        "" if not _is_refusal(response.content) else "模型触发内容过滤",
                    )
                messages.append(
                    {
                        "role": "user",
                        "content": "请继续；如果信息够了，直接回答。",
                    }
                )
                continue

            messages.append(
                {
                    "role": "assistant",
                    "content": response.content or "",
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": call.arguments,
                            },
                        }
                        for call in response.tool_calls
                    ],
                }
            )

            for call in response.tool_calls:
                args = parse_tool_arguments(call.arguments)
                usage.tool_calls += 1
                log(event="tool_start", step=step, tool=call.name, args=args)
                tool_started = time.monotonic()
                observation = tools.execute(call.name, args)
                tool_elapsed = int((time.monotonic() - tool_started) * 1000)
                log(
                    event="tool_end",
                    step=step,
                    tool=call.name,
                    elapsed_ms=tool_elapsed,
                    observation_chars=len(
                        json.dumps(observation, ensure_ascii=False)
                    ),
                    error=observation.get("error") if isinstance(observation, dict) else None,
                )
                trace.append(
                    {
                        "tool": call.name,
                        "args": args,
                        "observation": self._summary(observation),
                    }
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": call.name,
                        "content": json.dumps(observation, ensure_ascii=False),
                    }
                )

            self._compact_tool_messages(messages)

            if usage.tool_calls >= tool_limit:
                force_next = True
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "工具调用已经够多了。请基于现有证据直接回答，"
                            "不要再调用工具；不确定的地方就说不确定。"
                        ),
                    }
                )
            if time.monotonic() - started >= self.time_budget_s:
                force_next = True

        if last_content:
            return self._finalize(
                question,
                last_content,
                "ok",
                started,
                usage,
                trace,
                tools,
                verify,
            )
        return self._finalize(
            question,
            "",
            "failed",
            started,
            usage,
            trace,
            tools,
            verify,
            "超过最大步数或时间预算，模型没有给出回答",
        )

    @staticmethod
    def _summary(observation: Any) -> Any:
        if not isinstance(observation, dict):
            return observation
        out = dict(observation)
        if isinstance(out.get("text"), str):
            text = out["text"]
            out["text"] = text[:500] + ("..." if len(text) > 500 else "")
        if isinstance(out.get("hits"), list):
            out["hits"] = out["hits"][:5]
        if isinstance(out.get("brief"), str):
            brief = out["brief"]
            out["brief"] = brief[:500] + ("..." if len(brief) > 500 else "")
        return out

    @staticmethod
    def _compact_tool_messages(
        messages: list[dict[str, Any]], keep_last: int = 6
    ) -> None:
        indices = [
            index
            for index, message in enumerate(messages)
            if message.get("role") == "tool"
        ]
        for index in indices[:-keep_last]:
            content = messages[index].get("content")
            if not isinstance(content, str) or len(content) <= 1200:
                continue
            try:
                observation = json.loads(content)
            except json.JSONDecodeError:
                messages[index]["content"] = content[:1200] + "...[旧观察已压缩]"
                continue
            if not isinstance(observation, dict):
                continue
            name = messages[index].get("name")
            if name == "read_chapter" and isinstance(observation.get("text"), str):
                observation["text"] = (
                    observation["text"][:1200] + "...[旧观察已压缩]"
                )
                observation["compacted"] = True
            elif name == "search_text" and isinstance(observation.get("hits"), list):
                observation["hits"] = observation["hits"][:5]
                observation["compacted"] = True
            elif name == "web_search" and isinstance(observation.get("brief"), str):
                observation["brief"] = (
                    observation["brief"][:1200] + "...[旧观察已压缩]"
                )
                observation["compacted"] = True
            else:
                continue
            messages[index]["content"] = json.dumps(
                observation, ensure_ascii=False
            )

    def _finalize(
        self,
        question: str,
        answer: str,
        status: str,
        started: float,
        usage: Usage,
        trace: list[dict[str, Any]],
        tools: BookTools,
        verify: bool,
        error: str = "",
    ) -> QuestionResult:
        if verify and answer and not _is_refusal(answer):
            trace.append(
                {
                    "ts_ms": int((time.monotonic() - started) * 1000),
                    "event": "verify_start",
                }
            )
            verifier = AnswerVerifier(self.client, tools, usage)
            verification = verifier.verify(question, answer)
            corrected = str(verification.get("corrected_answer", "")).strip()
            trace.append(
                {
                    "ts_ms": int((time.monotonic() - started) * 1000),
                    "event": "verify_end",
                    "issues": verification.get("issues", []),
                    "corrected": bool(corrected and corrected != answer),
                    "error": verification.get("error", ""),
                }
            )
            if corrected and not _is_refusal(corrected):
                answer = corrected
        return self._result(question, answer, status, started, usage, trace, error)

    @staticmethod
    def _context_chars(messages: list[dict[str, Any]]) -> int:
        total = 0
        for message in messages:
            content = message.get("content")
            if isinstance(content, str):
                total += len(content)
            elif content is not None:
                total += len(json.dumps(content, ensure_ascii=False))
            if message.get("tool_calls"):
                total += len(
                    json.dumps(message["tool_calls"], ensure_ascii=False)
                )
        return total

    @staticmethod
    def _result(
        question: str,
        answer: str,
        status: str,
        started: float,
        usage: Usage,
        trace: list[dict[str, Any]],
        error: str = "",
    ) -> QuestionResult:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        trace.append(
            {
                "ts_ms": elapsed_ms,
                "event": "question_end",
                "status": status,
                "elapsed_ms": elapsed_ms,
                "usage": usage.as_dict(),
                "error": error,
            }
        )
        tool_trace = [
            item
            for item in trace
            if "tool" in item and "event" not in item
        ]
        return QuestionResult(
            question=question,
            answer=answer,
            status=status,
            elapsed_ms=elapsed_ms,
            usage=usage.as_dict(),
            tool_trace=tool_trace,
            trace=trace,
            error=error,
        )
