from __future__ import annotations

import json
from typing import Any

from .harness.llm.compat import ChatClient

from .tools import BOOK_TOOL_SCHEMAS, BookTools, parse_tool_arguments
from .usage import Usage

VERIFY_PROMPT = """你是原文校对员。只核对回答里的具体事实：
人物、情节、章号、原句、谁做了什么。

不要评价文风，不要补充新观点，不要重写整篇回答。
用工具查原文。对每条具体断言给出 supported / contradicted / unverified。
发现 contradicted：只改这一句，改成正确说法。
发现 unverified：只在 issues 里标出，不要改 corrected_answer；
不要给整篇回答加“待核”，也不要把 supported 的句子改得更保守。
没有问题的句子保持原样。

最后只输出一个 JSON 对象：
{"issues":[{"claim":"...","status":"supported|contradicted|unverified","evidence":"..."}],
 "corrected_answer":"..."}
"""

_VERIFY_NAMES = {"list_chapters", "search_text", "read_chapter", "book_memory"}
VERIFY_TOOLS = [
    tool
    for tool in BOOK_TOOL_SCHEMAS
    if tool.get("function", {}).get("name") in _VERIFY_NAMES
]


class AnswerVerifier:
    def __init__(self, client: ChatClient, tools: BookTools, usage: Usage):
        self.client = client
        self.tools = tools
        self.usage = usage

    def verify(
        self,
        question: str,
        answer: str,
        *,
        max_steps: int = 24,
        max_tool_calls: int = 24,
    ) -> dict[str, Any]:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": VERIFY_PROMPT},
            {
                "role": "user",
                "content": json.dumps(
                    {"question": question, "answer": answer},
                    ensure_ascii=False,
                ),
            },
        ]
        tool_calls = 0
        for step in range(1, max_steps + 1):
            self._compact_messages(messages)
            response = self.client.chat(
                messages,
                tools=VERIFY_TOOLS,
                tool_choice="auto",
                temperature=0.2,
            )
            self.usage.add(response)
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
                    tool_calls += 1
                    if tool_calls > max_tool_calls:
                        observation = {"error": "校对工具次数超限"}
                    elif call.name not in _VERIFY_NAMES:
                        observation = {
                            "error": "校对阶段不允许调用该工具"
                        }
                    else:
                        observation = self.tools.execute(
                            call.name, parse_tool_arguments(call.arguments)
                        )
                        self.usage.tool_calls += 1
                    observation = self._compact_observation(observation)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "name": call.name,
                            "content": json.dumps(observation, ensure_ascii=False),
                        }
                    )
                continue

            content = response.content.strip()
            data = self._parse(content)
            if data is not None:
                corrected = str(data.get("corrected_answer", "")).strip()
                issues = data.get("issues")
                return {
                    "corrected_answer": corrected or answer,
                    "issues": issues if isinstance(issues, list) else [],
                    "raw": content[:4000],
                }
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "请只输出 JSON：issues + corrected_answer。"
                        "没有问题的句子保持原样。"
                    ),
                }
            )
        messages.append(
            {
                "role": "user",
                "content": (
                    "时间到。不要再调用工具，只输出 JSON："
                    "issues + corrected_answer。没有问题的句子保持原样。"
                ),
            }
        )
        response = self.client.chat(
            messages,
            tools=None,
            temperature=0.2,
        )
        self.usage.add(response)
        data = self._parse(response.content.strip())
        if data is not None:
            corrected = str(data.get("corrected_answer", "")).strip()
            issues = data.get("issues")
            return {
                "corrected_answer": corrected or answer,
                "issues": issues if isinstance(issues, list) else [],
                "raw": response.content[:4000],
            }
        return {"corrected_answer": answer, "issues": [], "error": "max_steps"}

    @classmethod
    def _compact_observation(
        cls,
        observation: Any,
        *,
        text_limit: int = 8_000,
        list_limit: int = 24,
    ) -> Any:
        if isinstance(observation, str):
            return (
                observation
                if len(observation) <= text_limit
                else observation[:text_limit] + "...[校对观察已压缩]"
            )
        if isinstance(observation, list):
            return [
                cls._compact_observation(
                    item, text_limit=text_limit, list_limit=list_limit
                )
                for item in observation[:list_limit]
            ]
        if isinstance(observation, dict):
            return {
                key: cls._compact_observation(
                    value, text_limit=text_limit, list_limit=list_limit
                )
                for key, value in observation.items()
            }
        return observation

    @staticmethod
    def _compact_messages(
        messages: list[dict[str, Any]],
        *,
        max_chars: int = 180_000,
        keep_last: int = 4,
    ) -> None:
        indices = [
            index
            for index, message in enumerate(messages)
            if message.get("role") == "tool"
        ]
        total = sum(
            len(messages[index].get("content") or "") for index in indices
        )
        if total <= max_chars:
            return
        protected = set(indices[-keep_last:])
        for index in indices:
            if total <= max_chars:
                break
            if index in protected:
                continue
            content = messages[index].get("content")
            if not isinstance(content, str) or len(content) <= 2_000:
                continue
            new_content = content[:2_000] + "...[旧校对观察已压缩]"
            total -= len(content) - len(new_content)
            messages[index]["content"] = new_content

    @staticmethod
    def _parse(content: str) -> dict[str, Any] | None:
        start = content.find("{")
        end = content.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(content[start : end + 1])
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None
