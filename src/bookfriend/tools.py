from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Callable

from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from novel_harness.llm import ChatClient, web_search_tools

from .book_map import BookMap
from .knowledge import KnowledgeStore
from .memory import BookMemory
from .usage import Usage

_URL_RE = re.compile(r"https?://[^\s)\]}>\"']+")

_SEARCH_SNIPPET_CHARS = 180
_REGEX_CHARS = set("\\[](){}.*+?^$|")


def _looks_like_regex(pattern: str) -> bool:
    return any(char in _REGEX_CHARS for char in pattern)


def _compact_search_result(result: dict[str, Any]) -> dict[str, Any]:
    hits = result.get("hits")
    if not isinstance(hits, list):
        return result
    clipped = 0
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        text = str(hit.get("text", ""))
        if len(text) > _SEARCH_SNIPPET_CHARS:
            hit["text"] = text[:_SEARCH_SNIPPET_CHARS].rstrip() + "…"
            clipped += 1
    if clipped:
        note = str(result.get("note", "")).strip()
        extra = "命中文本已截短，精确引文请 read_chapter。"
        result["note"] = f"{note} {extra}".strip()
        result["snippet_chars"] = _SEARCH_SNIPPET_CHARS
    return result

BOOK_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_chapters",
            "description": (
                "列出章节目录、章号、标题和字数。"
                "长篇用 start/limit 分页；默认返回前 80 章，返回里会带 total_chapters。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "start": {"type": "integer"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_text",
            "description": (
                "在本书原文中按关键词/正则检索，返回命中章、章内行号和上下文。"
                "中文关键词直接传；行号是章内行号。"
                "中文短语不要用空格拆开；如果用了空格，系统会先尝试"
                "去掉空格按连续短语检索（例如“饶 你 性命”会试“饶你性命”）。"
                "要找多个词同时出现，优先用空格分隔的关键词"
                "（例如“黄药师 洪七公 降龙十八掌”），会按同时命中数排序；"
                "不要为了同时匹配写 .* 正则，正则结果按文档顺序返回且容易截断。"
                "已知章号时传 chapter，可只在该章内检索。"
                "命中文本会截短到约 180 字；精确引文要 read_chapter。"
                "每条命中带 read_hint（chapter/start/end），优先按它读命中"
                "位置前后文，不要从第 1 行读起。"
                "搜索片段只用于定位；如果后续要判断“他/她/它/此人/某X”指谁，"
                "必须再用 read_chapter 读命中位置前后文。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string"},
                    "max_hits": {
                        "type": "integer",
                        "description": (
                            "可选；默认 24。关键词越宽泛越该取少（8~12），"
                            "需要看全貌再加到 24 以上。"
                        ),
                    },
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
                "chapter 是内部序号；回答里请用返回的 title 指章节，"
                "不要把内部序号直接写进回答。"
                "遇到“他/她/它/此人/该人/某X”等代称时，读命中位置前后文确认指代，不要猜。"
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
                "查本书的导航卡：章节一句话；如果本书提供人物/场景卡，也可以查。"
                "只作导航，不是证据；具体情节仍要 read_chapter 回原文。"
                "如果本书没有卡片，工具会返回 available=false，此时直接用 search_text/read_chapter。"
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
            "name": "wiki_search",
            "description": (
                "查本书的长期 Wiki：人物、术语、场景、已核对事实。"
                "只作导航，不是证据；关键事实仍要 read_chapter 回原文。"
                "如果本书没有 Wiki，工具会返回 available=false。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "wiki_get",
            "description": (
                "按 Wiki 条目 id 读取一条完整条目。"
                "只用于展开 wiki_search 的结果；事实仍以原文为准。"
            ),
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "string"}},
                "required": ["id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_reading_profile",
            "description": (
                "把用户明确表达的长期阅读偏好，或你确认过的讨论边界，写进这本书的阅读档案。"
                "只在用户说“以后/每次/记住/别……”这类长期要求时用；一次性要求不要记。"
                "不要写书内事实、剧情总结或未核实的判断；只写怎么聊这本书。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": ["preference", "boundary", "angle"],
                        "description": (
                            "preference=回答方式；boundary=不要做什么；"
                            "angle=以后多聊什么"
                        ),
                    },
                    "note": {
                        "type": "string",
                        "description": "一句具体、可执行的话",
                    },
                    "action": {
                        "type": "string",
                        "enum": ["add", "remove"],
                        "description": (
                            "默认 add；用户明确撤销或改掉旧规则时用 remove，"
                            "note 写旧条目的原文或关键词"
                        ),
                    },
                },
                "required": ["kind", "note"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_user",
            "description": (
                "在关键不确定处问用户一个简短问题。只有当答案会改变你的下一步时才用；"
                "不要问原文里已有的信息，也不要每轮都问。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "options": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "可选，2～4 个简短选项",
                    },
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "research",
            "description": (
                "派一个只读原文的研究子 Agent，做跨章证据研究并返回简报。"
                "只在需要把多条情节/多个章节串起来时用；简单事实自己查。"
                "子 Agent 的简报不是原文，关键引文仍要自己回读。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "focus": {
                        "type": "string",
                        "description": "可选，研究重点",
                    },
                },
                "required": ["question"],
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
            temperature=0.2,
        )
        self.usage.add(response)
        sources = _extract_sources(response.annotations, response.content)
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

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            if name == "list_chapters":
                start = int(args.get("start", 1))
                limit = int(args.get("limit", 80))
                return self.book.describe(start=start, limit=limit)
            if name == "search_text":
                pattern = str(args.get("pattern", "")).strip()
                if not pattern:
                    return {"error": "pattern 不能为空"}
                if len(pattern) > 200:
                    return {"error": "pattern 太长"}
                max_hits = int(
                    args.get("max_hits", self.search_max_hits)
                )
                max_hits = min(
                    self.search_hit_cap,
                    max(1, max_hits),
                )
                chapter = args.get("chapter")
                chapter = int(chapter) if chapter is not None else None
                phrase = re.sub(r"\s+", "", pattern)
                phrase_note = ""
                if (
                    phrase
                    and phrase != pattern
                    and not _looks_like_regex(pattern)
                ):
                    phrase_result = self.book.search(
                        phrase,
                        max_hits=max_hits,
                        chapter=chapter,
                    )
                    broad_result = self.book.search(
                        pattern,
                        max_hits=max_hits,
                        chapter=chapter,
                    )
                    phrase_total = int(phrase_result.get("total", 0))
                    broad_total = int(broad_result.get("total", 0))
                    if phrase_total and (
                        broad_total == 0
                        or phrase_total * 10 <= broad_total
                    ):
                        result = phrase_result
                        result["matched_as"] = "phrase"
                        result["broad_total"] = broad_total
                        phrase_note = (
                            f"空格可能是拆开的连续短语，已按“{phrase}”"
                            f"检索（宽匹配 {broad_total} 处）。"
                        )
                    else:
                        result = broad_result
                        result["matched_as"] = "terms"
                        if phrase_total:
                            result["phrase_total"] = phrase_total
                else:
                    result = self.book.search(
                        pattern,
                        max_hits=max_hits,
                        chapter=chapter,
                    )
                if result.get("truncated"):
                    result["note"] = (
                        f"命中 {result.get('total', 0)} 处，只带回 "
                        f"{len(result.get('hits', []))} 条；"
                        "请改用更具体的关键词组合、加 chapter，"
                        "或先 stats 看分布，不要重复同样的大范围搜索。"
                    )
                if phrase_note:
                    result["note"] = (
                        f"{phrase_note} {result.get('note', '')}".strip()
                    )
                return _compact_search_result(result)
            if name == "read_chapter":
                chapter = int(args.get("chapter"))
                start = int(args.get("start", 1))
                end = args.get("end")
                end = int(end) if end is not None else None
                return self.book.read(
                    chapter,
                    start=start,
                    end=end,
                    max_lines=self.read_max_lines,
                    max_chars=self.read_max_chars,
                )
            if name == "stats":
                pattern = str(args.get("pattern", "")).strip()
                if not pattern:
                    return {"error": "pattern 不能为空"}
                return self.book.stats(pattern)
            if name == "book_memory":
                kind = str(args.get("kind", "all"))
                limit = int(args.get("limit", 40))
                query = str(args.get("query", ""))
                if self.book_map is not None:
                    result = self.book_map.query(kind, query, limit)
                elif self.memory is not None:
                    result = self.memory.query(kind, query, limit)
                else:
                    return {
                        "available": False,
                        "note": "本书没有人物/场景卡；请直接用 search_text 和 read_chapter 查原文。",
                    }
                if (
                    kind in ("characters", "character", "scenes", "scene")
                    and not result.get("results")
                ):
                    total = 0
                    if self.book_map is not None:
                        counts = self.book_map.counts()
                        total = int(
                            counts.get(
                                "characters"
                                if kind.startswith("character")
                                else "scenes",
                                0,
                            )
                        )
                    elif self.memory is not None:
                        total = len(
                            self.memory.characters
                            if kind.startswith("character")
                            else self.memory.scenes
                        )
                    if total:
                        extra = ""
                        if (
                            kind.startswith("scene")
                            and query
                            and self.book_map is not None
                        ):
                            related = self.book_map.query(
                                "characters", query, 1
                            ).get("results") or []
                            if related:
                                chapters = [
                                    int(chapter)
                                    for chapter in related[0].get(
                                        "key_chapters", []
                                    )[:8]
                                ]
                                if chapters:
                                    extra = (
                                        f"人物“{related[0].get('name', query)}”"
                                        f"的关键章节是 {chapters}，"
                                        "可据此 search_text/read_chapter。"
                                    )
                        return {
                            **result,
                            "available": True,
                            "note": (
                                f"本书有 {total} 条这类卡片，但没有匹配 "
                                f"“{query}”的条目；换关键词或查 all，"
                                "不要据此断言本书没有卡片。"
                                + extra
                            ),
                        }
                    return {
                        **result,
                        "available": False,
                        "note": (
                            "本书没有可用的人物/场景卡；"
                            "请直接用 search_text 和 read_chapter 查原文。"
                        ),
                    }
                if result.get("results"):
                    return {
                        **result,
                        "available": True,
                        "note": (
                            "卡片只是导航，概括可能不准或不全；"
                            "具体章节、情节和引文要 read_chapter 回原文。"
                        ),
                    }
                return result
            if name == "wiki_search":
                if self.knowledge is None:
                    return {
                        "available": False,
                        "note": "本书还没有 Wiki；请直接用 search_text/read_chapter。",
                    }
                query = str(args.get("query", "")).strip()
                if not query:
                    return {"error": "query 不能为空"}
                limit = max(1, min(50, int(args.get("limit", 10))))
                entries = self.knowledge.wiki.search(
                    query,
                    status="active",
                    limit=limit,
                )
                return {
                    "available": bool(entries),
                    "query": query,
                    "results": [entry.to_dict() for entry in entries],
                    "note": (
                        "Wiki 只作导航，不是证据；关键事实仍要 read_chapter 回原文。"
                    ),
                }
            if name == "wiki_get":
                if self.knowledge is None:
                    return {
                        "available": False,
                        "note": "本书还没有 Wiki。",
                    }
                entry_id = str(args.get("id", "")).strip()
                if not entry_id:
                    return {"error": "id 不能为空"}
                entry = self.knowledge.wiki.current(entry_id)
                if entry is None or entry.status != "active":
                    return {
                        "available": False,
                        "note": "这条 Wiki 不存在或不是 active。",
                    }
                return {
                    "available": True,
                    "entry": entry.to_dict(),
                    "note": "Wiki 只作导航，不是证据；关键事实仍要 read_chapter。",
                }
            if name == "update_reading_profile":
                if self.profile_update is None:
                    return {
                        "updated": False,
                        "note": "当前模式只能查原文，不能改阅读档案。",
                    }
                kind = str(args.get("kind", "preference")).strip()
                if kind not in ("preference", "boundary", "angle"):
                    kind = "preference"
                action = str(args.get("action", "add")).strip()
                if action not in ("add", "remove"):
                    action = "add"
                note = " ".join(str(args.get("note", "")).split()).strip()
                if not note:
                    return {"updated": False, "note": "note 不能为空"}
                if len(note) > 300:
                    return {
                        "updated": False,
                        "note": "note 太长；请压成一句可执行的话",
                    }
                return self.profile_update(kind, note, action)
            if name == "ask_user":
                question = str(args.get("question", "")).strip()
                if not question:
                    return {"error": "question 不能为空"}
                options = args.get("options")
                options = (
                    [str(item).strip() for item in options if str(item).strip()][
                        :4
                    ]
                    if isinstance(options, list)
                    else []
                )
                return {"ask": {"question": question, "options": options}}
            if name == "research":
                if self.research_runner is None:
                    return {
                        "available": False,
                        "note": "当前层级不能派研究子 Agent；请自己用 search_text/read_chapter。",
                    }
                question = str(args.get("question", "")).strip()
                if not question:
                    return {"error": "question 不能为空"}
                focus = str(args.get("focus", "")).strip()
                return self.research_runner(question, focus)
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
