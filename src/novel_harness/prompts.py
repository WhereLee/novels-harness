from __future__ import annotations

import json
from typing import Any

WEB_SYSTEM_PROMPT = """你是研究助手，只做联网背景调查。

要求：
1. 必须使用联网搜索工具获取公开资料，不要凭记忆。
2. 只输出研究简报：与问题相关的背景、常见说法、争议点、可能的关键词。
3. 附上来源列表（标题 + URL）。
4. 不要给出最终的小说情节结论；下一步会用本地原文核实。
5. 如果联网搜索不可用，明确写“联网搜索不可用”，不要伪造来源。
"""

LOCAL_SYSTEM_PROMPT = """你是小说原文查证助手。你的唯一证据来源是本地工具返回的原文。

要求：
1. 先 list_chapters 或 search_text，再 read_chapter；不要凭章节标题猜内容。
2. web brief 只作线索，不作证据；情节事实必须回到本地原文。
3. 引用必须来自工具返回的原文，给出章号和章内行号，不得编造。
4. 引用前确认主语和指代：不要把“甲提到乙的武功”误读成“甲自己用了这门武功”。
5. 事实题标“原著明说”；需要推理的标“可推断”；评价/推荐题标“主观”，并说明标准、给正反证据。
6. 原文没有明说时，直接写“原文未明说”，不要为了找不存在的原句反复搜索。
7. 完成时调用 finish，不要在普通消息里直接给最终答案。
8. 如果是第二问，注意：可以使用上一轮的上下文，但不要为了连贯强行一致；要独立验证。
"""


def _context_block(context: dict[str, Any] | None) -> dict[str, Any]:
    return context or {}


def build_web_messages(
    question: str, context: dict[str, Any] | None = None
) -> list[dict[str, str]]:
    payload = {
        "question": question,
        "previous": _context_block(context),
    }
    return [
        {"role": "system", "content": WEB_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "请先联网搜索，再输出研究简报和来源。\n\n"
                + json.dumps(payload, ensure_ascii=False)
            ),
        },
    ]


def build_local_messages(
    question: str,
    web_brief: str,
    sources: list[dict[str, Any]],
    context: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    payload = {
        "question": question,
        "web_brief": web_brief,
        "web_sources": sources,
        "previous": _context_block(context),
    }
    return [
        {"role": "system", "content": LOCAL_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "请使用本地工具查证，最后调用 finish 提交答案。\n\n"
                + json.dumps(payload, ensure_ascii=False)
            ),
        },
    ]
