from __future__ import annotations

from typing import Any

from .book import Book

MAX_HITS = 50
MAX_READ_LINES = 200

LOCAL_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_chapters",
            "description": "列出本书所有章节及其章号、标题、字数。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_text",
            "description": (
                "在原文中按正则/关键词检索，返回命中章、章内行号和上下文片段。"
                "中文关键词直接传；行号是章内行号。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "关键词或 Python 正则"},
                    "max_hits": {
                        "type": "integer",
                        "description": "最多返回多少条，1-50，默认 20",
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
                "读之前先用 list_chapters/search_text 定位章号。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "chapter": {"type": "integer", "description": "章号（manifest seq）"},
                    "start": {"type": "integer", "description": "起始行，1-based"},
                    "end": {"type": "integer", "description": "结束行，包含"},
                },
                "required": ["chapter", "start"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stats",
            "description": "统计某个关键词/正则在各章的命中次数。",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "关键词或 Python 正则"},
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": (
                "提交最终回答。必须给出 citations（章号、章内行号、原句）和 evidence_level。"
                "事实性回答至少一条引用；主观回答必须标注“主观”。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "answer": {"type": "string"},
                    "citations": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "chapter": {"type": "integer"},
                                "lines": {"type": "string"},
                                "quote": {"type": "string"},
                            },
                            "required": ["chapter", "lines", "quote"],
                        },
                    },
                    "evidence_level": {
                        "type": "string",
                        "enum": ["原著明说", "可推断", "主观"],
                    },
                    "reason": {"type": "string"},
                },
                "required": ["answer", "citations", "evidence_level"],
            },
        },
    },
]


class ToolExecutor:
    def __init__(self, book: Book):
        self.book = book

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            if name == "list_chapters":
                return self.book.describe()
            if name == "search_text":
                pattern = str(args.get("pattern", "")).strip()
                if not pattern:
                    return {"error": "pattern 不能为空"}
                if len(pattern) > 200:
                    return {"error": "pattern 太长（上限 200 字）"}
                max_hits = int(args.get("max_hits", 20))
                max_hits = max(1, min(max_hits, MAX_HITS))
                return self.book.search(pattern, max_hits=max_hits)
            if name == "read_chapter":
                chapter = int(args.get("chapter"))
                start = int(args.get("start", 1))
                end = args.get("end")
                end = int(end) if end is not None else None
                return self.book.read(
                    chapter, start=start, end=end, max_lines=MAX_READ_LINES
                )
            if name == "stats":
                pattern = str(args.get("pattern", "")).strip()
                if not pattern:
                    return {"error": "pattern 不能为空"}
                return self.book.stats(pattern)
            return {"error": f"未知工具：{name}"}
        except (TypeError, ValueError) as exc:
            return {"error": f"参数错误：{exc}"}
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}
