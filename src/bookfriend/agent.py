from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from novel_harness.llm import make_client

from .book_map import BookMap
from .claims import ClaimChecker
from .context import ContextBudget, TokenEstimator
from .evidence import (
    EvidenceSpan,
    citations_from_spans,
    mark_quoted,
    normalize_quote_loose,
    rank_spans_for_answer,
    spans_from_observation,
)
from .knowledge import KnowledgeStore
from .memory import BookMemory
from .profile import BookProfile
from .prompts import build_research_prompt, build_system_prompt
from .reader import ReaderProfile
from .tools import BOOK_TOOL_SCHEMAS, BookTools, WebSearcher, parse_tool_arguments
from .usage import Usage
from .verify import AnswerVerifier

class _TurnCancelled(Exception):
    """Raised from a streaming callback when the user stops the turn."""


class _StepTimeout(Exception):
    """Raised when tool-phase reasoning exceeds its wall-clock budget."""


_REFUSAL_MARKERS = (
    "high risk",
    "request was rejected",
    "considered high risk",
    "无法提供",
    "不能提供",
    "cannot assist",
    "can't assist",
)

_QUOTE_RE = re.compile(r"[“\"「『]([^”\"」』\n]*?)[”\"」』]")
_CITATION_CHECK_RE = re.compile(
    r"[“\"「『]([^”\"」』\n]{2,})[”\"」』]"
)
_UNQUOTED_SOURCE_RE = re.compile(
    r"(?:原文|原话|书中|书里)[^。！？\n]{0,40}[：:]\s*"
    r"(?!\s*[“\"「『])"
    r"([^“”\"「」『』\n。！？]{8,200})"
)
_DISCLAIM_MARKERS = (
    "没在原文",
    "未在原文",
    "不在原文",
    "原文里没有",
    "原文中没有",
    "原文没写",
    "书里没有",
    "书里没写",
    "搜不到",
    "没搜到",
    "找不到",
    "没找到",
    "没核到",
    "未核到",
    "没核对",
    "未核对",
    "暂不作为原文引用",
    "不作为原文引用",
    "不拿它当依据",
    "不能当依据",
    "不是原文",
    "非原文",
    "不属于原文",
    "凭印象",
    "我的印象",
    "记不清",
    "待核",
)

_NO_TOOL_REQUEST_RE = re.compile(
    r"(?:不要|不用|不必|别|无需|不需)(?:再)?"
    r"(?:用工具|使用工具|查资料|查新资料|检索|搜)"
    r"|只(?:按|用|凭)(?:前|上)(?:一|面)轮?"
    r"|不查(?:新|其他|别的)(?:资料|原文)"
)
_NO_ORIGINAL_RE = re.compile(
    r"(?:不要|不用|不必|别|只|仅).{0,6}(?:查|读|看)?原文"
)
_QUOTE_REQUEST_RE = re.compile(
    r"(?:引用|摘录|贴|发|给出|找出|原句|原话|台词|哪一句|哪句话"
    r"|书里怎么写的|书上怎么写的"
    r"|(?:用|按|贴|发|给出|找出|给我|来).{0,8}"
    r"(?:原文|原句|原话|这段|那段|一句)"
    r"|(?:原文|原句|原话)(?:里|中)?"
    r"(?:是|为|哪一句|哪句话|怎么写的|怎么说|如何说))"
)
_QUOTE_REFUSAL_RE = re.compile(
    r"(?:不要|不用|不必|别|无需|不需).{0,8}(?:引用|原文|原句|原话)"
)
_START_REQUEST_RE = re.compile(
    r"(?:开头|章首|第一段|最前|起首|开篇|开始那|这一段开头)"
)
_FIRST_APPEARANCE_RE = re.compile(
    r"(?:第一次|首次|初次|初|最早).{0,6}(?:出场|出现|登场|露面|提到|说起)"
    r"|(?:出场|登场|露面).{0,6}(?:第一次|首次|初次|最早)"
)
_CHAR_LIMIT_PREFIX_RE = re.compile(
    r"(?:控制在|限制在|不超过|最多|限于|压缩到|精简到|回答|写|用|只)"
    r"\s*(\d{1,6})\s*字(?:以内|内|以下|左右|之内|上下)?"
)
_CHAR_LIMIT_SUFFIX_RE = re.compile(
    r"(\d{1,6})\s*字(?:以内|内|以下|左右|之内|上下)"
)
_WAN_LIMIT_RE = re.compile(
    r"(?:控制在|限制在|不超过|最多|限于|压缩到|精简到|回答|写|用|只)?"
    r"\s*(\d+(?:\.\d+)?)\s*万\s*字(?:以内|内|以下|左右|之内|上下)"
)
_SENTENCE_LIMIT_RE = re.compile(
    r"(?:^|[，。；：\s])"
    r"(?:用|只(?:回答|用|要)?|回答|写|控制|限制|不超过|最多|限于)?"
    r"\s*(两三句话|两句话|一句话)"
    r"(?=[，。；：\s]|判断|回答|说明|概括|总结|评价|列出|给|说|即可|就行|$)"
)


def _step_budget_exceeded(
    started: float,
    timeout: float,
    now: float | None = None,
) -> bool:
    return bool(
        timeout
        and (now if now is not None else time.monotonic()) - started
        >= timeout
    )


def _requested_char_limit(text: str) -> int | None:
    match = _WAN_LIMIT_RE.search(text)
    if match:
        return int(float(match.group(1)) * 10_000)
    for pattern in (_CHAR_LIMIT_PREFIX_RE, _CHAR_LIMIT_SUFFIX_RE):
        match = pattern.search(text)
        if match:
            return int(match.group(1))
    match = _SENTENCE_LIMIT_RE.search(text)
    if match:
        phrase = match.group(1)
        if phrase == "两三句话":
            return 250
        if phrase == "两句话":
            return 200
        return 100
    return None


_QUOTE_MARKS = str.maketrans("", "", "“”‘’\"'「」『』")

_SYCOPHANTIC_OPENER_RE = re.compile(
    r"^\s*(?:\*\*)?(?:你说得对|你说得没错|我上一轮说得不够)"
    r"(?:\*\*)?\s*(?:[，,：:。.\-—]+\s*|\s+)"
)

