from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from novel_harness.llm import ChatClient

from .claims import ClaimChecker
from .memory import BookMemory
from .profile import BookProfile
from .prompts import build_research_prompt, build_system_prompt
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

_QUOTE_RE = re.compile(r"[“\"「]([^”\"」\n]{12,})[”\"」]")
_CITATION_CHECK_RE = re.compile(r"[“\"「]([^”\"」\n]{2,})[”\"」]")

_QUOTE_MARKS = str.maketrans("", "", "“”‘’\"'「」『』")

_SYCOPHANTIC_OPENER_RE = re.compile(
    r"^\s*(?:\*\*)?(?:你说得对|你说得没错|我上一轮说得不够)"
    r"(?:\*\*)?\s*(?:[，,：:。.\-—]+\s*|\s+)"
)

_BOOK_CUES = (
    "原文",
    "原话",
    "书中",
    "书里",
    "作者",
    "写道",
    "写着",
    "写到",
    "那句",
    "一句",
    "原句",
    "台词",
    "看出",
    "指出",
    "提到",
    "说过",
    "讲过",
    "道：",
    "说：",
)

_SPEECH_CUES = ("他说", "她说", "说道", "说")

_CITATION_CUES = (*_BOOK_CUES, *_SPEECH_CUES)


def _is_refusal(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _REFUSAL_MARKERS)


_SUMMARY_PROMPT = """你是书友 Agent 的对话压缩器。把下面的旧对话压缩成一段供同一个 Agent 继续对话的摘要。

必须保留：
- 用户在谈的书、人物、问题；
- 用户明确的事实主张、解释、价值判断；
- AI 已经给出的立场、承诺和不确定处；
- 已核对的关键原文事实（章节、人物、事件）；
- 尚未解决的分歧和下一步要接的点。

规则：
- 只根据对话内容，不添加新事实，不评价，不客套。
- 区分“原文事实”和“AI 判断”。
- 用中文写 300～600 字；宁可具体，不要空泛。
- 不要复述原文长段，只留结论和可回查的线索。
"""


