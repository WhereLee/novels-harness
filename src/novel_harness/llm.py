from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .config import ModelSpec, ProviderConfig


class LLMError(RuntimeError):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCall]
    annotations: list[dict[str, Any]]
    prompt_tokens: int
    completion_tokens: int
    finish_reason: str
    usage: dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0
    reasoning_tokens: int = 0


def _as_int(value: object) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def web_search_tools(provider: str) -> list[dict[str, Any]]:
    if provider == "mimo":
        return [
            {
                "type": "web_search",
                "max_keyword": 5,
                "force_search": True,
                "limit": 10,
            }
        ]
    if provider == "deepseek":
        return [
            {"type": "deepseek_web_search", "name": "deepseek_web_search"},
            {"type": "deepseek_read_url", "name": "deepseek_read_url"},
        ]
    raise ValueError(f"未知 provider：{provider}")


class ChatClient:
    def __init__(self, provider: ProviderConfig, model: ModelSpec):
        self.provider = provider
        self.model = model

    def _url(self) -> str:
        base = self.provider.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.2,
        extra_body: dict[str, Any] | None = None,
        on_delta: Callable[[str], None] | None = None,
    ) -> LLMResponse:
        if on_delta is not None:
            return self._chat_stream(
                messages,
                tools=tools,
                tool_choice=tool_choice,
                max_tokens=max_tokens,
                temperature=temperature,
                extra_body=extra_body,
                on_delta=on_delta,
            )
        payload: dict[str, Any] = {
            "model": self.model.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens or self.provider.max_output_tokens,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice
        if extra_body:
            payload.update(extra_body)

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.provider.api_key}",
        }
        # MiMo's own examples use api-key; sending both is harmless and improves
        # compatibility with its OpenAI-compatible gateway.
        if self.provider.name == "mimo":
            headers["api-key"] = self.provider.api_key

        last_error: Exception | None = None
        for attempt in range(self.provider.max_retries):
            request = urllib.request.Request(
                self._url(),
                data=body,
                headers=headers,
                method="POST",
            )
            started = time.monotonic()
            try:
                with urllib.request.urlopen(
                    request, timeout=self.provider.timeout
                ) as resp:
                    raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                choices = data.get("choices") if isinstance(data, dict) else None
                first = choices[0] if isinstance(choices, list) and choices else None
                message = first.get("message") if isinstance(first, dict) else None
                if not isinstance(message, dict):
                    raise LLMError(f"响应缺少 choices[0].message：{raw[:300]}")
                content = message.get("content")
                content = content if isinstance(content, str) else ""
                tool_calls: list[ToolCall] = []
                for item in message.get("tool_calls") or []:
                    if not isinstance(item, dict):
                        continue
                    function = item.get("function") or {}
                    name = function.get("name")
                    if not isinstance(name, str):
                        continue
                    tool_calls.append(
                        ToolCall(
                            id=str(item.get("id", "")),
                            name=name,
                            arguments=str(function.get("arguments", "{}")),
                        )
                    )
                annotations = message.get("annotations")
                if not isinstance(annotations, list):
                    annotations = data.get("annotations")
                annotations = annotations if isinstance(annotations, list) else []
                usage = data.get("usage") if isinstance(data, dict) else {}
                usage = usage if isinstance(usage, dict) else {}
                details = usage.get("completion_tokens_details")
                details = details if isinstance(details, dict) else {}
                reasoning_tokens = _as_int(details.get("reasoning_tokens"))
                if not reasoning_tokens:
                    reasoning_tokens = _as_int(usage.get("reasoning_tokens"))
                finish = first.get("finish_reason") if isinstance(first, dict) else ""
                return LLMResponse(
                    content=content,
                    tool_calls=tool_calls,
                    annotations=[a for a in annotations if isinstance(a, dict)],
                    prompt_tokens=_as_int(usage.get("prompt_tokens")),
                    completion_tokens=_as_int(usage.get("completion_tokens")),
                    finish_reason=str(finish or ""),
                    usage=usage,
                    latency_ms=int((time.monotonic() - started) * 1000),
                    reasoning_tokens=reasoning_tokens,
                )
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", "replace")[:800]
                except OSError:
                    pass
                last_error = LLMError(f"HTTP {exc.code}: {detail}")
                if exc.code not in (408, 429) and exc.code < 500:
                    break
            except LLMError as exc:
                last_error = exc
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
                last_error = LLMError(f"连接失败：{exc}")
            except ValueError as exc:
                last_error = LLMError(f"响应不是合法 JSON：{exc}")
            if attempt < self.provider.max_retries - 1:
                time.sleep(min(2.0 * (2**attempt), 30.0))
        raise last_error or LLMError("LLM 调用失败")

    def _chat_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None,
        tool_choice: str | dict[str, Any] | None,
        max_tokens: int | None,
        temperature: float,
        extra_body: dict[str, Any] | None,
        on_delta: Callable[[str], None],
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens or self.provider.max_output_tokens,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice
        if extra_body:
            payload.update(extra_body)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.provider.api_key}",
        }
        if self.provider.name == "mimo":
            headers["api-key"] = self.provider.api_key

        last_error: Exception | None = None
        for attempt in range(self.provider.max_retries):
            emitted = False
            started = time.monotonic()
            request = urllib.request.Request(
                self._url(),
                data=body,
                headers=headers,
                method="POST",
            )
            try:
                content_parts: list[str] = []
                tool_parts: dict[int, dict[str, str]] = {}
                usage: dict[str, Any] = {}
                finish = ""
                with urllib.request.urlopen(
                    request, timeout=self.provider.timeout
                ) as resp:
                    for raw_line in resp:
                        line = raw_line.decode("utf-8", "replace").strip()
                        if not line or line.startswith(":"):
                            continue
                        if not line.startswith("data:"):
                            continue
                        data_text = line[5:].strip()
                        if data_text == "[DONE]":
                            break
                        try:
                            data = json.loads(data_text)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(data.get("usage"), dict):
                            usage = data["usage"]
                        choices = data.get("choices")
                        if not isinstance(choices, list) or not choices:
                            continue
                        first = choices[0]
                        if not isinstance(first, dict):
                            continue
                        finish = str(first.get("finish_reason") or finish)
                        delta = first.get("delta")
                        if not isinstance(delta, dict):
                            continue
                        text = delta.get("content")
                        if isinstance(text, str) and text:
                            content_parts.append(text)
                            emitted = True
                            on_delta(text)
                        for item in delta.get("tool_calls") or []:
                            if not isinstance(item, dict):
                                continue
                            index = int(item.get("index", 0) or 0)
                            slot = tool_parts.setdefault(
                                index,
                                {"id": "", "name": "", "arguments": ""},
                            )
                            if item.get("id"):
                                slot["id"] = str(item["id"])
                            function = item.get("function")
                            if isinstance(function, dict):
                                name = function.get("name")
                                if isinstance(name, str) and name:
                                    slot["name"] += name
                                arguments = function.get("arguments")
                                if isinstance(arguments, str):
                                    slot["arguments"] += arguments

                tool_calls = [
                    ToolCall(
                        id=slot["id"],
                        name=slot["name"],
                        arguments=slot["arguments"] or "{}",
                    )
                    for _, slot in sorted(tool_parts.items())
                    if slot["name"]
                ]
                details = usage.get("completion_tokens_details")
                details = details if isinstance(details, dict) else {}
                reasoning_tokens = _as_int(details.get("reasoning_tokens"))
                if not reasoning_tokens:
                    reasoning_tokens = _as_int(usage.get("reasoning_tokens"))
                return LLMResponse(
                    content="".join(content_parts),
                    tool_calls=tool_calls,
                    annotations=[],
                    prompt_tokens=_as_int(usage.get("prompt_tokens")),
                    completion_tokens=_as_int(usage.get("completion_tokens")),
                    finish_reason=finish,
                    usage=usage,
                    latency_ms=int((time.monotonic() - started) * 1000),
                    reasoning_tokens=reasoning_tokens,
                )
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", "replace")[:800]
                except OSError:
                    pass
                last_error = LLMError(f"HTTP {exc.code}: {detail}")
                if emitted or (
                    exc.code not in (408, 429) and exc.code < 500
                ):
                    break
            except LLMError as exc:
                last_error = exc
            except (
                urllib.error.URLError,
                TimeoutError,
                OSError,
                http.client.HTTPException,
            ) as exc:
                last_error = LLMError(f"连接失败：{exc}")
            except ValueError as exc:
                last_error = LLMError(f"响应不是合法 JSON：{exc}")
            if emitted:
                break
            if attempt < self.provider.max_retries - 1:
                time.sleep(min(2.0 * (2**attempt), 30.0))
        raise last_error or LLMError("LLM 流式调用失败")
