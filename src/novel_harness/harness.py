from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .book import Book
from .config import ModelSpec, ProviderConfig
from .llm import ChatClient, LLMResponse, ToolCall, web_search_tools
from .prompts import build_local_messages, build_web_messages
from .tools import LOCAL_TOOL_SCHEMAS, ToolExecutor

_URL_RE = re.compile(r"https?://[^\s)\]}>\"']+")


class RunLogger:
    def __init__(
        self,
        run_dir: Path,
        run_id: str,
        model_alias: str,
        model_id: str,
        provider: str,
    ):
        run_dir.mkdir(parents=True, exist_ok=True)
        self.run_dir = run_dir
        self.run_id = run_id
        self.model_alias = model_alias
        self.model_id = model_id
        self.provider = provider
        self._events = open(run_dir / "events.jsonl", "a", encoding="utf-8")
        self._transcript = open(run_dir / "transcript.md", "a", encoding="utf-8")

    def event(self, **fields: Any) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "model": self.model_alias,
            **fields,
        }
        self._events.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._events.flush()

    def transcript(self, text: str) -> None:
        self._transcript.write(text)
        self._transcript.flush()

    def save_result(self, result: dict[str, Any]) -> None:
        (self.run_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def close(self) -> None:
        self._events.close()
        self._transcript.close()


def _messages_digest(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            content_len = sum(
                len(str(part.get("text", "")))
                for part in content
                if isinstance(part, dict)
            )
        else:
            content_len = len(str(content or ""))
        out.append(
            {
                "role": message.get("role"),
                "chars": content_len,
                "tool_calls": len(message.get("tool_calls") or []),
            }
        )
    return out


def _tool_names(tools: list[dict[str, Any]] | None) -> list[str]:
    names = []
    for tool in tools or []:
        if tool.get("type") == "function":
            names.append(str((tool.get("function") or {}).get("name", "")))
        else:
            names.append(str(tool.get("name") or tool.get("type") or ""))
    return [name for name in names if name]


def _extract_sources(annotations: list[dict[str, Any]], content: str) -> list[dict[str, str]]:
    sources: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in annotations:
        url = str(item.get("url") or item.get("link") or "")
        title = str(item.get("title") or item.get("site_name") or "")
        snippet = str(item.get("summary") or item.get("snippet") or "")
        key = url or title
        if not key or key in seen:
            continue
        seen.add(key)
        sources.append({"url": url, "title": title, "snippet": snippet[:500]})
    if not sources:
        for url in _URL_RE.findall(content):
            if url not in seen:
                seen.add(url)
                sources.append({"url": url, "title": "", "snippet": ""})
    return sources


class Harness:
    def __init__(
        self,
        book: Book,
        model: ModelSpec,
        provider: ProviderConfig,
        run_dir: Path,
        run_id: str,
        *,
        max_steps: int = 100,
        max_tool_calls: int = 60,
        token_budget: int = 8_000_000,
        temperature: float = 0.3,
    ):
        self.book = book
        self.model = model
        self.provider = provider
        self.client = ChatClient(provider, model)
        self.executor = ToolExecutor(book)
        self.logger = RunLogger(
            run_dir, run_id, model.alias, model.model, provider.name
        )
        self.run_dir = run_dir
        self.run_id = run_id
        self.max_steps = max_steps
        self.max_tool_calls = max_tool_calls
        self.token_budget = token_budget
        self.temperature = temperature
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.tool_calls_made = 0
        self.started_at = time.monotonic()

    def _chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None,
        phase: str,
        tool_choice: str = "auto",
    ) -> LLMResponse:
        if self.prompt_tokens + self.completion_tokens >= self.token_budget:
            raise RuntimeError("token 预算耗尽")
        self.logger.event(
            event="llm_request",
            phase=phase,
            messages=_messages_digest(messages),
            tools=_tool_names(tools),
            max_tokens=self.provider.max_output_tokens,
        )
        response = self.client.chat(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            max_tokens=self.provider.max_output_tokens,
            temperature=self.temperature,
        )
        self.prompt_tokens += response.prompt_tokens
        self.completion_tokens += response.completion_tokens
        self.logger.event(
            event="llm_response",
            phase=phase,
            content=response.content[:4000],
            tool_calls=[
                {"name": call.name, "arguments": call.arguments[:2000]}
                for call in response.tool_calls
            ],
            annotations=response.annotations[:20],
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            finish_reason=response.finish_reason,
            usage=response.usage,
            latency_ms=response.latency_ms,
        )
        return response

    def _web_phase(
        self, question: str, context: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        messages = build_web_messages(question, context)
        tools = web_search_tools(self.provider.name)
        response = self._chat(messages, tools=tools, phase="web")
        brief = response.content.strip() or "（联网搜索未返回正文）"
        sources = _extract_sources(response.annotations, response.content)
        web_used = bool(
            sources
            or response.annotations
            or (response.usage.get("web_search_usage") if response.usage else None)
        )
        if not web_used:
            self.logger.event(event="web_search_unavailable", phase="web")
            brief += "\n\n[harness] 未检测到联网来源，后续不得伪造来源。"
        self.logger.event(
            event="web_result",
            phase="web",
            web_used=web_used,
            sources=sources,
            brief_chars=len(brief),
        )
        return {
            "question": question,
            "brief": brief,
            "sources": sources,
            "web_used": web_used,
            "tools": response.tool_calls,
            "usage": response.usage,
        }

    @staticmethod
    def _normalize_quote(text: str) -> str:
        text = re.sub(r"\s+", "", text)
        for char in "“”\"‘’'":
            text = text.replace(char, "")
        return text

    @classmethod
    def _quote_in_text(cls, quote: str, text: str) -> bool:
        normalized = cls._normalize_quote(text)
        fragments = re.split(r"……|…|\.{3,}", quote)
        min_len = 2 if len(fragments) > 1 else 4
        checked = 0
        for fragment in fragments:
            fragment = cls._normalize_quote(fragment)
            if len(fragment) < min_len:
                continue
            checked += 1
            if fragment not in normalized:
                return False
        return checked > 0

    def _validate_finish(
        self, args: dict[str, Any]
    ) -> tuple[list[str], list[dict[str, Any]]]:
        errors: list[str] = []
        answer = str(args.get("answer", "")).strip()
        evidence = str(args.get("evidence_level", "")).strip()
        raw_citations = args.get("citations")
        if not answer:
            errors.append("answer 为空")
        if evidence not in ("原著明说", "可推断", "主观"):
            errors.append("evidence_level 必须是 原著明说/可推断/主观")
        if not isinstance(raw_citations, list):
            errors.append("citations 必须是数组")
            raw_citations = []
        valid_chapters = {section.seq for section in self.book.chapters()}
        citations: list[dict[str, Any]] = []
        for index, item in enumerate(raw_citations):
            if not isinstance(item, dict):
                errors.append(f"citations[{index}] 不是对象")
                continue
            try:
                chapter = int(item.get("chapter"))
            except (TypeError, ValueError):
                errors.append(f"citations[{index}].chapter 不是整数")
                continue
            lines = str(item.get("lines", "")).strip()
            quote = str(item.get("quote", "")).strip()
            if chapter not in valid_chapters:
                errors.append(f"citations[{index}].chapter={chapter} 不存在")
            if not lines:
                errors.append(f"citations[{index}].lines 为空")
            if not quote:
                errors.append(f"citations[{index}].quote 为空")
            quote_verified = False
            if chapter in valid_chapters and quote:
                try:
                    section = self.book.section(chapter)
                    chapter_text = "\n".join(self.book.lines(section))
                    quote_verified = self._quote_in_text(quote, chapter_text)
                except Exception:
                    quote_verified = False
                if not quote_verified:
                    errors.append(
                        f"citations[{index}].quote 未在第 {chapter} 章原文中找到"
                    )
            citations.append(
                {
                    "chapter": chapter,
                    "lines": lines,
                    "quote": quote[:1000],
                    "valid_chapter": chapter in valid_chapters,
                    "quote_verified": quote_verified,
                }
            )
        if evidence != "主观" and not citations:
            errors.append("事实/推断回答至少需要一条 citation")
        if evidence == "主观" and "主观" not in answer:
            errors.append("evidence_level=主观 时，answer 必须明确包含“主观”")
        return errors, citations

    def _local_phase(
        self,
        question: str,
        web: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        messages = build_local_messages(
            question, web["brief"], web["sources"], context
        )
        phase_tool_calls = 0
        transcript_parts: list[str] = []
        for step in range(1, self.max_steps + 1):
            response = self._chat(
                messages,
                tools=LOCAL_TOOL_SCHEMAS,
                phase="local",
            )
            if response.tool_calls:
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
                    if call.name == "finish":
                        try:
                            args = json.loads(call.arguments or "{}")
                        except json.JSONDecodeError as exc:
                            errors = [f"finish 参数不是合法 JSON：{exc}"]
                            args = {}
                        else:
                            errors, citations = self._validate_finish(args)
                        if not errors:
                            result = {
                                "answer": str(args.get("answer", "")).strip(),
                                "citations": citations,
                                "evidence_level": str(
                                    args.get("evidence_level", "")
                                ).strip(),
                                "reason": str(args.get("reason", "")).strip(),
                                "steps": step,
                            }
                            self.logger.event(
                                event="finish",
                                phase="local",
                                result=result,
                                prompt_tokens=self.prompt_tokens,
                                completion_tokens=self.completion_tokens,
                            )
                            return result
                        self.logger.event(
                            event="finish_rejected",
                            phase="local",
                            errors=errors,
                        )
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": call.id,
                                "name": "finish",
                                "content": json.dumps(
                                    {"error": "finish 校验失败", "details": errors},
                                    ensure_ascii=False,
                                ),
                            }
                        )
                        continue

                    phase_tool_calls += 1
                    self.tool_calls_made += 1
                    if phase_tool_calls > self.max_tool_calls:
                        observation = {
                            "error": "工具调用次数超过上限，请立即 finish"
                        }
                    else:
                        try:
                            args = json.loads(call.arguments or "{}")
                        except json.JSONDecodeError as exc:
                            args = {}
                            observation = {
                                "error": f"工具参数不是合法 JSON：{exc}"
                            }
                        else:
                            observation = self.executor.execute(call.name, args)
                    self.logger.event(
                        event="tool_call",
                        phase="local",
                        tool=call.name,
                        args=call.arguments[:2000],
                        observation_summary=self._summary(observation),
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "name": call.name,
                            "content": json.dumps(observation, ensure_ascii=False),
                        }
                    )
                compacted = self._compact_tool_messages(messages)
                if compacted:
                    self.logger.event(
                        event="context_compacted",
                        phase="local",
                        count=compacted,
                    )
                continue

            if response.content.strip():
                self.logger.event(
                    event="assistant_without_finish",
                    phase="local",
                    step=step,
                    content=response.content[:1000],
                )
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "你还没有调用 finish。请继续查证；如果证据足够，"
                            "必须调用 finish 提交 answer/citations/evidence_level。"
                        ),
                    }
                )
                continue

            self.logger.event(event="empty_response", phase="local", step=step)
            messages.append(
                {
                    "role": "user",
                    "content": "上一步没有返回内容。请继续，或调用 finish。",
                }
            )

        return {
            "answer": "",
            "citations": [],
            "evidence_level": "",
            "reason": f"超过最大步数 {self.max_steps}",
            "steps": self.max_steps,
            "error": "max_steps_exceeded",
        }

    def run_pair(
        self,
        q1: str,
        q2: str,
    ) -> dict[str, Any]:
        started = time.monotonic()
        self.logger.event(event="run_start", q1=q1, q2=q2)
        self.logger.transcript(
            f"# {self.run_id}\n\n"
            f"- model: `{self.model.alias}` (`{self.model.model}`)\n"
            f"- provider: `{self.provider.name}`\n"
            f"- started: {datetime.now(timezone.utc).isoformat()}\n\n"
        )
        try:
            web1 = self._web_phase(q1)
            local1 = self._local_phase(q1, web1)
            self.logger.transcript(
                f"## Q1\n\n{q1}\n\n"
                f"### Web brief\n\n{web1['brief']}\n\n"
                f"### Answer\n\n{local1.get('answer', '')}\n\n"
                f"### Citations\n\n"
                + "\n".join(
                    f"- 第{c['chapter']}章 {c['lines']}：{c['quote']}"
                    for c in local1.get("citations", [])
                )
                + "\n\n"
            )

            context = {
                "q1": q1,
                "a1": local1.get("answer", ""),
                "citations1": local1.get("citations", []),
                "web_sources1": web1.get("sources", []),
                "web_brief1": web1.get("brief", ""),
            }
            web2 = self._web_phase(q2, context)
            local2 = self._local_phase(q2, web2, context)
            self.logger.transcript(
                f"## Q2\n\n{q2}\n\n"
                f"### Web brief\n\n{web2['brief']}\n\n"
                f"### Answer\n\n{local2.get('answer', '')}\n\n"
                f"### Citations\n\n"
                + "\n".join(
                    f"- 第{c['chapter']}章 {c['lines']}：{c['quote']}"
                    for c in local2.get("citations", [])
                )
                + "\n\n"
            )

            result = {
                "run_id": self.run_id,
                "model": self.model.alias,
                "model_id": self.model.model,
                "provider": self.provider.name,
                "q1": q1,
                "q2": q2,
                "web1": web1,
                "a1": local1,
                "web2": web2,
                "a2": local2,
                "usage": {
                    "prompt_tokens": self.prompt_tokens,
                    "completion_tokens": self.completion_tokens,
                    "tool_calls": self.tool_calls_made,
                    "elapsed_ms": int((time.monotonic() - started) * 1000),
                },
                "status": "ok"
                if local1.get("answer") and local2.get("answer")
                else "partial",
            }
            self.logger.event(
                event="run_end",
                status=result["status"],
                usage=result["usage"],
            )
            self.logger.save_result(result)
            self.logger.transcript(
                f"## Usage\n\n```json\n"
                f"{json.dumps(result['usage'], ensure_ascii=False, indent=2)}\n```\n"
            )
            return result
        finally:
            self.logger.close()

    def run_single(self, question: str) -> dict[str, Any]:
        started = time.monotonic()
        self.logger.event(event="run_start", q1=question)
        self.logger.transcript(
            f"# {self.run_id}\n\n"
            f"- model: `{self.model.alias}` (`{self.model.model}`)\n"
            f"- provider: `{self.provider.name}`\n"
            f"- started: {datetime.now(timezone.utc).isoformat()}\n\n"
        )
        try:
            web = self._web_phase(question)
            local = self._local_phase(question, web)
            self.logger.transcript(
                f"## Q1\n\n{question}\n\n"
                f"### Web brief\n\n{web['brief']}\n\n"
                f"### Answer\n\n{local.get('answer', '')}\n\n"
                f"### Citations\n\n"
                + "\n".join(
                    f"- 第{c['chapter']}章 {c['lines']}：{c['quote']}"
                    for c in local.get("citations", [])
                )
                + "\n\n"
            )
            result = {
                "run_id": self.run_id,
                "model": self.model.alias,
                "model_id": self.model.model,
                "provider": self.provider.name,
                "q1": question,
                "q2": None,
                "web1": web,
                "a1": local,
                "web2": None,
                "a2": None,
                "usage": {
                    "prompt_tokens": self.prompt_tokens,
                    "completion_tokens": self.completion_tokens,
                    "tool_calls": self.tool_calls_made,
                    "elapsed_ms": int((time.monotonic() - started) * 1000),
                },
                "status": "ok" if local.get("answer") else "failed",
            }
            self.logger.event(
                event="run_end",
                status=result["status"],
                usage=result["usage"],
            )
            self.logger.save_result(result)
            self.logger.transcript(
                f"## Usage\n\n```json\n"
                f"{json.dumps(result['usage'], ensure_ascii=False, indent=2)}\n```\n"
            )
            return result
        finally:
            self.logger.close()

    @staticmethod
    def _compact_tool_messages(
        messages: list[dict[str, Any]], keep_last: int = 6
    ) -> int:
        """Keep recent observations exact; summarize older tool outputs.

        This is a harness context policy, applied equally to every model.
        The model can always re-read a chapter if it needs the full text.
        """
        indices = [
            index
            for index, message in enumerate(messages)
            if message.get("role") == "tool" and message.get("name") != "finish"
        ]
        compacted = 0
        for index in indices[:-keep_last] if keep_last else indices:
            content = messages[index].get("content")
            if not isinstance(content, str) or len(content) <= 800:
                continue
            try:
                observation = json.loads(content)
            except json.JSONDecodeError:
                messages[index]["content"] = content[:800] + "...[已压缩]"
                compacted += 1
                continue
            if not isinstance(observation, dict):
                continue
            name = messages[index].get("name")
            if name == "read_chapter":
                text = observation.get("text")
                if isinstance(text, str):
                    observation["text"] = text[:300] + "...[旧观察已压缩]"
                    observation["compacted"] = True
            elif name == "search_text":
                hits = observation.get("hits")
                if isinstance(hits, list):
                    observation["hits"] = hits[:3]
                    observation["compacted"] = True
            else:
                continue
            messages[index]["content"] = json.dumps(observation, ensure_ascii=False)
            compacted += 1
        return compacted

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
        return out