@dataclass
class QuestionResult:
    question: str
    answer: str
    status: str
    elapsed_ms: int
    usage: dict[str, int]
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    ask: dict[str, Any] | None = None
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
        compact_at_chars: int = 96_000,
        compact_keep_last: int = 12,
        book_title: str | None = None,
        profile: BookProfile | None = None,
        memory_root: Path | None = None,
        profile_update: Callable[[str, str, str], dict[str, Any]] | None = None,
        mode: str = "chat",
        depth: int = 0,
        max_depth: int = 1,
    ):
        self.book = book
        self.book_title = book_title or getattr(book, "title", None) or book.name
        self.profile = profile
        self.memory_root = memory_root
        self.profile_update = profile_update
        self.memory = BookMemory(memory_root) if memory_root else None
        self.mode = mode
        self.depth = depth
        self.max_depth = max_depth
        self.tool_schemas = [
            schema
            for schema in BOOK_TOOL_SCHEMAS
            if schema.get("function", {}).get("name") != "research"
            or depth < max_depth
        ]
        if mode == "research":
            allowed = {
                "list_chapters",
                "search_text",
                "read_chapter",
                "stats",
                "book_memory",
            }
            self.tool_schemas = [
                schema
                for schema in self.tool_schemas
                if schema.get("function", {}).get("name") in allowed
            ]
        self.provider = provider
        self.model = model
        self.client = ChatClient(provider, model)
        self.max_steps = max_steps
        self.max_tool_calls = max_tool_calls
        self.time_budget_s = time_budget_s
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.compact_at_chars = compact_at_chars
        self.compact_keep_last = compact_keep_last
        self._quote_corpus: str | None = None

    def run_question(
        self,
        question: str,
        history: list[dict[str, Any]] | None = None,
        state: dict[str, Any] | None = None,
        *,
        max_tool_calls: int | None = None,
        thinking: str | None = None,
        verify: bool = False,
        claim_check: bool = False,
        event_sink: Any | None = None,
        on_delta: Any | None = None,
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
        tools = BookTools(
            self.book,
            web,
            usage,
            memory=self.memory,
            research_runner=(
                (lambda q, f: self._run_research(q, f, usage))
                if self.depth < self.max_depth
                else None
            ),
            profile_update=self.profile_update,
        )
        user_content = question
        if state:
            user_content += (
                "\n\n[内部对话账本，只用于保持立场，不要复述]\n"
                + json.dumps(state, ensure_ascii=False, indent=2)
            )
        system_prompt = (
            build_research_prompt(self.book_title)
            if self.mode == "research"
            else build_system_prompt(
                self.book_title,
                self.profile.summary() if self.profile else "",
            )
        )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            *(history or []),
            {"role": "user", "content": user_content},
        ]
        trace: list[dict[str, Any]] = []

        def log(**fields: Any) -> None:
            event = {
                "ts_ms": int((time.monotonic() - started) * 1000),
                **fields,
            }
            trace.append(event)
            if event_sink is not None:
                try:
                    event_sink(event)
                except Exception:
                    pass

        messages, compaction, history_prefix = self._maybe_compact(
            messages, usage, history=history
        )
        if compaction:
            log(event="compaction", **compaction)
        log(
            event="question_start",
            context_chars=self._context_chars(messages),
            tool_limit=tool_limit,
            thinking=thinking or "default",
        )
        last_content = ""
        force_next = False
        refusal_retries = 0
        quote_retry = False
        source_retry = False
        raw_tool_retry = False
        searches_since_read = 0
        search_nudged = False

        def finish(answer: str, status: str, error: str = "") -> QuestionResult:
            return self._finalize(
                question,
                answer,
                status,
                started,
                usage,
                trace,
                tools,
                verify,
                error,
                history=history_prefix,
                claim_check=claim_check,
            )

        for step in range(1, self.max_steps + 1):
            elapsed = time.monotonic() - started
            if elapsed >= self.time_budget_s:
                force_next = True

            if force_next:
                if last_content:
                    answer = last_content
                    refused = _is_refusal(answer)
                    return finish(
                        answer,
                        "refused" if refused else "ok",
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
                    on_delta=on_delta,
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
                return finish(
                    answer,
                    "refused" if refused else ("ok" if answer else "failed"),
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
                tools=self.tool_schemas,
                tool_choice="auto",
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                extra_body=extra_body,
                on_delta=on_delta,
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

            if not response.tool_calls:
                if response.content.strip():
                    answer = response.content.strip()
                    if self._looks_like_raw_tool_call(answer):
                        if not raw_tool_retry:
                            raw_tool_retry = True
                            last_content = ""
                            log(event="raw_tool_retry")
                            messages.append(
                                {"role": "assistant", "content": answer}
                            )
                            messages.append(
                                {
                                    "role": "user",
                                    "content": (
                                        "请不要输出 <tool_call> XML 文本；"
                                        "请使用工具调用接口，或直接给出最终回答。"
                                    ),
                                }
                            )
                            continue
                        return finish(
                            "",
                            "failed",
                            "模型输出了原始工具调用文本",
                        )
                    refused = _is_refusal(answer)
                    if refused and refusal_retries < 1:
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
                    if refused:
                        return finish(answer, "refused", "模型触发内容过滤")
                    if (
                        usage.tool_calls == 0
                        and not source_retry
                        and self._has_citation(answer)
                    ):
                        source_retry = True
                        last_content = ""
                        log(
                            event="source_retry",
                            reason="zero_tools_with_citation",
                        )
                        messages.append(
                            {"role": "assistant", "content": answer}
                        )
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "这一轮你一次工具都没用。回答里出现了"
                                    "引文、章节或具体情节；请先用 book_memory、"
                                    "search_text 或 read_chapter 核对，再重写。"
                                    "不要凭记忆写引文。"
                                ),
                            }
                        )
                        continue
                    if (
                        usage.tool_calls == 0
                        and self._has_citation(answer)
                    ):
                        log(
                            event="source_unverified",
                            reason="zero_tools_with_citation",
                        )
                        answer = (
                            answer.rstrip()
                            + "\n\n（这轮没回原文核对，"
                            "上面的细节先当待核。）"
                        )
                    misses = (
                        []
                        if usage.web_calls
                        else self._unverified_quotes(answer)
                    )
                    if misses and not quote_retry:
                        quote_retry = True
                        last_content = ""
                        log(event="quote_retry", quotes=misses[:5])
                        messages.append(
                            {"role": "assistant", "content": answer}
                        )
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "以下引文没有在本地原文中找到：\n"
                                    + "\n".join(
                                        f"- “{quote[:120]}”"
                                        for quote in misses[:5]
                                    )
                                    + "\n请重写回答：只保留工具能查到的原文；"
                                    "找不到的引文去掉引号，改成转述或"
                                    "“我记得，待核”。不要新增未核对的事实。"
                                ),
                            }
                        )
                        continue
                    if misses:
                        log(event="quote_unverified", quotes=misses[:5])
                        answer = self._mark_unverified_quotes(answer, misses)
                    last_content = answer
                    return finish(answer, "ok")
                messages.append(
                    {
                        "role": "user",
                        "content": "请继续；如果信息够了，直接回答。",
                    }
                )
                continue

            if response.content.strip():
                last_content = response.content.strip()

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

            step_ask: dict[str, Any] | None = None
            for call in response.tool_calls:
                args = parse_tool_arguments(call.arguments)
                usage.tool_calls += 1
                log(event="tool_start", step=step, tool=call.name, args=args)
                tool_started = time.monotonic()
                observation = tools.execute(call.name, args)
                if (
                    isinstance(observation, dict)
                    and isinstance(observation.get("ask"), dict)
                ):
                    step_ask = observation["ask"]
                tool_elapsed = int((time.monotonic() - tool_started) * 1000)
                log(
                    event="tool_end",
                    step=step,
                    tool=call.name,
                    elapsed_ms=tool_elapsed,
                    observation_chars=len(
                        json.dumps(observation, ensure_ascii=False)
                    ),
                    error=(
                        observation.get("error")
                        if isinstance(observation, dict)
                        else None
                    ),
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

            if step_ask:
                log(
                    event="ask_user",
                    question=str(step_ask.get("question", ""))[:200],
                )
                result = finish("", "ask")
                result.ask = step_ask
                return result

            self._compact_tool_messages(messages)

            reads = sum(
                1 for call in response.tool_calls if call.name == "read_chapter"
            )
            searches = sum(
                1 for call in response.tool_calls if call.name == "search_text"
            )
            if reads:
                searches_since_read = 0
            elif searches:
                searches_since_read += searches
            if searches_since_read >= 2 and not search_nudged and not force_next:
                search_nudged = True
                log(
                    event="tool_nudge",
                    reason="search_without_read",
                    searches=searches_since_read,
                )
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "你已经泛搜了 2 次。不要再 search_text；"
                            "从命中里选最相关的一章，用 read_chapter 读原文，"
                            "读完再回答。"
                        ),
                    }
                )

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
            return finish(last_content, "ok")
        return finish(
            "",
            "failed",
            "超过最大步数或时间预算，模型没有给出回答",
        )

    def _run_research(
        self,
        question: str,
        focus: str = "",
        parent_usage: Usage | None = None,
    ) -> dict[str, Any]:
        if self.depth >= self.max_depth:
            return {
                "available": False,
                "note": "已经到了子 Agent 最大层级；请自己查原文。",
            }
        child = BookFriendAgent(
            self.book,
            self.provider,
            self.model,
            max_steps=10,
            max_tool_calls=6,
            time_budget_s=90.0,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
            book_title=self.book_title,
            profile=self.profile,
            memory_root=self.memory_root,
            mode="research",
            depth=self.depth + 1,
            max_depth=self.max_depth,
        )
        task = f"研究任务：{question}"
        if focus:
            task += f"\n重点：{focus}"
        task += (
            "\n请只查原文，返回章节/行号、关键原文和正反证据；"
            "不要写最终书友回答。"
        )
        result = child.run_question(
            task,
            max_tool_calls=6,
            thinking="disabled",
        )
        if parent_usage is not None:
            for key in (
                "prompt_tokens",
                "completion_tokens",
                "reasoning_tokens",
                "llm_calls",
                "tool_calls",
                "web_calls",
            ):
                setattr(
                    parent_usage,
                    key,
                    getattr(parent_usage, key, 0)
                    + int(result.usage.get(key, 0)),
                )
        return {
            "brief": result.answer,
            "status": result.status,
            "tool_trace": result.tool_trace,
            "usage": result.usage,
        }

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
        *,
        history: list[dict[str, Any]] | None = None,
        claim_check: bool = False,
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
        rewritten = self._strip_sycophantic_opener(answer)
        if rewritten != answer:
            trace.append(
                {
                    "ts_ms": int((time.monotonic() - started) * 1000),
                    "event": "opener_rewrite",
                }
            )
            answer = rewritten
        if (
            answer
            and not usage.web_calls
            and getattr(self, "book", None) is not None
        ):
            misses = self._unverified_quotes(answer)
            if misses:
                trace.append(
                    {
                        "ts_ms": int((time.monotonic() - started) * 1000),
                        "event": "quote_unverified",
                        "stage": "finalize",
                        "quotes": misses[:5],
                    }
                )
                answer = self._mark_unverified_quotes(answer, misses)
        answer = self._dedupe_paragraphs(answer)
        if (
            claim_check
            and answer
            and not usage.web_calls
            and getattr(self, "book", None) is not None
        ):
            checker = ClaimChecker(
                self.client,
                self.book,
                usage,
                memory_root=getattr(self, "memory_root", None),
            )
            claims = checker.check(answer)
            if claims:
                trace.append(
                    {
                        "ts_ms": int((time.monotonic() - started) * 1000),
                        "event": "claim_check",
                        "results": claims,
                    }
                )
                note = checker.format_note(claims)
                if note:
                    answer = answer.rstrip() + note
        result = self._result(question, answer, status, started, usage, trace, error)
        if history is not None:
            result.history = [
                *history,
                {"role": "user", "content": question},
            ]
            if answer:
                result.history.append({"role": "assistant", "content": answer})
        return result

    def _maybe_compact(
        self,
        messages: list[dict[str, Any]],
        usage: Usage,
        *,
        history: list[dict[str, Any]] | None,
    ) -> tuple[
        list[dict[str, Any]],
        dict[str, Any] | None,
        list[dict[str, Any]],
    ]:
        before_chars = self._context_chars(messages)
        if before_chars <= self.compact_at_chars:
            return messages, None, list(history or [])
        systems = [
            message
            for message in messages
            if message.get("role") == "system"
            and not self._is_summary_message(message)
        ]
        summaries = [
            message
            for message in messages
            if self._is_summary_message(message)
        ]
        rest = [
            message
            for message in messages
            if message.get("role") != "system"
        ]
        if len(rest) <= self.compact_keep_last:
            return messages, None, list(history or [])
        keep_start = len(rest) - self.compact_keep_last
        while keep_start > 0 and rest[keep_start].get("role") != "user":
            keep_start -= 1
        old_messages = rest[:keep_start]
        if not old_messages and not summaries:
            return messages, None, list(history or [])
        keep = rest[keep_start:]
        old = [*summaries, *old_messages]
        summary, mode, error, summary_meta = self._summarize(old, usage)
        summary_message = {
            "role": "system",
            "content": "[早期对话摘要，自动压缩；具体原文可用工具重查]\n" + summary,
        }
        compacted = [*systems, summary_message, *keep]
        return (
            compacted,
            {
                "before_chars": before_chars,
                "after_chars": self._context_chars(compacted),
                "dropped_messages": len(old_messages),
                "folded_summaries": len(summaries),
                "kept_messages": len(keep),
                "mode": mode,
                "summary_chars": len(summary),
                "summary": summary,
                "error": error,
                **summary_meta,
            },
            [summary_message, *keep[:-1]],
        )

    def _summarize(
        self,
        messages: list[dict[str, Any]],
        usage: Usage,
    ) -> tuple[str, str, str, dict[str, int]]:
        started = time.monotonic()
        transcript = self._transcript(messages)
        if not transcript.strip():
            return (
                self._fallback_summary(messages),
                "fallback",
                "没有可压缩内容",
                {"summary_elapsed_ms": 0},
            )
        try:
            response = self.client.chat(
                [
                    {"role": "system", "content": _SUMMARY_PROMPT},
                    {"role": "user", "content": transcript},
                ],
                max_tokens=2048,
                temperature=0.2,
                extra_body={"thinking": {"type": "disabled"}},
            )
            usage.add(response)
            summary = response.content.strip()
            meta = {
                "summary_elapsed_ms": int((time.monotonic() - started) * 1000),
                "summary_prompt_tokens": response.prompt_tokens,
                "summary_completion_tokens": response.completion_tokens,
            }
            if summary and not _is_refusal(summary):
                return summary, "model", "", meta
            return (
                self._fallback_summary(messages),
                "fallback",
                "摘要为空或触发过滤",
                meta,
            )
        except Exception as exc:  # noqa: BLE001 - compaction must not fail a turn
            return (
                self._fallback_summary(messages),
                "fallback",
                str(exc)[:200],
                {
                    "summary_elapsed_ms": int(
                        (time.monotonic() - started) * 1000
                    )
                },
            )

    @staticmethod
    def _transcript(
        messages: list[dict[str, Any]],
        *,
        max_chars: int = 100_000,
        per_message: int = 4_000,
    ) -> str:
        lines: list[str] = []
        for message in messages:
            role = str(message.get("role") or "unknown")
            text = BookFriendAgent._message_text(message, limit=per_message)
            if text:
                lines.append(f"{role}: {text}")
        transcript = "\n".join(lines)
        marker = "\n...[中间省略]...\n"
        if len(transcript) > max_chars and max_chars > len(marker) + 2:
            head_chars = max_chars // 4
            tail_chars = max_chars - head_chars - len(marker)
            transcript = (
                transcript[:head_chars]
                + marker
                + transcript[-tail_chars:]
            )
        return transcript

    @staticmethod
    def _fallback_summary(messages: list[dict[str, Any]]) -> str:
        lines = ["[规则压缩]"]
        for message in messages:
            role = str(message.get("role") or "unknown")
            text = BookFriendAgent._message_text(message, limit=220)
            if text:
                lines.append(f"{role}: {text}")
        return "\n".join(lines)

    @staticmethod
    def _looks_like_raw_tool_call(answer: str) -> bool:
        return any(
            marker in answer
            for marker in ("<tool_call>", "<function=", "<parameter=")
        )

    @staticmethod
    def _has_citation(answer: str) -> bool:
        if re.search(r"第\s*\d+\s*章", answer):
            return True
        return any(
            BookFriendAgent._quote_candidate(
                answer,
                match,
                allow_short_speech=True,
            )
            is not None
            for match in _CITATION_CHECK_RE.finditer(answer)
        )

    @staticmethod
    def _quote_candidate(
        answer: str,
        match: re.Match[str],
        *,
        allow_short_speech: bool = False,
    ) -> str | None:
        quote = match.group(1).strip()
        if not quote or len(quote) > 120:
            return None
        if quote[0] in "。，！？；：、…—":
            return None
        if "\n" in quote or "**" in quote or '"' in quote:
            return None
        if quote.count("。") + quote.count("！") + quote.count("？") > 2:
            return None
        if quote.count("：") > 2 or "——" in quote:
            return None
        context = answer[max(0, match.start() - 40) : match.start()]
        if any(
            marker in context
            for marker in (
                "其他书",
                "别的书",
                "另一本书",
                "网上",
                "外部",
                "新修版",
                "连载版",
                "没写引文",
                "没有引文",
                "不是原文",
                "不是引文",
                "我的印象",
                "我的概括",
                "只是转述",
                "换句话说",
                "上一条",
                "上一轮",
            )
        ):
            return None
        prefix = answer[max(0, match.start() - 12) : match.start()]
        cut = max(prefix.rfind(char) for char in "“\"「”」")
        if cut >= 0:
            prefix = prefix[cut + 1 :]
        if "你" in prefix and not any(
            cue in prefix for cue in ("原文", "原话", "书中", "书里", "作者")
        ):
            return None
        cues = [cue for cue in _CITATION_CUES if cue in prefix]
        if not cues:
            return None
        if any(cue in _BOOK_CUES for cue in cues):
            return quote
        if any(cue in _SPEECH_CUES for cue in cues):
            if "你" in prefix or (len(quote) < 13 and not allow_short_speech):
                return None
            return quote
        return None

    @staticmethod
    def _normalize_quote(text: str) -> str:
        return "".join(text.split()).translate(_QUOTE_MARKS)

    def _unverified_quotes(self, answer: str) -> list[str]:
        text = getattr(self, "_quote_corpus", None)
        if text is None:
            text = self._normalize_quote(self.book.full_text())
            self._quote_corpus = text
        misses: list[str] = []
        seen: set[str] = set()
        for match in _QUOTE_RE.finditer(answer):
            quote = self._quote_candidate(answer, match)
            if quote is None or quote in seen:
                continue
            parts = [
                part
                for part in re.split(r"……|…|\.\.\.", quote)
                if len("".join(part.split())) >= 8
            ]
            if not parts:
                parts = [quote]
            if all(
                self._normalize_quote(part) in text
                for part in parts
            ):
                continue
            seen.add(quote)
            misses.append(quote)
        return misses

    @staticmethod
    def _mark_unverified_quotes(answer: str, misses: list[str]) -> str:
        for quote in misses:
            answer = answer.replace(f"“{quote}”", quote)
            answer = answer.replace(f"\"{quote}\"", quote)
            answer = answer.replace(f"「{quote}」", quote)
        return (
            answer.rstrip()
            + "\n\n（上面这几句我没在原文里核到，先按转述算，"
            "暂不作为原文引用。）"
        )

    @staticmethod
    def _strip_sycophantic_opener(text: str) -> str:
        rewritten = _SYCOPHANTIC_OPENER_RE.sub("", text, count=1)
        if not rewritten.strip():
            return text
        return rewritten

    @staticmethod
    def _dedupe_paragraphs(text: str) -> str:
        seen: set[str] = set()
        paragraphs: list[str] = []
        for paragraph in text.split("\n\n"):
            key = " ".join(paragraph.split())
            if len(key) >= 80:
                if key in seen:
                    continue
                seen.add(key)
            paragraphs.append(paragraph)
        return "\n\n".join(paragraphs).strip()

    @staticmethod
    def _message_text(
        message: dict[str, Any],
        *,
        limit: int | None = None,
    ) -> str:
        content = message.get("content")
        if isinstance(content, str):
            text = content
        elif content is None:
            text = ""
        else:
            text = json.dumps(content, ensure_ascii=False)
        tool_calls = message.get("tool_calls")
        if tool_calls:
            text += "\n[tool_calls] " + json.dumps(
                tool_calls, ensure_ascii=False
            )
        text = " ".join(text.split())
        if limit is not None and len(text) > limit:
            text = text[:limit] + "…"
        return text

    @staticmethod
    def _is_summary_message(message: dict[str, Any]) -> bool:
        return (
            message.get("role") == "system"
            and isinstance(message.get("content"), str)
            and message["content"].startswith("[早期对话摘要")
        )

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