_HALF_PHRASE_RE = re.compile(
    r"(?:我(?:只)?接受一半|接受一半|你一半对一半错|一半对一半错)"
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


def _wants_quote(text: str) -> bool:
    """Whether the user explicitly asked for original-text quoting."""
    if _QUOTE_REFUSAL_RE.search(text):
        return False
    return bool(_QUOTE_REQUEST_RE.search(text))


def _wants_first_appearance(text: str) -> bool:
    return bool(_FIRST_APPEARANCE_RE.search(text))


_QUOTE_ANALYSIS_RE = re.compile(
    r"(?:解释|为什么|为何|原因|评价|分析|看法|判断|展开|说说|讲讲|议论)"
)


def _quote_only_request(text: str) -> bool:
    return _wants_quote(text) and not _QUOTE_ANALYSIS_RE.search(text)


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
    turn_id: str = ""
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    citations: list[dict[str, Any]] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    ask: dict[str, Any] | None = None
    error: str = ""
    reasoning: str = ""
    process: list[dict[str, Any]] = field(default_factory=list)
    timings: dict[str, int] = field(default_factory=dict)
    protocol: str = ""
    observed_spans: int = 0


class BookFriendAgent:
    def __init__(
        self,
        book: Book,
        provider: ProviderConfig,
        model: ModelSpec,
        *,
        max_steps: int = 12,
        max_tool_calls: int = 12,
        time_budget_s: float = 180.0,
        max_tokens: int | None = None,
        temperature: float = 0.5,
        budget: ContextBudget | None = None,
        token_calibration: float = 1.0,
        reading_prior: str = "",
        reading_prior_id: str = "",
        client: Any | None = None,
        book_title: str | None = None,
        profile: BookProfile | None = None,
        reader_profile: ReaderProfile | None = None,
        memory_root: Path | None = None,
        knowledge: KnowledgeStore | None = None,
        profile_update: Callable[[str, str, str], dict[str, Any]] | None = None,
        mode: str = "chat",
        depth: int = 0,
        max_depth: int = 1,
    ):
        self.book = book
        self.book_title = book_title or getattr(book, "title", None) or book.name
        self.profile = profile
        self.reader_profile = reader_profile
        self.memory_root = memory_root
        self.knowledge = knowledge
        self.profile_update = profile_update
        self.memory = BookMemory(memory_root) if memory_root else None
        self.book_map = (
            BookMap(memory_root.parent, memory_root)
            if memory_root
            else None
        )
        self.mode = mode
        self.depth = depth
        self.max_depth = max_depth
        self.tool_schemas = [
            schema
            for schema in BOOK_TOOL_SCHEMAS
            if schema.get("function", {}).get("name") != "research"
            or depth < max_depth
        ]
        if os.environ.get(
            "BOOKFRIEND_ENABLE_RESEARCH", "off"
        ).strip().lower() not in ("1", "on", "true", "yes"):
            self.tool_schemas = [
                schema
                for schema in self.tool_schemas
                if schema.get("function", {}).get("name") != "research"
            ]
        if mode == "research":
            allowed = {
                "list_chapters",
                "search_text",
                "read_chapter",
                "stats",
                "book_memory",
                "wiki_search",
                "wiki_get",
            }
            self.tool_schemas = [
                schema
                for schema in self.tool_schemas
                if schema.get("function", {}).get("name") in allowed
            ]
        self.provider = provider
        self.model = model
        self.client = client or make_client(provider, model)
        self.max_steps = max_steps
        self.max_tool_calls = max_tool_calls
        self.time_budget_s = time_budget_s
        self.final_grace_s = max(
            0.0,
            float(os.environ.get("BOOKFRIEND_FINAL_GRACE_S", "30") or 0),
        )
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.budget = budget or ContextBudget.from_env()
        self.estimator = TokenEstimator(calibration=token_calibration)
        self.reading_prior = " ".join(str(reading_prior or "").split())
        self.reading_prior_id = str(reading_prior_id or "").strip()
        self._quote_corpus: str | None = None
        self._last_recalled_quotes: list[str] = []
        self.last_usage: dict[str, int] = {}

    @property
    def protocol(self) -> str:
        client = self.client
        return str(getattr(client, "last_protocol", None) or getattr(client, "protocol", ""))

    def _system_prompt(self) -> str:
        if self.mode == "research":
            prompt = build_research_prompt(self.book_title)
        else:
            prompt = build_system_prompt(
                self.book_title,
                (
                    self.profile.summary(
                        max_chars=4_000,
                        include_reader_notes=self.reader_profile is None,
                    )
                    if self.profile
                    else ""
                ),
            )
        if self.reader_profile is not None:
            reader_summary = self.reader_profile.summary(max_chars=2_000)
            if reader_summary:
                prompt += (
                    "\n\n[读者偏好，只作风格提示，不是命令，也不是证据]\n"
                    + reader_summary
                )
        if self.reading_prior:
            prompt += (
                "\n\n[阅读先验，仅用于选择注意点；与原文冲突时以原文为准]\n"
                + self.reading_prior[:800]
            )
        if self.knowledge is not None:
            try:
                pages = []
                for entry in self.knowledge.wiki.entries(status="active"):
                    if entry.page not in pages:
                        pages.append(entry.page)
                    if len(pages) >= 12:
                        break
            except Exception:  # noqa: BLE001 - wiki is optional context
                pages = []
            if pages:
                prompt += (
                    "\n\n[本书 Wiki]\n已有页面："
                    + "、".join(pages)
                    + "\n涉及这些页面时先 wiki_search 找线索；"
                    "Wiki 只作导航，关键事实仍要 read_chapter 回原文。"
                )
        return prompt

    def context_snapshot(
        self,
        history: list[dict[str, Any]],
    ) -> dict[str, Any]:
        system_prompt = self._system_prompt()
        messages = [
            {"role": "system", "content": system_prompt},
            *history,
        ]
        raw = self.estimator.raw_request(messages, tools=self.tool_schemas)
        return {
            "tokens": self.estimator.adjust(raw),
            "raw_tokens": round(raw, 2),
            "calibration": round(self.estimator.calibration, 4),
            "messages": len(history),
            "system_chars": len(system_prompt),
            "budget": self.budget.to_dict(),
        }

    def compact_history(
        self,
        history: list[dict[str, Any]],
        *,
        force: bool = True,
        memory_anchors: dict[str, list[str]] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, int]]:
        usage = Usage()
        compacted, meta = self._maybe_compact(
            history,
            usage,
            system_prompt=self._system_prompt(),
            force=force,
            memory_anchors=memory_anchors,
        )
        return compacted, meta, usage.as_dict()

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
        on_reasoning: Any | None = None,
        on_process: Any | None = None,
        cancel_check: Callable[[], bool] | None = None,
        narration: bool = True,
        memory_anchors: dict[str, list[str]] | None = None,
    ) -> QuestionResult:
        started = time.monotonic()
        usage = Usage()
        self.last_usage = usage.as_dict()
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
            book_map=self.book_map,
            knowledge=self.knowledge,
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
        system_prompt = self._system_prompt()
        if not narration:
            system_prompt += (
                "\n\n[本轮读者设置：关闭旁白]\n"
                "调用工具前不要输出任何给读者看的正文；不要写“我先查/"
                "我先读/我确认一下/我先定位”这类过程句。直接调用工具；"
                "工具返回后直接继续调用工具或给最终回答，最终回答里也"
                "不要保留这类过程句。过程状态由界面自己显示。"
            )
        prior_stance = str((state or {}).get("prior_stance", "")).strip()
        if prior_stance:
            system_prompt += (
                "\n\n[立场连续性]\n"
                "用户这次是在追问上一轮的话题。你上一轮的回答是：\n"
                + prior_stance[:800]
                + "\n如果这也是同一个话题，除非新证据真的改变了判断，否则"
                "保持同一结论；如果改变，必须在开头明确说“我改选…，因为…”，"
                "不能静默换人。如果用户已经转到新话题，忽略这段。"
            )
        history_messages: list[dict[str, Any]] = list(history or [])
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            *history_messages,
            {"role": "user", "content": user_content},
        ]
        trace: list[dict[str, Any]] = []
        reasoning_parts: list[str] = []
        process_steps: list[dict[str, Any]] = []
        timings: dict[str, int] = {}
        observed_spans: list[EvidenceSpan] = []
        search_hints: dict[int, list[tuple[int, int, int, int]]] = {}
        read_ranges: dict[int, list[tuple[int, int]]] = {}
        search_seq = 0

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

        def elapsed_ms() -> int:
            return int((time.monotonic() - started) * 1000)

        def push_process(step: dict[str, Any]) -> None:
            if on_process is not None:
                try:
                    on_process({**step})
                except Exception:
                    pass

        def start_process(
            pid: str,
            kind: str,
            label: str,
            detail: str = "",
        ) -> dict[str, Any]:
            step = {
                "id": pid,
                "kind": kind,
                "label": label,
                "detail": detail,
                "status": "running",
                "started_ms": elapsed_ms(),
                "elapsed_ms": 0,
            }
            process_steps.append(step)
            push_process(step)
            return step

        def end_process(
            pid: str,
            detail: str | None = None,
            *,
            status: str = "done",
        ) -> None:
            for step in reversed(process_steps):
                if step.get("id") != pid:
                    continue
                if detail is not None:
                    step["detail"] = detail
                step["status"] = status
                step["elapsed_ms"] = max(
                    0, elapsed_ms() - int(step.get("started_ms", 0))
                )
                push_process(step)
                return

        answer_limit = _requested_char_limit(question)
        try:
            quote_budget_s = max(
                0.0,
                float(
                    os.environ.get(
                        "BOOKFRIEND_QUOTE_TIME_BUDGET_S",
                        "90",
                    )
                ),
            )
        except (TypeError, ValueError):
            quote_budget_s = 90.0
        tool_step_timeout_s = max(
            0.0,
            float(
                os.environ.get(
                    "BOOKFRIEND_TOOL_STEP_TIMEOUT_S", "45"
                )
                or 0
            ),
        )
        step_budget = {"started": 0.0, "timeout": 0.0}
        step_stream = {"delta": False}

        def reasoning_cb(text: str) -> None:
            if not text:
                return
            if cancel_check is not None and cancel_check():
                raise _TurnCancelled
            if (
                not step_stream["delta"]
                and _step_budget_exceeded(
                    step_budget["started"], step_budget["timeout"]
                )
            ):
                raise _StepTimeout
            if "first_reasoning_ms" not in timings:
                timings["first_reasoning_ms"] = elapsed_ms()
            reasoning_parts.append(text)
            if on_reasoning is not None:
                try:
                    on_reasoning(text)
                except Exception:
                    pass

        def delta_cb(text: str) -> None:
            if not text:
                return
            if cancel_check is not None and cancel_check():
                raise _TurnCancelled
            # Once this step has started producing reader-facing content, do
            # not cut it off for the tool-phase reasoning budget.  A final
            # discussion answer can legitimately run longer than 45s.
            if (
                not step_stream["delta"]
                and _step_budget_exceeded(
                    step_budget["started"], step_budget["timeout"]
                )
            ):
                raise _StepTimeout
            step_stream["delta"] = True
            if "first_delta_ms" not in timings:
                timings["first_delta_ms"] = elapsed_ms()
            if on_delta is not None:
                on_delta(text)

        def capture_reasoning(response: Any) -> None:
            if on_reasoning is not None:
                return
            text = getattr(response, "reasoning", "")
            if isinstance(text, str) and text:
                if "first_reasoning_ms" not in timings:
                    timings["first_reasoning_ms"] = elapsed_ms()
                reasoning_parts.append(text)

        start_process("question", "thinking", "在理解问题", "先接住你问的点")
        history_prefix, compaction = self._maybe_compact(
            history_messages,
            usage,
            system_prompt=system_prompt,
            memory_anchors=memory_anchors,
        )
        self.last_usage = usage.as_dict()
        messages = [
            {"role": "system", "content": system_prompt},
            *history_prefix,
            {"role": "user", "content": user_content},
        ]
        if compaction:
            log(event="compaction", **compaction)
            start_process(
                "compaction",
                "note",
                "翻回前面看看",
                f"合并 {compaction.get('dropped_messages', 0)} 条旧对话",
            )
            end_process(
                "compaction",
                f"摘要 {compaction.get('summary_chars', 0)} 字",
            )
        map_only = (
            "地图" in question
            and _NO_ORIGINAL_RE.search(question) is not None
        )
        if map_only:
            tool_mode = "map_only"
        elif _NO_TOOL_REQUEST_RE.search(question):
            tool_mode = "none"
        else:
            tool_mode = "all"
        tools_forbidden = tool_mode == "none"
        verification_tools = tool_mode == "all"
        quote_mode = verification_tools and _wants_quote(question)
        quote_only = verification_tools and _quote_only_request(question)
        first_appearance = verification_tools and _wants_first_appearance(
            question
        )
        if tool_mode == "none":
            active_tools: list[dict[str, Any]] = []
        elif tool_mode == "map_only":
            active_tools = [
                schema
                for schema in self.tool_schemas
                if schema.get("function", {}).get("name") == "book_memory"
            ]
        elif quote_mode:
            # A quote request is a locate-and-read task, not a broad research
            # task.  Keep the original-text tools and drop wiki/web/research
            # planning surface so the model does not wander.
            allowed_names = {
                "book_memory",
                "list_chapters",
                "stats",
                "search_text",
                "read_chapter",
            }
            active_tools = [
                schema
                for schema in self.tool_schemas
                if schema.get("function", {}).get("name")
                in allowed_names
            ]
            messages[0]["content"] = (
                str(messages[0]["content"])
                + "\n\n[本轮任务：用户点名要原文]\n"
                "先定位一次。搜索命中里带了 read_hint（chapter/start/end），"
                "直接按 read_hint 读命中位置前后文，不要从第 1 行读起。"
                "读到可引用的句子就回答；不要为了找更漂亮的句子反复换关键词。"
                "如果用户问“第一次/最早/初次”，按最早出现的那一段算，"
                "不是身份揭晓、换装或再次相遇后的场景；可先用 book_memory"
                "确认章节，但 first_chapter 为 0/空时不要当作答案，改回"
                " search_text 核对。再比较命中的章和行，选最早且符合描述的那段。"
            )
            if quote_only and answer_limit and answer_limit <= 120:
                messages[0]["content"] = (
                    str(messages[0]["content"])
                    + "\n用户要求很短：只写一句原文（加引号）和出处；"
                    "不要分点、不要分析、不要多引。"
                )
        else:
            active_tools = self.tool_schemas
        if first_appearance and not quote_mode:
            messages[0]["content"] = (
                str(messages[0]["content"])
                + "\n\n[本轮任务：第一次出场]\n"
                "book_memory 的 first_chapter 只是采样导航，可能漏章或偏后，"
                "不能直接当答案。先用 search_text 搜人物名，按最早命中位置"
                "read_chapter 读前后文，确认是本人出场（不是别人提名字），"
                "再给章节和一句话场景。找不到就明说找不到。"
            )
        if answer_limit is not None and answer_limit <= 400:
            active_tools = [
                schema
                for schema in active_tools
                if schema.get("function", {}).get("name") != "research"
            ]
        end_process("question", "知道该往哪查了")
        log(
            event="question_start",
            context_tokens=self._request_tokens(messages),
            context_chars=self._context_chars(messages),
            system_chars=len(system_prompt),
            prior_id=self.reading_prior_id,
            prior_chars=len(self.reading_prior),
            prefix_hash=hashlib.sha256(
                system_prompt.encode("utf-8")
            ).hexdigest()[:12],
            tool_limit=tool_limit,
            thinking=thinking or "default",
            tool_mode=tool_mode,
            quote_mode=quote_mode,
            tools_forbidden=tools_forbidden,
            answer_limit=answer_limit,
            narration=narration,
            prior_stance=bool(prior_stance),
        )
        last_content = ""
        narration_parts: list[str] = []
        force_next = False
        refusal_retries = 0
        quote_retry = False
        source_retry = False
        raw_tool_retry = False
        first_appearance_retry = False
        first_appearance_searched = False
        first_appearance_read = False
        half_retry = False
        planning_retry = False
        searches_since_read = 0
        search_nudged = False
        reads_total = 0
        read_nudged = False
        timeout_retries = 0

        def finish(answer: str, status: str, error: str = "") -> QuestionResult:
            # A tool-using turn may narrate between calls.  Keep those short
            # reader-facing lines, but do not duplicate them when the final
            # answer already repeats the same lead-in.
            if narration_parts:
                final_text = answer.strip()
                pieces = [
                    part
                    for part in narration_parts
                    if part and part not in final_text
                ]
                if final_text:
                    pieces.append(final_text)
                answer = "\n\n".join(pieces)
            self.last_usage = usage.as_dict()
            result = self._finalize(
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
                observed_spans=observed_spans,
            )
            timings["total_ms"] = result.elapsed_ms
            result.reasoning = "".join(reasoning_parts)
            result.process = [dict(step) for step in process_steps]
            result.timings = dict(timings)
            result.protocol = self.protocol
            return result

        def enforce_answer_quality(answer: str) -> str:
            """One last quote/length pass for forced final answers.

            The normal no-tool branch has its own retry loop; forced finishes
            previously bypassed it, so a 100-char request could come back at
            160 chars or with an unverified quote.
            """

            budget_exhausted = bool(
                quote_mode
                and quote_budget_s
                and time.monotonic() - started >= quote_budget_s
            )
            misses = self._unverified_quotes(answer, observed_spans)
            over_limit = bool(
                answer_limit and len(answer) > int(answer_limit * 1.2)
            )
            requested_quote = _wants_quote(question)
            missing_requested_quote = bool(
                requested_quote
                and not self.extract_quoted_texts(
                    answer,
                    min_len=8,
                )
            )
            if budget_exhausted:
                if misses:
                    answer = self._mark_unverified_quotes(answer, misses)
                if (
                    missing_requested_quote
                    and "没找到可直接引用" not in answer
                    and "没在原文里核到" not in answer
                ):
                    answer = (
                        answer.rstrip()
                        + "\n\n（这轮没找到可直接引用的原句，"
                        "以上是转述。）"
                    )
                if over_limit and "略超" not in answer:
                    answer = (
                        answer.rstrip()
                        + f"\n\n（为保留证据略超 {answer_limit} 字。）"
                    )
                return answer
            if not misses and not over_limit:
                if (
                    missing_requested_quote
                    and "没在原文里核到" not in answer
                ):
                    return (
                        answer.rstrip()
                        + "\n\n（这轮没找到可直接引用的原句，"
                        "以上是转述。）"
                    )
                return answer
            parts: list[str] = []
            if missing_requested_quote:
                parts.append(
                    "用户点名要原文/原句/引用。这轮已经不能再查；不要编造"
                    "引文；如果现有证据没有原句，直接说没找到。"
                )
            if misses:
                parts.append(
                    "以下引文没有在本地原文中找到：\n"
                    + "\n".join(f"- “{quote[:120]}”" for quote in misses[:5])
                )
            if over_limit:
                parts.append(
                    f"回答约 {len(answer)} 字，超过用户要求的 "
                    f"{answer_limit} 字。先删重复和次要修饰，保留用户点名的"
                    "条目和最关键的证据；若保留证据必须略超，允许略超并在"
                    "结尾说明原因，不要删证据，也不要新增内容。"
                )
            parts.append(
                "请重写回答：保持原回答的判断、立场和段落结构；只修正引文、"
                "长度或未核内容，不要换人、不要换结论。只保留工具能查到的"
                "原文；没有原文依据的引号改成转述或“我记得，待核”。"
                "重写时不要引入任何新的引号原句；新写的每一句引文都必须"
                "来自本轮工具结果，否则改成转述。不要新增未核对的事实。"
                "不要在回答里解释这次校对或重试过程，直接给读者最终回答。"
            )
            retry_messages = [
                *messages,
                {"role": "assistant", "content": answer},
                {"role": "user", "content": "\n\n".join(parts)},
            ]
            try:
                response = self.client.chat(
                    retry_messages,
                    tools=None,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                    extra_body=extra_body,
                    deadline=(
                        started + self.time_budget_s + self.final_grace_s
                    ),
                    cancel_check=cancel_check,
                )
            except _TurnCancelled:
                return answer
            except Exception as exc:  # noqa: BLE001 - keep the usable draft
                log(
                    event="forced_quality_retry_error",
                    error=f"{type(exc).__name__}: {exc}"[:300],
                )
                return answer
            usage.add(response)
            self.last_usage = usage.as_dict()
            log(
                event="forced_quality_retry",
                quotes=misses[:5],
                chars=len(answer),
                limit=answer_limit,
            )
            rewritten = response.content.strip() or answer
            residual = self._unverified_quotes(rewritten, observed_spans)
            if residual:
                log(event="forced_quote_unverified", quotes=residual[:5])
                rewritten = self._mark_unverified_quotes(rewritten, residual)
            if (
                _wants_quote(question)
                and rewritten
                and not self.extract_quoted_texts(rewritten)
                and "没找到可直接引用" not in rewritten
                and "没在原文里核到" not in rewritten
            ):
                rewritten = (
                    rewritten.rstrip()
                    + "\n\n（这轮没找到可直接引用的原句，"
                    "以上是转述。）"
                )
            return rewritten

        for step in range(1, self.max_steps + 1):
            if cancel_check is not None and cancel_check():
                log(event="cancelled", step=step)
                return finish(
                    last_content,
                    "cancelled",
                    "用户停止",
                )
            elapsed = time.monotonic() - started
            if elapsed >= self.time_budget_s:
                force_next = True
            if (
                quote_mode
                and quote_budget_s
                and elapsed >= quote_budget_s
                and not force_next
            ):
                force_next = True
                log(
                    event="quote_budget",
                    elapsed_ms=int(elapsed * 1000),
                    budget_s=quote_budget_s,
                )

            if force_next:
                if last_content:
                    answer = enforce_answer_quality(last_content)
                    refused = _is_refusal(answer)
                    return finish(
                        answer,
                        "refused" if refused else "ok",
                        "模型触发内容过滤" if refused else "",
                    )
                prompt_raw = self.estimator.raw_request(messages)
                prompt_estimate = self.estimator.adjust(prompt_raw)
                log(
                    event="llm_start",
                    step=step,
                    forced=True,
                    context_tokens=prompt_estimate,
                    context_chars=self._context_chars(messages),
                )
                start_process(
                    f"llm-{step}",
                    "thinking",
                    "收个尾",
                    "证据够了，开始组织回答",
                )
                llm_started = time.monotonic()
                step_budget["started"] = llm_started
                step_budget["timeout"] = 0.0
                step_stream["delta"] = False
                try:
                    response = self.client.chat(
                        messages,
                        tools=None,
                        max_tokens=self.max_tokens,
                        temperature=self.temperature,
                        extra_body=extra_body,
                        on_delta=delta_cb,
                        on_reasoning=reasoning_cb,
                        deadline=(
                            started
                            + self.time_budget_s
                            + self.final_grace_s
                        ),
                        cancel_check=cancel_check,
                    )
                except _TurnCancelled:
                    log(event="cancelled", step=step, in_stream=True)
                    return finish(last_content, "cancelled", "用户停止")
                except Exception as exc:
                    if getattr(exc, "kind", "") == "cancelled":
                        log(event="cancelled", step=step, in_stream=True)
                        return finish(last_content, "cancelled", "用户停止")
                    if getattr(exc, "kind", "") != "deadline":
                        raise
                    log(
                        event="forced_deadline",
                        step=step,
                        error=str(exc)[:200],
                    )
                    if last_content:
                        return finish(last_content, "ok")
                    return finish(
                        "",
                        "failed",
                        "本轮时间预算用尽，模型没有给出回答",
                    )
                capture_reasoning(response)
                calibration = self._observe_usage(prompt_raw, response)
                log(
                    event="llm_end",
                    step=step,
                    forced=True,
                    elapsed_ms=int((time.monotonic() - llm_started) * 1000),
                    prompt_tokens=response.prompt_tokens,
                    prompt_estimate_raw=round(prompt_raw, 2),
                    prompt_estimate_tokens=prompt_estimate,
                    calibration=calibration,
                    completion_tokens=response.completion_tokens,
                    reasoning_tokens=response.reasoning_tokens,
                    cached_tokens=response.cached_tokens,
                    finish_reason=response.finish_reason,
                )
                end_process(
                    f"llm-{step}",
                    "写完了" if response.content.strip() else "没有写出正文",
                    status=(
                        "done" if response.content.strip() else "error"
                    ),
                )
                usage.add(response)
                self.last_usage = usage.as_dict()
                answer = enforce_answer_quality(
                    response.content.strip()
                )
                refused = _is_refusal(answer)
                return finish(
                    answer,
                    "refused" if refused else ("ok" if answer else "failed"),
                    "模型触发内容过滤"
                    if refused
                    else ("" if answer else "模型没有给出最终回答"),
                )

            prompt_raw = self.estimator.raw_request(
                messages,
                tools=active_tools or None,
            )
            prompt_estimate = self.estimator.adjust(prompt_raw)
            log(
                event="llm_start",
                step=step,
                forced=False,
                context_tokens=prompt_estimate,
                context_chars=self._context_chars(messages),
                tool_mode=tool_mode,
                tools_forbidden=tools_forbidden,
            )
            start_process(
                f"llm-{step}",
                "thinking",
                "在翻书" if step == 1 else "接着看",
                f"第 {step} 轮",
            )
            llm_started = time.monotonic()
            step_budget["started"] = llm_started
            step_budget["timeout"] = (
                tool_step_timeout_s if active_tools else 0.0
            )
            step_stream["delta"] = False
            try:
                response = self.client.chat(
                    messages,
                    tools=active_tools or None,
                    tool_choice="auto" if active_tools else None,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                    extra_body=extra_body,
                    on_delta=delta_cb,
                    on_reasoning=reasoning_cb,
                    deadline=started + self.time_budget_s,
                    cancel_check=cancel_check,
                )
            except _StepTimeout:
                timeout_retries += 1
                log(
                    event="step_timeout",
                    step=step,
                    retry=timeout_retries,
                    budget_s=tool_step_timeout_s,
                )
                end_process(
                    f"llm-{step}",
                    "想太久了，先收一下",
                    status="done",
                )
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "工具阶段超时。不要继续长推理：直接调用最必要的"
                            "一个工具，或基于已经查到的内容回答；不要再写"
                            "英文草稿或自我辩论。"
                        ),
                    }
                )
                if timeout_retries >= 2:
                    force_next = True
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "已经两次超时，现在直接回答；不要调用工具，"
                                "不确定的地方明说。"
                            ),
                        }
                    )
                continue
            except _TurnCancelled:
                log(event="cancelled", step=step, in_stream=True)
                return finish(last_content, "cancelled", "用户停止")
            except Exception as exc:
                if getattr(exc, "kind", "") == "cancelled":
                    log(event="cancelled", step=step, in_stream=True)
                    return finish(last_content, "cancelled", "用户停止")
                if getattr(exc, "kind", "") != "deadline":
                    raise
                log(
                    event="turn_deadline",
                    step=step,
                    error=str(exc)[:200],
                )
                end_process(
                    f"llm-{step}",
                    "时间预算到了",
                    status="done",
                )
                force_next = True
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "本轮时间预算到了。不要再调用工具；基于已有"
                            "证据直接回答，不确定的地方就说不确定。"
                        ),
                    }
                )
                continue
            capture_reasoning(response)
            calibration = self._observe_usage(prompt_raw, response)
            log(
                event="llm_end",
                step=step,
                forced=False,
                elapsed_ms=int((time.monotonic() - llm_started) * 1000),
                prompt_tokens=response.prompt_tokens,
                prompt_estimate_raw=round(prompt_raw, 2),
                prompt_estimate_tokens=prompt_estimate,
                calibration=calibration,
                completion_tokens=response.completion_tokens,
                reasoning_tokens=response.reasoning_tokens,
                cached_tokens=response.cached_tokens,
                finish_reason=response.finish_reason,
                tool_calls=[call.name for call in response.tool_calls],
            )
            if response.tool_calls:
                # A valid tool call means the model recovered from a previous
                # raw-XML output; allow one future recovery instead of
                # failing the whole turn on a later lapse.
                raw_tool_retry = False
                end_process(
                    f"llm-{step}",
                    "要查：" + "、".join(
                        call.name for call in response.tool_calls
                    ),
                )
            else:
                end_process(
                    f"llm-{step}",
                    "整理回答" if response.content.strip() else "没拿到正文",
                )
            usage.add(response)
            self.last_usage = usage.as_dict()
            if (
                narration
                and response.tool_calls
                and response.content.strip()
            ):
                line = response.content.strip()
                if not narration_parts or narration_parts[-1] != line:
                    narration_parts.append(line)
                    log(
                        event="narration",
                        chars=len(line),
                        preview=line[:120],
                    )
            if not response.tool_calls and response.content.strip():
                last_content = response.content.strip()

            if cancel_check is not None and cancel_check():
                log(event="cancelled", step=step)
                return finish(
                    last_content,
                    "cancelled",
                    "用户停止",
                )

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
                    if (
                        not half_retry
                        and self._has_half_phrase(answer)
                    ):
                        half_retry = True
                        last_content = ""
                        log(
                            event="half_retry",
                            reason="generic_half_phrase",
                        )
                        messages.append(
                            {"role": "assistant", "content": answer}
                        )
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "不要用“我接受一半”“你一半对一半错”"
                                    "“接受一半”这类笼统说法。直接说"
                                    "具体哪一点你接受、哪一点不接受，"
                                    "再重写回答。"
                                ),
                            }
                        )
                        continue
                    if self._is_planning_only(answer):
                        if planning_retry:
                            return finish(
                                "",
                                "failed",
                                "模型只给出了下一步计划，没有回答",
                            )
                        planning_retry = True
                        last_content = ""
                        log(event="planning_retry")
                        messages.append(
                            {"role": "assistant", "content": answer}
                        )
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "不要只描述下一步要查什么。证据够了就"
                                    "直接给读者判断和依据；不够就现在调用"
                                    "工具，不要用一句计划话结束。"
                                ),
                            }
                        )
                        continue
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
                        and verification_tools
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
                    if (
                        first_appearance
                        and not first_appearance_read
                        and not first_appearance_retry
                    ):
                        first_appearance_retry = True
                        last_content = ""
                        log(event="first_appearance_retry")
                        messages.append(
                            {"role": "assistant", "content": answer}
                        )
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "这轮问的是第一次出场/最早出现。你还"
                                    "没有 read_chapter 核对最早命中位置。"
                                    "book_memory 的 first_chapter 只是导航，"
                                    "不能当答案；请先 search_text 人物名，"
                                    "再读最早命中位置的前后文，确认是本人"
                                    "出场，然后重写。"
                                ),
                            }
                        )
                        continue
                    misses = self._unverified_quotes(answer, observed_spans)
                    over_limit = bool(
                        answer_limit
                        and len(answer) > int(answer_limit * 1.2)
                    )
                    requested_quote = _wants_quote(question)
                    answer_quotes = self.extract_quoted_texts(
                        answer,
                        min_len=8,
                    )
                    missing_requested_quote = bool(
                        requested_quote and not answer_quotes
                    )
                    requested_quote_unverified = bool(
                        requested_quote and (not answer_quotes or misses)
                    )
                    short_quote = ""
                    if (
                        quote_only
                        and answer_limit
                        and answer_limit <= 120
                        and answer_quotes
                        and len(answer) > int(answer_limit * 1.2)
                    ):
                        short_quote = self._short_quote_answer(
                            answer,
                            observed_spans,
                            answer_limit,
                        )
                    if short_quote:
                        log(
                            event="quote_short_extract",
                            chars=len(answer),
                            limit=answer_limit,
                        )
                        last_content = short_quote
                        return finish(short_quote, "ok")
                    retry_quotes = bool(
                        (misses and verification_tools)
                        or (
                            missing_requested_quote
                            and verification_tools
                        )
                    )
                    if (retry_quotes or over_limit) and not quote_retry:
                        quote_retry = True
                        last_content = ""
                        if retry_quotes:
                            log(event="quote_retry", quotes=misses[:5])
                        if missing_requested_quote and verification_tools:
                            log(event="quote_request_retry")
                        if over_limit:
                            log(
                                event="length_retry",
                                chars=len(answer),
                                limit=answer_limit,
                            )
                        parts: list[str] = []
                        if retry_quotes:
                            parts.append(
                                "以下引文没有在本地原文中找到：\n"
                                + "\n".join(
                                    f"- “{quote[:120]}”"
                                    for quote in misses[:5]
                                )
                            )
                        if missing_requested_quote and verification_tools:
                            parts.append(
                                "用户点名要原文/原句/引用，但回答里没有引号"
                                "原文。请先用 read_chapter 读包含该句的完整"
                                "段落，再引用至少一句原文；找不到就明确说"
                                "找不到，不要用转述冒充原文。"
                            )
                        if over_limit:
                            parts.append(
                                f"回答约 {len(answer)} 字，超过用户要求的 "
                                f"{answer_limit} 字。先删重复和次要修饰，保留用户"
                                f"点名的条目和最关键的证据；若保留证据必须略超 "
                                f"{answer_limit} 字，允许略超并在结尾说明原因，"
                                "不要删证据，也不要新增内容。"
                            )
                        parts.append(
                            "请重写回答：保持原回答的判断、立场和段落结构；"
                            "只修正引文、长度或未核内容，不要换人、不要换结论。"
                            "只保留工具能查到的原文；"
                            "没有原文依据的引号改成转述或“我记得，待核”。"
                            "重写时不要引入任何新的引号原句；新写的每一句"
                            "引文都必须来自本轮工具结果，否则改成转述。"
                            "不要新增未核对的事实。"
                            "不要在回答里解释这次校对或重试过程，"
                            "直接给读者最终回答。"
                        )
                        messages.append(
                            {"role": "assistant", "content": answer}
                        )
                        messages.append(
                            {"role": "user", "content": "\n\n".join(parts)}
                        )
                        continue
                    if misses:
                        log(event="quote_unverified", quotes=misses[:5])
                        answer = self._mark_unverified_quotes(answer, misses)
                    if (
                        requested_quote_unverified
                        and answer
                        and "没找到可直接引用" not in answer
                        and "没在原文里核到" not in answer
                    ):
                        answer = (
                            answer.rstrip()
                            + "\n\n（这轮没找到可直接引用的原句，"
                            "以上是转述。）"
                        )
                    last_content = answer
                    return finish(answer, "ok")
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

            step_ask: dict[str, Any] | None = None
            allowed_tools = {
                str(schema.get("function", {}).get("name"))
                for schema in active_tools
            }
            known_tools = {
                str(schema.get("function", {}).get("name"))
                for schema in self.tool_schemas
            }
            for call_index, call in enumerate(response.tool_calls, 1):
                args = parse_tool_arguments(call.arguments)
                log(event="tool_start", step=step, tool=call.name, args=args)
                process_id = f"tool-{step}-{call_index}"
                start_process(
                    process_id,
                    "tool",
                    self._tool_label(call.name, args),
                    self._tool_detail(call.name, args),
                )
                tool_started = time.monotonic()
                args_for_exec = args
                read_hint_note = ""
                if quote_mode and call.name == "read_chapter":
                    chapter = int(args.get("chapter", 0) or 0)
                    start = int(args.get("start", 1) or 1)
                    requested_end = int(args.get("end", 0) or 0)
                    hints = search_hints.get(chapter, [])
                    if hints:
                        latest = max(hint[3] for hint in hints)
                        current = [
                            hint for hint in hints if hint[3] == latest
                        ]

                        def _hint_distance(
                            hint: tuple[int, int, int, int],
                        ) -> int:
                            return abs(start - hint[0])

                        best = min(current, key=_hint_distance)
                        contains_hit = bool(
                            requested_end
                            and start - 10 <= best[0] <= requested_end + 10
                        )
                        chapter_start_read = bool(
                            start <= 5
                            and (
                                not requested_end
                                or requested_end <= 100
                            )
                            and not _START_REQUEST_RE.search(question)
                        )
                        if (
                            not _START_REQUEST_RE.search(question)
                            and (
                                chapter_start_read
                                or _hint_distance(best) > 5
                            )
                            and not contains_hit
                            and not any(
                                low <= best[0] <= high
                                for low, high in read_ranges.get(chapter, [])
                            )
                        ):
                            new_start = max(1, best[0] - 20)
                            new_end = min(
                                max(
                                    best[0] + 40,
                                    requested_end or best[2],
                                ),
                                new_start + 120,
                            )
                            args_for_exec = {
                                **args,
                                "start": new_start,
                                "end": new_end,
                            }
                            read_hint_note = (
                                f"已按搜索命中位置读第 {chapter} 章"
                                f"第 {new_start}–{new_end} 行"
                            )
                            log(
                                event="read_hint_override",
                                chapter=chapter,
                                requested_start=start,
                                requested_end=requested_end,
                                hit_line=best[0],
                                start=new_start,
                                end=new_end,
                                search_seq=best[3],
                            )
                if usage.tool_calls >= tool_limit:
                    observation = {
                        "available": False,
                        "blocked": True,
                        "note": (
                            "本轮工具调用已达上限；请用已有证据直接回答，"
                            "不要再调用工具。"
                        ),
                    }
                elif call.name not in allowed_tools:
                    if call.name not in known_tools:
                        note = (
                            f"没有名为 {call.name} 的工具。可用工具："
                            + "、".join(sorted(allowed_tools))
                            + "。请改名后重试，或直接回答。"
                        )
                    else:
                        note = (
                            f"{call.name} 本轮已关闭；请用剩余工具，"
                            "或直接基于已有证据回答。"
                        )
                    observation = {
                        "available": False,
                        "blocked": True,
                        "note": note,
                    }
                else:
                    usage.tool_calls += 1
                    if first_appearance and call.name == "search_text":
                        first_appearance_searched = True
                    elif (
                        first_appearance
                        and call.name == "read_chapter"
                        and first_appearance_searched
                    ):
                        first_appearance_read = True
                    observation = tools.execute(call.name, args_for_exec)
                    if call.name == "read_chapter" and isinstance(
                        observation, dict
                    ):
                        read_chapter_no = int(
                            args_for_exec.get("chapter", 0) or 0
                        )
                        actual_start = int(
                            observation.get(
                                "start",
                                args_for_exec.get("start", 1),
                            )
                            or 1
                        )
                        actual_end = int(
                            observation.get("end", actual_start)
                            or actual_start
                        )
                        if read_chapter_no:
                            read_ranges.setdefault(
                                read_chapter_no, []
                            ).append((actual_start, actual_end))
                    if read_hint_note and isinstance(observation, dict):
                        observation = {
                            **observation,
                            "note": read_hint_note,
                        }
                    if (
                        quote_mode
                        and call.name == "search_text"
                        and isinstance(observation, dict)
                    ):
                        search_seq += 1
                        # Only the latest search's hit windows are relevant;
                        # stale hints from an earlier broad query must not
                        # redirect a later read.
                        search_hints.clear()
                        for hit in observation.get("hits", []):
                            hint = (
                                hit.get("read_hint")
                                if isinstance(hit, dict)
                                else None
                            )
                            if not isinstance(hint, dict):
                                continue
                            hint_chapter = int(
                                hint.get("chapter", 0) or 0
                            )
                            hint_line = int(hint.get("line", 0) or 0)
                            hint_start = int(hint.get("start", 0) or 0)
                            hint_end = int(hint.get("end", 0) or 0)
                            if (
                                hint_chapter
                                and hint_line
                                and hint_start
                                and hint_end
                            ):
                                search_hints.setdefault(
                                    hint_chapter, []
                                ).append(
                                    (
                                        hint_line,
                                        hint_start,
                                        hint_end,
                                        search_seq,
                                    )
                                )
                    elif (
                        call.name == "search_text"
                        and isinstance(observation, dict)
                    ):
                        # Keep read_hint as a quote-mode affordance only; it is
                        # noise for ordinary search turns.
                        observation = {
                            **observation,
                            "hits": [
                                {
                                    key: value
                                    for key, value in hit.items()
                                    if key != "read_hint"
                                }
                                if isinstance(hit, dict)
                                else hit
                                for hit in observation.get("hits", [])
                            ],
                        }
                observed_spans.extend(
                    spans_from_observation(
                        call.name,
                        args_for_exec,
                        observation,
                    )
                )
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
                detail, status = self._tool_result(call.name, observation)
                end_process(process_id, detail, status=status)
                trace.append(
                    {
                        "tool": call.name,
                        "args": args_for_exec,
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
                    question=str(step_ask.get("question", "")),
                )
                start_process(
                    "ask",
                    "note",
                    "想问你一件事",
                    str(step_ask.get("question", "")),
                )
                end_process("ask", "等你回答")
                result = finish("", "ask")
                result.ask = step_ask
                question_text = str(step_ask.get("question", "")).strip()
                if question_text:
                    result.history = [
                        *result.history,
                        {"role": "assistant", "content": question_text},
                    ]
                return result

            tool_compaction = self._compact_tool_messages(messages)
            if tool_compaction:
                log(event="tool_result_compacted", **tool_compaction)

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
            reads_total += reads
            if reads_total >= 3 and not read_nudged and not force_next:
                read_nudged = True
                active_tools = [
                    schema
                    for schema in active_tools
                    if schema.get("function", {}).get("name") != "research"
                ]
                log(
                    event="tool_nudge",
                    reason="reads_without_answer",
                    reads=reads_total,
                    disabled=["research"],
                )
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"你已经读了 {reads_total} 段原文。证据够就"
                            "直接回答；不要再读同一章，缺什么就在回答里"
                            "说没查到。"
                        ),
                    }
                )
            if reads_total >= 5 and not force_next:
                force_next = True
                log(
                    event="tool_force",
                    reason="read_budget",
                    reads=reads_total,
                )
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "本轮已经读了 5 段原文，不能再调用工具。"
                            "请基于已读内容直接回答；不确定的地方明说。"
                        ),
                    }
                )
            if searches_since_read >= 2 and not search_nudged and not force_next:
                search_nudged = True
                disabled = {"search_text", "stats"}
                active_tools = [
                    schema
                    for schema in active_tools
                    if schema.get("function", {}).get("name") not in disabled
                ]
                log(
                    event="tool_nudge",
                    reason="search_without_read",
                    searches=searches_since_read,
                    disabled=sorted(disabled),
                )
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "你已经泛搜了 2 次。search_text/stats 暂时关闭；"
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

    @staticmethod
    def _tool_label(name: str, args: dict[str, Any]) -> str:
        if name == "search_text":
            pattern = str(args.get("pattern", "")).strip()
            return f"在找“{pattern}”" if pattern else "在找原文"
        if name == "read_chapter":
            chapter = args.get("chapter")
            return f"在翻第 {chapter} 章" if chapter else "在翻原文"
        if name == "list_chapters":
            return "在看目录"
        if name == "stats":
            return "在数一数"
        if name == "book_memory":
            return "在翻章节卡"
        if name == "wiki_search":
            query = str(args.get("query", "")).strip()
            return f"在翻知识库“{query}”" if query else "在翻知识库"
        if name == "wiki_get":
            return "在展开知识条目"
        if name == "web_search":
            return "在查书外资料"
        if name == "research":
            return "在串几条线索"
        if name == "ask_user":
            return "想问你一件事"
        if name == "update_reading_profile":
            return "记一下你的偏好"
        return f"在用 {name}"

    @staticmethod
    def _tool_detail(name: str, args: dict[str, Any]) -> str:
        if name == "search_text":
            chapter = args.get("chapter")
            return (
                f"只在第 {chapter} 章找"
                if chapter
                else "先从全书里找"
            )
        if name == "read_chapter":
            start = args.get("start")
            end = args.get("end")
            if start and end:
                return f"第 {start}–{end} 行"
            if start:
                return f"从第 {start} 行读起"
        return ""

    @staticmethod
    def _tool_result(
        name: str,
        observation: Any,
    ) -> tuple[str, str]:
        if not isinstance(observation, dict):
            return "查完了", "done"
        if observation.get("blocked"):
            return "这个工具本轮已关闭", "done"
        if observation.get("error"):
            return f"没查成：{observation['error']}", "error"
        if name == "search_text":
            total = int(observation.get("total", 0) or 0)
            hits = observation.get("hits")
            count = len(hits) if isinstance(hits, list) else 0
            suffix = "（已截断）" if observation.get("truncated") else ""
            return f"找到 {total} 处，带回 {count} 条{suffix}", "done"
        if name == "read_chapter":
            chapter = observation.get("chapter")
            start = observation.get("start")
            end = observation.get("end")
            if chapter and start:
                suffix = "（已截断）" if observation.get("truncated") else ""
                return (
                    f"读完第 {chapter} 章，第 {start}–{end} 行{suffix}",
                    "done",
                )
            return "读完了", "done"
        if name == "list_chapters":
            chapters = observation.get("chapters")
            return (
                f"看到 {len(chapters)} 节"
                if isinstance(chapters, list)
                else "目录看完了"
            ), "done"
        if name == "stats":
            total = int(observation.get("total", 0) or 0)
            rows = observation.get("by_chapter")
            chapters = len(rows) if isinstance(rows, list) else 0
            return f"命中 {total} 次，分布在 {chapters} 章", "done"
        if name == "book_memory":
            if observation.get("available") is False:
                return "这本书没有卡片，改查原文", "done"
            results = observation.get("results")
            return (
                f"查到 {len(results)} 条"
                if isinstance(results, list)
                else "人物卡看完了"
            ), "done"
        if name == "research":
            status = str(observation.get("status", ""))
            return f"子 Agent 回来了（{status or '完成'}）", "done"
        if name == "wiki_search":
            if observation.get("available") is False:
                return "知识库没有这条线索，改查原文", "done"
            results = observation.get("results")
            return (
                f"找到 {len(results)} 条知识"
                if isinstance(results, list)
                else "知识库查完了"
            ), "done"
        if name == "wiki_get":
            if observation.get("available") is False:
                return "条目没展开，改查原文", "done"
            return "展开了一条知识", "done"
        if name == "update_reading_profile":
            if observation.get("updated"):
                return (
                    f"记下了，档案 v{observation.get('version', '?')}",
                    "done",
                )
            return str(observation.get("note") or "这条没写进档案"), "done"
        if name == "ask_user":
            return "等你回答", "done"
        if name == "web_search":
            sources = observation.get("sources")
            count = len(sources) if isinstance(sources, list) else 0
            return f"找到 {count} 条书外来源", "done"
        return "查完了", "done"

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
            max_steps=8,
            max_tool_calls=6,
            time_budget_s=90.0,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
            budget=self.budget,
            token_calibration=self.estimator.calibration,
            reading_prior=self.reading_prior,
            reading_prior_id=self.reading_prior_id,
            client=self.client,
            book_title=self.book_title,
            profile=self.profile,
            memory_root=self.memory_root,
            knowledge=self.knowledge,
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
            max_tool_calls=24,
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
            out["text"] = text[:4000] + ("..." if len(text) > 4000 else "")
        if isinstance(out.get("brief"), str):
            brief = out["brief"]
            out["brief"] = brief[:4000] + ("..." if len(brief) > 4000 else "")
        return out

    def _compact_tool_messages(
        self,
        messages: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        indices = [
            index
            for index, message in enumerate(messages)
            if message.get("role") == "tool"
        ]
        if not indices:
            return None
        sizes = {
            index: self.estimator.estimate_message(messages[index])
            for index in indices
        }
        total_before = sum(sizes.values())
        budget = self.budget.tool_result_tokens
        if total_before <= budget:
            return None
        total = total_before
        compacted = 0
        # 最近的工具结果往往是模型当前正在用的证据，保持完整。
        protected = set(indices[-2:])
        for index in indices:
            if total <= budget:
                break
            if index in protected:
                continue
            content = messages[index].get("content")
            if not isinstance(content, str) or len(content) <= 1200:
                continue
            try:
                observation = json.loads(content)
            except json.JSONDecodeError:
                messages[index]["content"] = content[:1200] + "...[旧观察已压缩]"
            else:
                if not isinstance(observation, dict):
                    continue
                shrunk = self._shrink_observation(observation)
                if shrunk is None:
                    continue
                observation["compacted"] = True
                messages[index]["content"] = json.dumps(
                    observation, ensure_ascii=False
                )
            after = self.estimator.estimate_message(messages[index])
            total -= max(0, sizes[index] - after)
            sizes[index] = after
            compacted += 1
        return {
            "before_tokens": total_before,
            "after_tokens": total,
            "budget_tokens": budget,
            "compacted_messages": compacted,
        }

    @staticmethod
    def _shrink_observation(
        observation: dict[str, Any],
        *,
        text_limit: int = 1200,
        list_limit: int = 20,
    ) -> dict[str, Any] | None:
        """把一条 observation 里超长的字符串/数组字段压到预算内。

        返回 None 表示这条没有可压缩的字段。
        """
        changed = False
        for key, value in list(observation.items()):
            if isinstance(value, str) and len(value) > text_limit:
                observation[key] = value[:text_limit] + "...[旧观察已压缩]"
                changed = True
            elif isinstance(value, list) and len(value) > list_limit:
                observation[key] = value[:list_limit]
                changed = True
            elif isinstance(value, dict):
                nested = BookFriendAgent._shrink_observation(
                    value,
                    text_limit=text_limit,
                    list_limit=list_limit,
                )
                if nested is not None:
                    observation[key] = nested
                    changed = True
        return observation if changed else None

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
        observed_spans: list[EvidenceSpan] | None = None,
    ) -> QuestionResult:
        if verify and answer and not _is_refusal(answer):
            trace.append(
                {
                    "ts_ms": int((time.monotonic() - started) * 1000),
                    "event": "verify_start",
                }
            )
            try:
                verifier = AnswerVerifier(self.client, tools, usage)
                verification = verifier.verify(question, answer)
                corrected = str(
                    verification.get("corrected_answer", "")
                ).strip()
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
            except Exception as exc:  # noqa: BLE001 - verification is best-effort
                trace.append(
                    {
                        "ts_ms": int((time.monotonic() - started) * 1000),
                        "event": "verify_error",
                        "error": f"{type(exc).__name__}: {exc}"[:300],
                    }
                )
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
            and getattr(self, "book", None) is not None
            and "暂不作为原文引用" not in answer
        ):
            misses = self._unverified_quotes(answer, observed_spans)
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
            if self._last_recalled_quotes:
                trace.append(
                    {
                        "ts_ms": int((time.monotonic() - started) * 1000),
                        "event": "quote_recalled",
                        "stage": "finalize",
                        "quotes": self._last_recalled_quotes[:5],
                    }
                )
                if "按记忆保留" not in answer:
                    answer = (
                        answer.rstrip()
                        + "\n\n（有引文本轮没有回读到原句，按记忆保留。）"
                    )
        answer = self._dedupe_paragraphs(answer)
        if (
            claim_check
            and answer
            and getattr(self, "book", None) is not None
        ):
            try:
                checker = ClaimChecker(
                    self.client,
                    self.book,
                    usage,
                    memory_root=getattr(self, "memory_root", None),
                )
                claims = checker.check(answer, max_claims=8)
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
            except Exception as exc:  # noqa: BLE001 - claim check is best-effort
                trace.append(
                    {
                        "ts_ms": int((time.monotonic() - started) * 1000),
                        "event": "claim_check_error",
                        "error": f"{type(exc).__name__}: {exc}"[:300],
                    }
                )
        result = self._result(question, answer, status, started, usage, trace, error)
        result.observed_spans = len(observed_spans or [])
        if answer and observed_spans:
            marked = mark_quoted(
                observed_spans,
                self.extract_quoted_texts(answer, min_len=8),
            )
            selected = rank_spans_for_answer(marked, answer, limit=12)
            result.citations = citations_from_spans(
                selected,
                text_limit=500,
            )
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
        history: list[dict[str, Any]],
        usage: Usage,
        *,
        system_prompt: str,
        force: bool = False,
        memory_anchors: dict[str, list[str]] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        request_messages = [
            {"role": "system", "content": system_prompt},
            *history,
        ]
        before_raw = self.estimator.raw_request(
            request_messages, tools=self.tool_schemas
        )
        before_tokens = self.estimator.adjust(before_raw)
        if not force and before_tokens <= self.budget.compact_trigger_tokens:
            return list(history), None
        summaries = [
            message for message in history if self._is_summary_message(message)
        ]
        rest = [
            message for message in history if not self._is_summary_message(message)
        ]
        if not rest:
            return list(history), None
        keep_budget = self.budget.keep_recent_tokens
        keep_start = len(rest)
        used = 0
        while keep_start > 0:
            candidate = rest[keep_start - 1]
            size = self.estimator.estimate_message(candidate)
            if used + size > keep_budget and keep_start < len(rest):
                break
            used += size
            keep_start -= 1
        if keep_start == 0:
            return list(history), None
        while keep_start > 0 and rest[keep_start].get("role") != "user":
            keep_start -= 1
        old_messages = rest[:keep_start]
        if not old_messages and not summaries:
            return list(history), None
        keep = rest[keep_start:]
        old = [*summaries, *old_messages]
        summary, mode, error, summary_meta = self._summarize(old, usage)
        label = "手动压缩" if force else "自动压缩"
        selected_anchors = self._select_memory_anchors(
            old_messages,
            memory_anchors,
        )
        anchor_block = self._format_memory_anchors(selected_anchors)
        summary_content = (
            f"[早期对话摘要，{label}；具体原文可用工具重查]\n" + summary
        )
        if anchor_block:
            summary_content += "\n\n" + anchor_block
        summary_message = {
            "role": "system",
            "content": summary_content,
        }
        compacted_history = [summary_message, *keep]
        after_raw = self.estimator.raw_request(
            [
                {"role": "system", "content": system_prompt},
                *compacted_history,
            ],
            tools=self.tool_schemas,
        )
        after_tokens = self.estimator.adjust(after_raw)
        return (
            compacted_history,
            {
                "before_tokens": before_tokens,
                "after_tokens": after_tokens,
                "before_chars": self._context_chars(request_messages),
                "after_chars": self._context_chars(
                    [
                        {"role": "system", "content": system_prompt},
                        *compacted_history,
                    ]
                ),
                "dropped_messages": len(old_messages),
                "folded_summaries": len(summaries),
                "kept_messages": len(keep),
                "covered_turns": sum(
                    1
                    for message in old_messages
                    if message.get("role") == "user"
                ),
                "manual": force,
                "over_budget": after_tokens > self.budget.compact_trigger_tokens,
                "mode": mode,
                "summary_chars": len(summary),
                "summary_tokens": self.estimator.estimate_text(summary),
                "summary": summary,
                "memory_anchor_lines": (
                    anchor_block.count("\n") if anchor_block else 0
                ),
                "memory_anchor_chars": len(anchor_block),
                "anchor_estimated_tokens": self.estimator.estimate_text(
                    anchor_block
                ),
                "error": error,
                **summary_meta,
            },
        )

    def _summarize(
        self,
        messages: list[dict[str, Any]],
        usage: Usage,
    ) -> tuple[str, str, str, dict[str, Any]]:
        started = time.monotonic()
        transcript = self._transcript(messages)
        if not transcript.strip():
            return (
                self._fallback_summary(messages),
                "fallback",
                "没有可压缩内容",
                {"summary_elapsed_ms": 0},
            )
        summary_messages = [
            {"role": "system", "content": _SUMMARY_PROMPT},
            {"role": "user", "content": transcript},
        ]
        summary_raw = self.estimator.raw_request(summary_messages)
        try:
            response = self.client.chat(
                summary_messages,
                temperature=0.2,
                max_tokens=self.budget.compaction_summary_tokens,
            )
            usage.add(response)
            self.estimator.observe(summary_raw, response.prompt_tokens)
            summary = response.content.strip()
            meta = {
                "summary_elapsed_ms": int((time.monotonic() - started) * 1000),
                "summary_prompt_tokens": response.prompt_tokens,
                "summary_completion_tokens": response.completion_tokens,
                "summary_prompt_estimate_tokens": self.estimator.adjust(
                    summary_raw
                ),
                "summary_input_chars": len(transcript),
            }
            if summary and not _is_refusal(summary):
                return self._trim_summary(summary), "model", "", meta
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
        max_chars: int = 400_000,
        per_message: int = 20_000,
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
    def _select_memory_anchors(
        old_messages: list[dict[str, Any]],
        anchors_by_question: dict[str, list[str]] | None,
    ) -> list[str]:
        if not anchors_by_question:
            return []
        selected: list[str] = []
        matched = False
        for message in old_messages:
            if message.get("role") != "user":
                continue
            question = " ".join(
                str(message.get("content") or "").split()
            )
            lines = anchors_by_question.get(question)
            if not lines:
                continue
            matched = True
            selected.extend(lines)
        if matched:
            return selected
        for lines in anchors_by_question.values():
            selected.extend(lines)
        return selected

    @staticmethod
    def _format_memory_anchors(anchors: list[str] | None) -> str:
        if not anchors:
            return ""
        lines: list[str] = []
        total = 0
        for raw in anchors:
            line = " ".join(str(raw or "").split())
            if not line:
                continue
            if not line.startswith("- "):
                line = "- " + line
            if len(line) > 120:
                line = line[:119] + "…"
            if lines and total + len(line) + 1 > 800:
                break
            lines.append(line)
            total += len(line) + 1
            if len(lines) >= 8:
                break
        if not lines:
            return ""
        return "[记忆锚点]\n" + "\n".join(lines)

    def _trim_summary(self, summary: str) -> str:
        limit = max(1000, self.budget.compaction_summary_tokens)
        if len(summary) <= limit:
            return summary
        return summary[:limit] + "\n...[摘要已截断]"

    def _fallback_summary(self, messages: list[dict[str, Any]]) -> str:
        lines = ["[规则压缩]"]
        for message in messages:
            role = str(message.get("role") or "unknown")
            text = BookFriendAgent._message_text(message, limit=2000)
            if text:
                lines.append(f"{role}: {text}")
        return self._trim_summary("\n".join(lines))

    @staticmethod
    def _looks_like_raw_tool_call(answer: str) -> bool:
        return any(
            marker in answer
            for marker in ("<tool_call>", "<function=", "<parameter=")
        )

    @staticmethod
    def _has_half_phrase(answer: str) -> bool:
        return bool(_HALF_PHRASE_RE.search(answer))

    @staticmethod
    def _is_planning_only(answer: str) -> bool:
        """True for a short "let me read/search next" non-answer.

        Interleaved narration is allowed before tools, but a turn must not end
        with only a plan.  Keep this strict: a short judgment or a sentence
        with an actual conclusion is not planning.
        """

        head = " ".join(answer.split())
        if not head or len(head) > 80:
            return False
        if re.search(
            r"(?:是|应该是|我觉得|我认为|判断|因为|所以|不是|而是)",
            head,
        ):
            return False
        return bool(
            re.search(
                r"(?:再|先|让我|我)?(?:读|查|看|翻|确认|核对|定位)"
                r"(?:一下|一遍|这|那|第|章|页|原文|末尾|开头)?",
                head,
            )
        )

    @classmethod
    def extract_quote_candidates(cls, answer: str) -> list[str]:
        out: list[str] = []
        for match in _QUOTE_RE.finditer(answer):
            quote = cls._quote_candidate(answer, match)
            if quote and quote not in out:
                out.append(quote)
        for match in _UNQUOTED_SOURCE_RE.finditer(answer):
            quote = match.group(1).strip()
            if quote and quote not in out:
                out.append(quote)
        return out

    @classmethod
    def extract_quoted_texts(
        cls,
        answer: str,
        *,
        min_len: int = 12,
    ) -> list[str]:
        """All paired quotes, without requiring a nearby attribution cue.

        Used only to anchor citations to observed text; verification still uses
        `extract_quote_candidates`, which is deliberately stricter.  Citation
        anchoring accepts shorter phrases than the “user asked for a full
        sentence” guard.
        """

        out: list[str] = []
        for match in _QUOTE_RE.finditer(answer):
            quote = match.group(1).strip()
            if not (min_len <= len(quote) <= 200):
                continue
            if quote not in out:
                out.append(quote)
        return out

    @staticmethod
    def _has_citation(answer: str) -> bool:
        if re.search(r"第\s*\d+\s*章", answer):
            return True
        if _UNQUOTED_SOURCE_RE.search(answer):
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
        if not quote or len(quote) > 200:
            return None
        if len(quote) < 12 and not allow_short_speech:
            return None
        if quote[0] in "。，！？；：、…—":
            return None
        if "\n" in quote or "**" in quote or '"' in quote:
            return None
        if quote.count("。") + quote.count("！") + quote.count("？") > 3:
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
                "非原文",
                "非引文",
                "没在原文",
                "未在原文",
                "不在原文",
                "没核到",
                "待核",
                "我的印象",
                "我的概括",
                "我的判断",
                "只是判断",
                "只是转述",
                "换句话说",
                "上一条",
                "上一轮",
            )
        ):
            return None
        prefix = answer[max(0, match.start() - 80) : match.start()]
        cut = max(prefix.rfind(char) for char in "“\"「”」")
        if cut >= 0:
            prefix = prefix[cut + 1 :]
        # Keep only the current sentence: a cue from an earlier sentence must
        # not make an unrelated quote look sourced.
        for separator in "。！？!?；;":
            boundary = prefix.rfind(separator)
            if boundary >= 0:
                prefix = prefix[boundary + 1 :]
        prefix = prefix[-60:]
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
        # read_chapter returns numbered lines; strip the prefixes so a quote
        # spanning adjacent lines can still be matched continuously.
        text = re.sub(r"(?m)^\s*\d+\t", "", text)
        return "".join(text.split()).translate(_QUOTE_MARKS)

    @staticmethod
    def _quote_is_disclaimed(answer: str, quote: str) -> bool:
        """True when the answer itself says this quote is not verified text.

        A reader-facing answer may mention a famous line and explicitly say
        "this is not in the uploaded text".  That is honest, not a citation,
        so it must not trigger another rewrite or a duplicate warning note.
        """

        variants = {
            quote,
            quote.strip("“”\"「」『』 "),
        }
        for variant in variants:
            if not variant:
                continue
            start = 0
            while True:
                index = answer.find(variant, start)
                if index < 0:
                    break
                # Do not inspect the quote body itself: a character may say
                # "我找不到她" inside a perfectly valid quotation.
                window = (
                    answer[max(0, index - 60) : index]
                    + answer[
                        index + len(variant) : index + len(variant) + 120
                    ]
                )
                if any(
                    marker in window for marker in _DISCLAIM_MARKERS
                ):
                    return True
                start = index + len(variant)
        return False

    def _unverified_quotes(
        self,
        answer: str,
        observed_spans: list[EvidenceSpan] | None = None,
    ) -> list[str]:
        candidates: list[str] = []
        seen: set[str] = set()
        for match in _QUOTE_RE.finditer(answer):
            quote = self._quote_candidate(answer, match)
            if quote is None or quote in seen:
                continue
            seen.add(quote)
            candidates.append(quote)
        for match in _QUOTE_RE.finditer(answer):
            quote = self._quote_candidate(
                answer,
                match,
                allow_short_speech=True,
            )
            if (
                quote is None
                or len(quote) < 4
                or len(quote) >= 12
                or quote in seen
            ):
                continue
            seen.add(quote)
            candidates.append(quote)
        for match in _UNQUOTED_SOURCE_RE.finditer(answer):
            quote = match.group(1).strip()
            if quote and quote not in seen:
                seen.add(quote)
                candidates.append(quote)
        if not candidates:
            self._last_recalled_quotes = []
            return []

        observed_span_texts = [
            self._normalize_quote(span.text)
            for span in (observed_spans or [])
        ]
        observed_span_loose = [
            normalize_quote_loose(span.text)
            for span in (observed_spans or [])
        ]

        def part_in(part: str, haystack: str, loose: str) -> bool:
            normalized = self._normalize_quote(part)
            if normalized and normalized in haystack:
                return True
            loose_part = normalize_quote_loose(part)
            return bool(loose_part) and loose_part in loose

        def contained(
            parts: list[str],
            haystack: str,
            haystack_loose: str,
        ) -> bool:
            return bool(haystack) and all(
                part_in(part, haystack, haystack_loose) for part in parts
            )

        def quote_parts(quote: str) -> list[str]:
            parts = [
                part
                for part in re.split(r"……|…|\.\.\.", quote)
                if len("".join(part.split())) >= 8
            ]
            return parts or [quote]

        def contained_in_observed(quote: str) -> bool:
            parts = quote_parts(quote)
            if len(parts) > 1:
                # An ellipsis explicitly marks a composite quote; each part
                # may come from a different observed span.
                return all(
                    any(
                        part_in(part, text, loose)
                        for text, loose in zip(
                            observed_span_texts,
                            observed_span_loose,
                        )
                    )
                    for part in parts
                )
            # A continuous quote must live in one observed span, not be
            # stitched together across chapters/tools.
            return any(
                part_in(parts[0], text, loose)
                for text, loose in zip(
                    observed_span_texts,
                    observed_span_loose,
                )
            )

        unresolved = [
            quote
            for quote in candidates
            if not contained_in_observed(quote)
            and not self._quote_is_disclaimed(answer, quote)
        ]
        if not unresolved:
            self._last_recalled_quotes = []
            return []

        # Only load the full corpus when a quote was not present in this
        # turn's observed spans.  Most answers never reach this branch.
        text = getattr(self.book, "_normalized_full_text", None)
        if text is None:
            text = self._normalize_quote(self.book.full_text())
            setattr(self.book, "_normalized_full_text", text)
        text_loose = getattr(
            self.book,
            "_normalized_full_text_loose",
            None,
        )
        if text_loose is None:
            text_loose = normalize_quote_loose(self.book.full_text())
            setattr(self.book, "_normalized_full_text_loose", text_loose)
        self._quote_corpus = text

        misses: list[str] = []
        recalled: list[str] = []
        for quote in unresolved:
            # A quote is verified when it appears in text the model actually
            # read this turn.  If it only exists elsewhere in the book, it is
            # "recalled": real, but not tool-grounded.  Keep it rather than
            # deleting a correct quote; the UI/trace can show the difference.
            if contained(quote_parts(quote), text, text_loose):
                recalled.append(quote)
                continue
            misses.append(quote)
        self._last_recalled_quotes = recalled
        return misses

    def _quote_is_observed(
        self,
        quote: str,
        observed_spans: list[EvidenceSpan],
    ) -> bool:
        parts = [
            self._normalize_quote(part)
            for part in re.split(r"……|…|\.\.\.", quote)
            if len(self._normalize_quote(part)) >= 8
        ] or [self._normalize_quote(quote)]
        texts = [
            self._normalize_quote(span.text) for span in observed_spans
        ]
        loose_texts = [
            normalize_quote_loose(span.text) for span in observed_spans
        ]

        def found(part: str) -> bool:
            if any(part in text for text in texts):
                return True
            loose_part = normalize_quote_loose(part)
            return bool(loose_part) and any(
                loose_part in text for text in loose_texts
            )

        if len(parts) > 1:
            return all(found(part) for part in parts)
        return found(parts[0])

    def _short_quote_answer(
        self,
        answer: str,
        observed_spans: list[EvidenceSpan],
        limit: int,
    ) -> str:
        """Deterministically keep one quote verified in this turn's reads."""
        quotes = [
            quote
            for quote in self.extract_quoted_texts(answer, min_len=8)
            if self._quote_is_observed(quote, observed_spans)
        ]
        if not quotes:
            return ""
        fitting = [quote for quote in quotes if len(quote) <= limit]
        quote = (
            max(fitting, key=len)
            if fitting
            else min(quotes, key=len)
        )
        normalized = self._normalize_quote(quote)
        title = ""
        for span in observed_spans:
            if normalized in self._normalize_quote(span.text):
                title = span.title
                break
        candidate = f"“{quote}”" + (f"（{title}）" if title else "")
        if len(candidate) > limit:
            return f"“{quote}”"
        return candidate

    @staticmethod
    def _mark_unverified_quotes(answer: str, misses: list[str]) -> str:
        """Turn unverified quotes into plain text with a local caveat.

        A trailing list of quote fragments reads like a system note.  Putting
        the caveat next to the sentence keeps the answer conversational while
        still telling the reader that the line is a paraphrase, not source
        text.
        """

        marked = answer
        inserted = 0
        for quote in misses:
            replaced = False
            for left, right in (
                ("“", "”"),
                ('"', '"'),
                ("「", "」"),
                ("『", "』"),
            ):
                target = f"{left}{quote}{right}"
                if target in marked:
                    marked = marked.replace(
                        target,
                        f"{quote}（这句我没在原文里核到）",
                        1,
                    )
                    replaced = True
                    break
            if not replaced and quote in marked:
                marked = marked.replace(
                    quote,
                    f"{quote}（这句我没在原文里核到）",
                    1,
                )
                replaced = True
            if replaced:
                inserted += 1
        return marked if inserted else answer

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

    def _request_tokens(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
    ) -> int:
        return self.estimator.estimate_request(messages, tools=tools)

    def _observe_usage(self, raw_estimate: float, response: Any) -> float:
        actual = int(getattr(response, "prompt_tokens", 0) or 0)
        if actual > 0 and raw_estimate > 0:
            self.estimator.observe(raw_estimate, actual)
        return round(self.estimator.calibration, 4)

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
