from __future__ import annotations

import json
import re
import time
from typing import Any

from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from novel_harness.llm import ChatClient, web_search_tools

from .memory import BookMemory
from .usage import Usage

_URL_RE = re.compile(r"https?://[^\s)\]}>\"']+")

BOOK_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_chapters",
            "description": "列出本书所有章节、章号、标题和字数。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_text",
            "description": (
                "在《射雕英雄传》原文中按关键词/正则检索，返回命中章、章内行号和上下文。"
                "中文关键词直接传；行号是章内行号。多个关键词用空格分隔，会优先返回同时命中的行。"
                "已知章号时传 chapter，可只在该章内检索。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string"},
                    "max_hits": {"type": "integer", "description": "默认 20，最多 40"},
                    "chapter": {
                        "type": "integer",
                        "description": "可选；只检索这一章",
                    },
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_chapter",
            "description": (
                "读取某一章的一段原文，返回带章内行号的文本。"
                "先 list_chapters/search_text 定位章号，再读需要的那一段。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "chapter": {"type": "integer"},
                    "start": {"type": "integer"},
                    "end": {"type": "integer"},
                },
                "required": ["chapter", "start"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats",
            "description": "统计某个关键词/正则在各章的命中次数，适合先看一个角色/事件分布在哪些章。",
            "parameters": {
                "type": "object",
                "properties": {"pattern": {"type": "string"}},
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_memory",
            "description": (
                "查本书的导航卡：章节一句话、人物别名/首次出场/关键章节、关键场景。"
                "只作导航，不是证据；具体情节仍要 read_chapter 回原文。"
                "复杂题先用它决定读哪几章。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": ["chapters", "characters", "scenes", "all"],
                    },
                    "query": {"type": "string"},
                    "limit": {"type": "integer"},
                },
                "required": ["kind"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "联网搜索公开资料。书内情节不要依赖它；只在版本、作者、出版信息、"
                "外部争议，或本地原文确实找不到时使用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                },
                "required": ["query"],
            },
        },
    },
]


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
        sources.append({"url": url, "title": title, "snippet": snippet[:400]})
    if not sources:
        for url in _URL_RE.findall(content):
            if url not in seen:
                seen.add(url)
                sources.append({"url": url, "title": "", "snippet": ""})
    return sources


class WebSearcher:
    def __init__(
        self,
        provider: ProviderConfig,
        model: ModelSpec,
        usage: Usage,
    ):
        self.provider = provider
        self.model = model
        self.usage = usage
        self.client = ChatClient(provider, model)

    def search(self, query: str) -> dict[str, Any]:
        started = time.monotonic()
        messages = [
            {
                "role": "system",
                "content": (
                    "你是搜索助手。只用联网搜索工具查公开资料，"
                    "返回简洁的研究简报和来源；不要给小说情节的最终结论。"
                ),
            },
            {"role": "user", "content": f"搜索：{query}"},
        ]
        response = self.client.chat(
            messages,
            tools=web_search_tools(self.provider.name),
            tool_choice="auto",
            max_tokens=1536,
            temperature=0.2,
        )
        self.usage.add(response)
        sources = _extract_sources(response.annotations, response.content)
        return {
            "query": query,
            "brief": response.content[:4000] or "（联网搜索未返回正文）",
            "sources": sources[:6],
            "web_usage": {
                "prompt_tokens": response.prompt_tokens,
                "completion_tokens": response.completion_tokens,
                "latency_ms": int((time.monotonic() - started) * 1000),
            },
        }


class BookTools:
    def __init__(
        self,
        book: Book,
        web: WebSearcher,
        usage: Usage,
        memory: BookMemory | None = None,
    ):
        self.book = book
        self.web = web
        self.usage = usage
        self.memory = memory

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            if name == "list_chapters":
                return self.book.describe()
            if name == "search_text":
                pattern = str(args.get("pattern", "")).strip()
                if not pattern:
                    return {"error": "pattern 不能为空"}
                if len(pattern) > 200:
                    return {"error": "pattern 太长"}
                max_hits = int(args.get("max_hits", 20))
                max_hits = max(1, min(max_hits, 40))
                chapter = args.get("chapter")
                chapter = int(chapter) if chapter is not None else None
                return self.book.search(
                    pattern,
                    max_hits=max_hits,
                    chapter=chapter,
                )
            if name == "read_chapter":
                chapter = int(args.get("chapter"))
                start = int(args.get("start", 1))
                end = args.get("end")
                end = int(end) if end is not None else None
                return self.book.read(chapter, start=start, end=end)
            if name == "stats":
                pattern = str(args.get("pattern", "")).strip()
                if not pattern:
                    return {"error": "pattern 不能为空"}
                return self.book.stats(pattern)
            if name == "book_memory":
                if self.memory is None:
                    return {"error": "book_memory 未配置"}
                return self.memory.query(
                    str(args.get("kind", "all")),
                    str(args.get("query", "")),
                    int(args.get("limit", 12)),
                )
            if name == "web_search":
                query = str(args.get("query", "")).strip()
                if not query:
                    return {"error": "query 不能为空"}
                self.usage.web_calls += 1
                return self.web.search(query)
            return {"error": f"未知工具：{name}"}
        except (TypeError, ValueError) as exc:
            return {"error": f"参数错误：{exc}"}
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}


def parse_tool_arguments(raw: str) -> dict[str, Any]:
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}
