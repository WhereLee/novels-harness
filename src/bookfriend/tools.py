from __future__ import annotations

import json
import os
import time
from typing import Any, Callable

from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from novel_harness.llm import ChatClient, web_search_tools

from .book_map import BookMap
from .domains.novel.pack import (
    book_tool_schemas,
    build_novel_pack,
    extract_sources,
)
from .harness.llm.cancel import CancelToken
from .harness.tools import ToolInputError, ToolRegistry, ToolRunContext
from .knowledge import KnowledgeStore
from .memory import BookMemory
from .usage import Usage

BOOK_TOOL_SCHEMAS: list[dict[str, Any]] = book_tool_schemas()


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
            temperature=0.2,
        )
        self.usage.add(response)
        sources = extract_sources(response.annotations, response.content)
        return {
            "query": query,
            "brief": response.content or "（联网搜索未返回正文）",
            "sources": sources,
            "web_usage": {
                "prompt_tokens": response.prompt_tokens,
                "completion_tokens": response.completion_tokens,
                "latency_ms": int((time.monotonic() - started) * 1000),
            },
        }


class BookTools:
    """Production adapter over the novel domain pack's tool registry."""

    def __init__(
        self,
        book: Book,
        web: WebSearcher,
        usage: Usage,
        memory: BookMemory | None = None,
        book_map: BookMap | None = None,
        knowledge: KnowledgeStore | None = None,
        research_runner: Any | None = None,
        profile_update: Callable[[str, str, str], dict[str, Any]] | None = None,
    ):
        self.book = book
        self.web = web
        self.usage = usage
        self.memory = memory
        self.book_map = book_map
        self.knowledge = knowledge
        self.research_runner = research_runner
        self.profile_update = profile_update
        self.search_max_hits = int(
            os.environ.get("BOOKFRIEND_SEARCH_MAX_HITS", "24")
        )
        self.search_hit_cap = max(
            1,
            int(os.environ.get("BOOKFRIEND_SEARCH_HIT_CAP", "200")),
        )
        self.read_max_lines = int(
            os.environ.get("BOOKFRIEND_READ_MAX_LINES", "1000")
        )
        self.read_max_chars = int(
            os.environ.get("BOOKFRIEND_READ_MAX_CHARS", "60000")
        )
        self.tool_registry = ToolRegistry("novel tools")
        for tool in build_novel_pack(self).tools:
            self.tool_registry.register(tool)

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        tool = self.tool_registry.get(name)
        if tool is None:
            return {"error": f"未知工具：{name}"}
        context = ToolRunContext(
            call_id="",
            tool_name=name,
            arguments=args,
            cancel=CancelToken(),
        )
        try:
            return tool.execute(args, context)
        except ToolInputError as exc:
            return {"error": str(exc)}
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
