from __future__ import annotations

import http.client
import json
import os
import random
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .config import (
    ModelSpec,
    ProviderConfig,
    get_model,
    get_provider_config,
)


class LLMError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        emitted: bool = False,
        kind: str = "provider_error",
    ):
        super().__init__(message)
        self.emitted = emitted
        self.kind = kind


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
    cached_tokens: int = 0
    reasoning: str = ""


def _as_int(value: object) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _headers(provider: ProviderConfig) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {provider.api_key}",
    }
    # MiMo's own examples use api-key; sending both is harmless and improves
    # compatibility with its OpenAI-compatible gateway.
    if provider.name == "mimo":
        headers["api-key"] = provider.api_key
    return headers


def _reasoning_tokens(usage: dict[str, Any]) -> int:
    for key in ("output_tokens_details", "completion_tokens_details"):
        details = usage.get(key)
        if isinstance(details, dict):
            value = _as_int(details.get("reasoning_tokens"))
            if value:
                return value
    return _as_int(usage.get("reasoning_tokens"))


def _cached_tokens(usage: dict[str, Any]) -> int:
    """Read the provider-specific cached-prefix counters.

    DeepSeek Chat returns ``prompt_cache_hit_tokens``; OpenAI-compatible
    Responses endpoints (including MiMo and DeepSeek) report
    ``input_tokens_details.cached_tokens``. Some gateways use the
    ``prompt_tokens_details`` name instead.
    """

    for key in ("input_tokens_details", "prompt_tokens_details"):
        details = usage.get(key)
        if isinstance(details, dict):
            value = _as_int(details.get("cached_tokens"))
            if value:
                return value
    for key in (
        "prompt_cache_hit_tokens",
        "cached_tokens",
        "cache_read_input_tokens",
    ):
        value = _as_int(usage.get(key))
        if value:
            return value
    return 0


def _responses_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for tool in tools or []:
        if not isinstance(tool, dict):
            continue
        if tool.get("type") == "function" and isinstance(
            tool.get("function"), dict
        ):
            function = tool["function"]
            name = str(function.get("name", "")).strip()
            if not name:
                continue
            item: dict[str, Any] = {
                "type": "function",
                "name": name,
                "description": str(function.get("description", "")),
                "parameters": function.get("parameters")
                or {"type": "object", "properties": {}},
            }
            converted.append(item)
        elif tool.get("type") == "function" and tool.get("name"):
            converted.append(tool)
        else:
            # Provider-hosted tools (web_search etc.) use a different surface
            # and are not sent through the book friend Responses loop.
            continue
    return converted


def _responses_input(
    messages: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Convert Chat Completions history into stateless Responses input items.

    System messages become ``instructions``. Assistant tool calls and tool
    results are replayed explicitly, because neither MiMo nor DeepSeek can be
    trusted to keep provider-side response state for tool loops.
    """

    instructions: list[str] = []
    items: list[dict[str, Any]] = []
    seen_call_ids: set[str] = set()
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role", "")).strip()
        content = message.get("content")
        if role == "system":
            if isinstance(content, str) and content.strip():
                instructions.append(content.strip())
            continue
        if role in ("user", "assistant"):
            text = content if isinstance(content, str) else ""
            tool_calls = message.get("tool_calls")
            if role == "assistant" and isinstance(tool_calls, list):
                if text.strip():
                    items.append({"role": "assistant", "content": text})
                for call in tool_calls:
                    if not isinstance(call, dict):
                        continue
                    function = call.get("function")
                    function = function if isinstance(function, dict) else {}
                    name = str(function.get("name", "")).strip()
                    if not name:
                        continue
                    call_id = str(call.get("id") or "")
                    if call_id and call_id in seen_call_ids:
                        continue
                    if call_id:
                        seen_call_ids.add(call_id)
                    item: dict[str, Any] = {
                        "type": "function_call",
                        "call_id": call_id,
                        "name": name,
                        "arguments": str(function.get("arguments", "{}")),
                    }
                    if call_id:
                        item["id"] = call_id
                    items.append(item)
                continue
            if text:
                items.append({"role": role, "content": text})
            continue
        if role == "tool":
            call_id = str(message.get("tool_call_id") or "")
            if not call_id:
                continue
            output = content if isinstance(content, str) else json.dumps(
                content, ensure_ascii=False
            )
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": call_id,
                    "output": output,
                }
            )
    return "\n\n".join(instructions), items


def _parse_responses_output(
    payload: dict[str, Any],
) -> tuple[str, str, list[ToolCall], str]:
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    tool_calls: list[ToolCall] = []
    for item in payload.get("output", []) or []:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type == "function_call":
            name = str(item.get("name", "")).strip()
            if name:
                tool_calls.append(
                    ToolCall(
                        id=str(item.get("call_id") or item.get("id") or ""),
                        name=name,
                        arguments=str(item.get("arguments", "{}")),
                    )
                )
            continue
        if item_type == "reasoning":
            for part in item.get("summary", []) or []:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    reasoning_parts.append(part["text"])
            for part in item.get("content", []) or []:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    reasoning_parts.append(part["text"])
            continue
        if item_type == "message":
            for part in item.get("content", []) or []:
                if not isinstance(part, dict):
                    continue
                if part.get("type") in ("output_text", "text"):
                    text = part.get("text")
                    if isinstance(text, str):
                        content_parts.append(text)
    text = payload.get("output_text")
    if isinstance(text, str) and text and not content_parts:
        content_parts.append(text)
    status = str(payload.get("status", ""))
    finish = "stop" if status in ("completed", "") else status
    return "".join(content_parts), "".join(reasoning_parts), tool_calls, finish


def _responses_temperature_enabled() -> bool:
    return (
        os.environ.get("BOOKFRIEND_RESPONSES_TEMPERATURE", "on")
        .strip()
        .lower()
        not in ("", "0", "off", "none", "false")
    )


def _stream_timeout(provider: ProviderConfig) -> float:
    return provider.stream_timeout or provider.timeout


def _remaining(deadline: float | None) -> float | None:
    if deadline is None:
        return None
    return deadline - time.monotonic()


def _request_timeout(
    deadline: float | None,
    default: float,
) -> float:
    remaining = _remaining(deadline)
    if remaining is None:
        return default
    if remaining <= 0:
        raise LLMError("超过本轮时间预算", kind="deadline")
    return min(default, max(1.0, remaining))


def _retry_sleep(attempt: int, deadline: float | None) -> float:
    base = min(2.0 * (2**attempt), 30.0)
    jittered = base * random.uniform(0.5, 1.5)
    remaining = _remaining(deadline)
    if remaining is None:
        return jittered
    if remaining <= 0:
        return 0.0
    return min(jittered, remaining)


_COUNTER_LOCK = threading.Lock()
_COUNTERS: dict[str, int] = {
    "primary_attempts": 0,
    "primary_failures": 0,
    "fallback_attempts": 0,
    "fallback_success": 0,
    "fallback_failures": 0,
    "circuit_open": 0,
    "protocol_fallback_attempts": 0,
    "protocol_fallback_success": 0,
    "protocol_fallback_failures": 0,
}


def _inc_counter(name: str, amount: int = 1) -> None:
    with _COUNTER_LOCK:
        _COUNTERS[name] = _COUNTERS.get(name, 0) + amount


def llm_counters() -> dict[str, int]:
    with _COUNTER_LOCK:
        return dict(_COUNTERS)


class _CircuitBreaker:
    def __init__(self, threshold: int, cooldown_s: float):
        self.threshold = max(1, threshold)
        self.cooldown_s = max(0.0, cooldown_s)
        self.failures = 0
        self.opened_at = 0.0
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            if self.failures < self.threshold:
                return True
            return time.monotonic() - self.opened_at >= self.cooldown_s

    def success(self) -> None:
        with self._lock:
            self.failures = 0
            self.opened_at = 0.0

    def failure(self) -> None:
        with self._lock:
            self.failures += 1
            if self.failures >= self.threshold:
                self.opened_at = time.monotonic()


_BREAKER_LOCK = threading.Lock()
_BREAKERS: dict[str, _CircuitBreaker] = {}


def _breaker_for(key: str) -> _CircuitBreaker:
    with _BREAKER_LOCK:
        breaker = _BREAKERS.get(key)
        if breaker is None:
            breaker = _CircuitBreaker(
                threshold=int(
                    os.environ.get("BOOKFRIEND_CIRCUIT_FAILURES", "3") or 3
                ),
                cooldown_s=float(
                    os.environ.get("BOOKFRIEND_CIRCUIT_COOLDOWN_S", "60")
                    or 60
                ),
            )
            _BREAKERS[key] = breaker
        return breaker


def circuit_snapshot() -> dict[str, dict[str, Any]]:
    with _BREAKER_LOCK:
        return {
            key: {
                "failures": breaker.failures,
                "open": breaker.failures >= breaker.threshold,
                "opened_at": breaker.opened_at,
            }
            for key, breaker in _BREAKERS.items()
        }


class ResponsesClient:
    """Stateless OpenAI Responses client with reasoning and tool streaming."""

    protocol = "responses"

    def __init__(self, provider: ProviderConfig, model: ModelSpec):
        self.provider = provider
        self.model = model

    def _url(self) -> str:
        base = self.provider.base_url.rstrip("/")
        if base.endswith("/responses"):
            return base
        return f"{base}/responses"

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
        on_reasoning: Callable[[str], None] | None = None,
        deadline: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> LLMResponse:
        if on_delta is not None or on_reasoning is not None:
            return self._stream(
                messages,
                tools=tools,
                tool_choice=tool_choice,
                max_tokens=max_tokens,
                temperature=temperature,
                extra_body=extra_body,
                on_delta=on_delta,
                on_reasoning=on_reasoning,
                deadline=deadline,
                cancel_check=cancel_check,
            )
        return self._complete(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            max_tokens=max_tokens,
            temperature=temperature,
            extra_body=extra_body,
            deadline=deadline,
            cancel_check=cancel_check,
        )

    def _payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None,
        tool_choice: str | dict[str, Any] | None,
        max_tokens: int | None,
        extra_body: dict[str, Any] | None,
        stream: bool,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        instructions, items = _responses_input(messages)
        payload: dict[str, Any] = {
            "model": self.model.model,
            "input": items,
            "max_output_tokens": max_tokens
            or self.provider.max_output_tokens,
            "stream": stream,
            "store": False,
        }
        if temperature is not None and _responses_temperature_enabled():
            payload["temperature"] = temperature
        if instructions:
            payload["instructions"] = instructions
        converted_tools = _responses_tools(tools)
        if converted_tools:
            payload["tools"] = converted_tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice
        for key, value in (extra_body or {}).items():
            # The chat-completions ``thinking`` switch has no Responses
            # equivalent; drop it rather than sending an invalid field.
            if key == "thinking":
                continue
            payload[key] = value
        return payload

    def _complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None,
        tool_choice: str | dict[str, Any] | None,
        max_tokens: int | None,
        extra_body: dict[str, Any] | None,
        temperature: float | None = None,
        deadline: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> LLMResponse:
        payload = self._payload(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            max_tokens=max_tokens,
            extra_body=extra_body,
            stream=False,
            temperature=temperature,
        )
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        last_error: Exception | None = None
        for attempt in range(self.provider.max_retries):
            if cancel_check is not None and cancel_check():
                raise LLMError("用户已取消", kind="cancelled")
            request = urllib.request.Request(
                self._url(),
                data=body,
                headers=_headers(self.provider),
                method="POST",
            )
            started = time.monotonic()
            try:
                with urllib.request.urlopen(
                    request,
                    timeout=_request_timeout(
                        deadline,
                        self.provider.timeout,
                    ),
                ) as resp:
                    raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise LLMError(f"响应不是对象：{raw[:300]}")
                if data.get("error"):
                    raise LLMError(
                        f"Responses 错误：{data.get('error')}"
                    )
                text, reasoning, calls, finish = _parse_responses_output(data)
                usage = data.get("usage")
                usage = usage if isinstance(usage, dict) else {}
                return LLMResponse(
                    content=text,
                    tool_calls=calls,
                    annotations=[],
                    prompt_tokens=_as_int(
                        usage.get("input_tokens")
                        or usage.get("prompt_tokens")
                    ),
                    completion_tokens=_as_int(
                        usage.get("output_tokens")
                        or usage.get("completion_tokens")
                    ),
                    finish_reason=finish,
                    usage=usage,
                    latency_ms=int((time.monotonic() - started) * 1000),
                    reasoning_tokens=_reasoning_tokens(usage),
                    cached_tokens=_cached_tokens(usage),
                    reasoning=reasoning,
                )
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", "replace")[:800]
                except OSError:
                    pass
                kind = (
                    "rate_limit"
                    if exc.code == 429
                    else "unavailable"
                    if exc.code >= 500 or exc.code == 408
                    else "request_error"
                )
                last_error = LLMError(
                    f"HTTP {exc.code}: {detail}",
                    kind=kind,
                )
                if exc.code not in (408, 429) and exc.code < 500:
                    break
            except LLMError as exc:
                last_error = exc
            except TimeoutError as exc:
                last_error = LLMError(f"请求超时：{exc}", kind="timeout")
            except (
                urllib.error.URLError,
                OSError,
                http.client.HTTPException,
            ) as exc:
                kind = (
                    "timeout"
                    if isinstance(getattr(exc, "reason", None), TimeoutError)
                    else "network"
                )
                last_error = LLMError(f"连接失败：{exc}", kind=kind)
            except ValueError as exc:
                last_error = LLMError(
                    f"响应不是合法 JSON：{exc}",
                    kind="invalid_response",
                )
            if attempt < self.provider.max_retries - 1:
                time.sleep(_retry_sleep(attempt, deadline))
        raise last_error or LLMError("Responses 调用失败")

    def _stream(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None,
        tool_choice: str | dict[str, Any] | None,
        max_tokens: int | None,
        extra_body: dict[str, Any] | None,
        on_delta: Callable[[str], None] | None,
        on_reasoning: Callable[[str], None] | None,
        temperature: float | None = None,
        deadline: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> LLMResponse:
        payload = self._payload(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            max_tokens=max_tokens,
            extra_body=extra_body,
            stream=True,
            temperature=temperature,
        )
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        last_error: Exception | None = None
        for attempt in range(self.provider.max_retries):
            if cancel_check is not None and cancel_check():
                raise LLMError("用户已取消", kind="cancelled")
            emitted = False
            started = time.monotonic()
            content_parts: list[str] = []
            reasoning_parts: list[str] = []
            call_slots: dict[str, dict[str, Any]] = {}
            call_order: list[str] = []
            usage: dict[str, Any] = {}
            finish = ""
            request = urllib.request.Request(
                self._url(),
                data=body,
                headers=_headers(self.provider),
                method="POST",
            )
            try:
                with urllib.request.urlopen(
                    request,
                    timeout=_request_timeout(
                        deadline,
                        _stream_timeout(self.provider),
                    ),
                ) as resp:
                    if cancel_check is not None:

                        def watch_cancel() -> None:
                            while True:
                                time.sleep(0.2)
                                is_closed = getattr(resp, "isclosed", None)
                                if callable(is_closed) and is_closed():
                                    return
                                if cancel_check():
                                    try:
                                        resp.close()
                                    except Exception:  # noqa: BLE001
                                        pass
                                    return

                        threading.Thread(
                            target=watch_cancel,
                            daemon=True,
                        ).start()
                    current_event = ""
                    for raw_line in resp:
                        if cancel_check is not None and cancel_check():
                            raise LLMError(
                                "用户已取消",
                                emitted=emitted,
                                kind="cancelled",
                            )
                        if (
                            deadline is not None
                            and time.monotonic() >= deadline
                        ):
                            raise LLMError(
                                "超过本轮时间预算",
                                emitted=emitted,
                                kind="deadline",
                            )
                        line = raw_line.decode("utf-8", "replace").strip()
                        if not line:
                            current_event = ""
                            continue
                        if line.startswith(":"):
                            continue
                        if line.startswith("event:"):
                            current_event = line[6:].strip()
                            continue
                        if not line.startswith("data:"):
                            continue
                        data_text = line[5:].strip()
                        if data_text == "[DONE]":
                            break
                        try:
                            event = json.loads(data_text)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(event, dict):
                            continue
                        name = str(event.get("type") or current_event)
                        if name in ("response.failed", "response.error", "error"):
                            raise LLMError(
                                f"Responses 流错误：{event}"
                            )
                        if name == "response.output_item.added":
                            item = event.get("item")
                            if isinstance(item, dict) and item.get(
                                "type"
                            ) == "function_call":
                                key = str(
                                    item.get("id")
                                    or item.get("call_id")
                                    or event.get("output_index", len(call_slots))
                                )
                                slot = call_slots.setdefault(
                                    key,
                                    {
                                        "id": str(
                                            item.get("call_id")
                                            or item.get("id")
                                            or ""
                                        ),
                                        "name": str(item.get("name") or ""),
                                        "arguments": str(
                                            item.get("arguments") or ""
                                        ),
                                        "item_id": str(item.get("id") or ""),
                                    },
                                )
                                if key not in call_order:
                                    call_order.append(key)
                        elif name == "response.function_call_arguments.delta":
                            key = str(
                                event.get("item_id")
                                or event.get("call_id")
                                or (
                                    call_order[-1]
                                    if call_order
                                    else "0"
                                )
                            )
                            if key not in call_slots:
                                call_slots[key] = {
                                    "id": str(event.get("call_id") or ""),
                                    "name": str(event.get("name") or ""),
                                    "arguments": "",
                                    "item_id": str(event.get("item_id") or ""),
                                }
                                call_order.append(key)
                            delta = event.get("delta")
                            if isinstance(delta, str):
                                call_slots[key]["arguments"] += delta
                        elif name == "response.function_call_arguments.done":
                            key = str(
                                event.get("item_id")
                                or event.get("call_id")
                                or (
                                    call_order[-1]
                                    if call_order
                                    else "0"
                                )
                            )
                            slot = call_slots.setdefault(
                                key,
                                {
                                    "id": str(event.get("call_id") or ""),
                                    "name": "",
                                    "arguments": "",
                                    "item_id": str(event.get("item_id") or ""),
                                },
                            )
                            if key not in call_order:
                                call_order.append(key)
                            if isinstance(event.get("name"), str):
                                slot["name"] = event["name"]
                            if isinstance(event.get("call_id"), str):
                                slot["id"] = event["call_id"]
                            if isinstance(event.get("arguments"), str):
                                slot["arguments"] = event["arguments"]
                        elif name == "response.output_item.done":
                            item = event.get("item")
                            if isinstance(item, dict) and item.get(
                                "type"
                            ) == "function_call":
                                key = str(
                                    item.get("id")
                                    or item.get("call_id")
                                    or (
                                        call_order[-1]
                                        if call_order
                                        else "0"
                                    )
                                )
                                slot = call_slots.setdefault(
                                    key,
                                    {
                                        "id": "",
                                        "name": "",
                                        "arguments": "",
                                        "item_id": "",
                                    },
                                )
                                if key not in call_order:
                                    call_order.append(key)
                                slot["id"] = str(
                                    item.get("call_id")
                                    or item.get("id")
                                    or slot.get("id")
                                    or ""
                                )
                                slot["name"] = str(
                                    item.get("name") or slot.get("name") or ""
                                )
                                slot["arguments"] = str(
                                    item.get("arguments")
                                    if item.get("arguments") is not None
                                    else slot.get("arguments") or ""
                                )
                                slot["item_id"] = str(
                                    item.get("id") or slot.get("item_id") or ""
                                )
                        elif name in (
                            "response.reasoning_text.delta",
                            "response.reasoning_summary_text.delta",
                        ):
                            delta = event.get("delta")
                            if isinstance(delta, str) and delta:
                                reasoning_parts.append(delta)
                                emitted = True
                                if on_reasoning is not None:
                                    on_reasoning(delta)
                        elif name == "response.output_text.delta":
                            delta = event.get("delta")
                            if isinstance(delta, str) and delta:
                                content_parts.append(delta)
                                emitted = True
                                if on_delta is not None:
                                    on_delta(delta)
                        elif name in ("response.completed", "response.incomplete"):
                            response = event.get("response")
                            if isinstance(response, dict):
                                usage = (
                                    response.get("usage")
                                    if isinstance(
                                        response.get("usage"), dict
                                    )
                                    else usage
                                )
                                finish = str(
                                    response.get("status")
                                    or event.get("type")
                                    or finish
                                )
                                if not content_parts:
                                    text, reasoning, calls, parsed_finish = (
                                        _parse_responses_output(response)
                                    )
                                    if text:
                                        content_parts.append(text)
                                    if reasoning:
                                        reasoning_parts.append(reasoning)
                                    if calls:
                                        for call in calls:
                                            key = call.id or call.name
                                            if key in call_slots:
                                                continue
                                            call_slots[key] = {
                                                "id": call.id,
                                                "name": call.name,
                                                "arguments": call.arguments,
                                                "item_id": "",
                                            }
                                            call_order.append(key)
                                    if parsed_finish:
                                        finish = parsed_finish
                tool_calls: list[ToolCall] = []
                seen_calls: set[str] = set()
                for key in call_order:
                    slot = call_slots.get(key, {})
                    name = str(slot.get("name") or "").strip()
                    if not name:
                        continue
                    call_id = str(slot.get("id") or "")
                    identity = call_id or f"{name}:{slot.get('arguments')}"
                    if identity in seen_calls:
                        continue
                    seen_calls.add(identity)
                    tool_calls.append(
                        ToolCall(
                            id=call_id,
                            name=name,
                            arguments=str(slot.get("arguments") or "{}"),
                        )
                    )
                if not finish:
                    finish = "tool_calls" if tool_calls else "stop"
                elif finish == "completed":
                    finish = "tool_calls" if tool_calls else "stop"
                return LLMResponse(
                    content="".join(content_parts),
                    tool_calls=tool_calls,
                    annotations=[],
                    prompt_tokens=_as_int(
                        usage.get("input_tokens")
                        or usage.get("prompt_tokens")
                    ),
                    completion_tokens=_as_int(
                        usage.get("output_tokens")
                        or usage.get("completion_tokens")
                    ),
                    finish_reason=finish,
                    usage=usage,
                    latency_ms=int((time.monotonic() - started) * 1000),
                    reasoning_tokens=_reasoning_tokens(usage),
                    cached_tokens=_cached_tokens(usage),
                    reasoning="".join(reasoning_parts),
                )
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", "replace")[:800]
                except OSError:
                    pass
                kind = (
                    "rate_limit"
                    if exc.code == 429
                    else "unavailable"
                    if exc.code >= 500 or exc.code == 408
                    else "request_error"
                )
                last_error = LLMError(
                    f"HTTP {exc.code}: {detail}",
                    emitted=emitted,
                    kind=kind,
                )
                if emitted or (exc.code not in (408, 429) and exc.code < 500):
                    break
            except LLMError as exc:
                if emitted:
                    exc.emitted = True
                last_error = exc
            except TimeoutError as exc:
                if cancel_check is not None and cancel_check():
                    raise LLMError(
                        "用户已取消",
                        emitted=emitted,
                        kind="cancelled",
                    ) from exc
                last_error = LLMError(
                    f"请求超时：{exc}",
                    emitted=emitted,
                    kind="timeout",
                )
            except (
                urllib.error.URLError,
                OSError,
                http.client.HTTPException,
            ) as exc:
                if cancel_check is not None and cancel_check():
                    raise LLMError(
                        "用户已取消",
                        emitted=emitted,
                        kind="cancelled",
                    ) from exc
                kind = (
                    "timeout"
                    if isinstance(getattr(exc, "reason", None), TimeoutError)
                    else "network"
                )
                last_error = LLMError(
                    f"连接失败：{exc}",
                    emitted=emitted,
                    kind=kind,
                )
            except ValueError as exc:
                if cancel_check is not None and cancel_check():
                    raise LLMError(
                        "用户已取消",
                        emitted=emitted,
                        kind="cancelled",
                    ) from exc
                last_error = LLMError(
                    f"响应不是合法 JSON：{exc}",
                    emitted=emitted,
                    kind="invalid_response",
                )
            if emitted:
                break
            if attempt < self.provider.max_retries - 1:
                time.sleep(_retry_sleep(attempt, deadline))
        raise last_error or LLMError("Responses 流式调用失败", emitted=True)


class ResilientClient:
    """Primary model/provider, then a configured fallback, with a breaker."""

    def __init__(
        self,
        primary: Any,
        fallback: Any,
        *,
        primary_key: str,
        fallback_key: str,
        breaker: _CircuitBreaker,
    ):
        self.primary = primary
        self.fallback = fallback
        self.primary_key = primary_key
        self.fallback_key = fallback_key
        self.last_protocol = str(getattr(primary, "protocol", ""))
        self.last_fallback_reason = ""
        self._breaker = breaker

    @property
    def protocol(self) -> str:
        return str(getattr(self.primary, "protocol", ""))

    def _fallback(self, kwargs: dict[str, Any]) -> LLMResponse:
        _inc_counter("fallback_attempts")
        try:
            response = self.fallback.chat(**kwargs)
        except LLMError as exc:
            _inc_counter("fallback_failures")
            raise LLMError(
                (
                    f"主模型不可用（{self.last_fallback_reason}）；"
                    f"备模型也失败（{exc}）"
                ),
                emitted=exc.emitted,
                kind=exc.kind,
            ) from exc
        _inc_counter("fallback_success")
        self.last_protocol = str(
            getattr(self.fallback, "last_protocol", "")
            or getattr(self.fallback, "protocol", "")
        )
        return response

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
        on_reasoning: Callable[[str], None] | None = None,
        deadline: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> LLMResponse:
        kwargs = {
            "messages": messages,
            "tools": tools,
            "tool_choice": tool_choice,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "extra_body": extra_body,
            "on_delta": on_delta,
            "on_reasoning": on_reasoning,
            "deadline": deadline,
            "cancel_check": cancel_check,
        }
        if not self._breaker.allow():
            _inc_counter("circuit_open")
            self.last_fallback_reason = f"circuit_open:{self.primary_key}"
            if self.fallback is None:
                raise LLMError(
                    f"主模型熔断中：{self.primary_key}",
                    kind="circuit_open",
                )
            return self._fallback(kwargs)

        _inc_counter("primary_attempts")
        try:
            response = self.primary.chat(**kwargs)
        except LLMError as exc:
            if exc.emitted:
                raise
            _inc_counter("primary_failures")
            self._breaker.failure()
            self.last_fallback_reason = f"{exc.kind}: {str(exc)[:200]}"
            if self.fallback is None:
                raise
            return self._fallback(kwargs)
        self._breaker.success()
        self.last_fallback_reason = ""
        self.last_protocol = str(
            getattr(self.primary, "last_protocol", "")
            or getattr(self.primary, "protocol", "")
        )
        return response


class FallbackClient:
    """Try the primary protocol, fall back before any token has been shown."""

    protocol = "responses_with_chat_fallback"

    def __init__(
        self,
        primary: ResponsesClient | ChatClient,
        fallback: ResponsesClient | ChatClient,
    ):
        self.primary = primary
        self.fallback = fallback
        self.last_protocol = primary.protocol
        self.last_fallback_reason = ""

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
        on_reasoning: Callable[[str], None] | None = None,
        deadline: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> LLMResponse:
        kwargs = {
            "tools": tools,
            "tool_choice": tool_choice,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "extra_body": extra_body,
            "on_delta": on_delta,
            "deadline": deadline,
            "cancel_check": cancel_check,
        }
        try:
            response = self.primary.chat(
                messages, **kwargs, on_reasoning=on_reasoning
            )
            self.last_protocol = self.primary.protocol
            return response
        except LLMError as exc:
            if getattr(exc, "emitted", False):
                raise
            self.last_fallback_reason = str(exc)[:300]
            self.last_protocol = self.fallback.protocol
            fallback_extra = dict(extra_body or {})
            if "reasoning" in fallback_extra:
                fallback_extra.pop("reasoning", None)
                fallback_extra["thinking"] = {"type": "disabled"}
            kwargs["extra_body"] = fallback_extra or None
            _inc_counter("protocol_fallback_attempts")
            try:
                response = self.fallback.chat(
                    messages, **kwargs, on_reasoning=on_reasoning
                )
            except LLMError:
                _inc_counter("protocol_fallback_failures")
                raise
            _inc_counter("protocol_fallback_success")
            return response


def make_client(
    provider: ProviderConfig,
    model: ModelSpec,
    protocol: str | None = None,
    *,
    fallback: bool | None = None,
) -> ChatClient | ResponsesClient | FallbackClient:
    name = (
        protocol
        or os.environ.get("BOOKFRIEND_PROTOCOL")
        or "responses"
    ).strip().lower()
    primary: ResponsesClient | ChatClient
    if name in ("chat", "chat_completions", "chat-completions", "completion"):
        primary = ChatClient(provider, model)
    elif name in ("responses", "response"):
        primary = ResponsesClient(provider, model)
    else:
        raise ValueError(f"未知协议：{name}")
    if fallback is None:
        fallback = primary.protocol == "responses" and os.environ.get(
            "BOOKFRIEND_PROTOCOL_FALLBACK", "chat_completions"
        ).strip().lower() not in ("", "0", "none", "off", "false")
    if fallback and primary.protocol == "responses":
        return FallbackClient(primary, ChatClient(provider, model))
    return primary


def make_resilient_client(
    provider: ProviderConfig,
    model: ModelSpec,
    fallback_alias: str = "",
) -> Any:
    """Primary client plus an optional cross-model fallback.

    The fallback is intentionally best-effort: an unknown alias or a missing
    API key must not prevent the primary model from working.
    """

    primary = make_client(provider, model)
    alias = str(fallback_alias or "").strip()
    if not alias:
        return primary
    try:
        fallback_model = get_model(alias)
    except Exception:  # noqa: BLE001 - fallback config is optional
        return primary
    if (
        fallback_model.provider == model.provider
        and fallback_model.model == model.model
    ):
        return primary
    try:
        fallback_provider = get_provider_config(fallback_model.provider)
    except Exception:  # noqa: BLE001 - fallback config is optional
        return primary
    if not fallback_provider.api_key:
        return primary
    fallback = make_client(
        fallback_provider,
        fallback_model,
        fallback=False,
    )
    primary_key = f"{model.provider}/{model.model}"
    fallback_key = f"{fallback_model.provider}/{fallback_model.model}"
    return ResilientClient(
        primary,
        fallback,
        primary_key=primary_key,
        fallback_key=fallback_key,
        breaker=_breaker_for(primary_key),
    )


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
    protocol = "chat_completions"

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
        on_reasoning: Callable[[str], None] | None = None,
        deadline: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> LLMResponse:
        if on_delta is not None or on_reasoning is not None:
            return self._chat_stream(
                messages,
                tools=tools,
                tool_choice=tool_choice,
                max_tokens=max_tokens,
                temperature=temperature,
                extra_body=extra_body,
                on_delta=on_delta,
                on_reasoning=on_reasoning,
                deadline=deadline,
                cancel_check=cancel_check,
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
            if cancel_check is not None and cancel_check():
                raise LLMError("用户已取消", kind="cancelled")
            request = urllib.request.Request(
                self._url(),
                data=body,
                headers=headers,
                method="POST",
            )
            started = time.monotonic()
            try:
                with urllib.request.urlopen(
                    request,
                    timeout=_request_timeout(
                        deadline,
                        self.provider.timeout,
                    ),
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
                reasoning = message.get("reasoning_content")
                if not isinstance(reasoning, str):
                    reasoning = message.get("reasoning")
                reasoning = reasoning if isinstance(reasoning, str) else ""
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
                    cached_tokens=_cached_tokens(usage),
                    reasoning=reasoning,
                )
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", "replace")[:800]
                except OSError:
                    pass
                kind = (
                    "rate_limit"
                    if exc.code == 429
                    else "unavailable"
                    if exc.code >= 500 or exc.code == 408
                    else "request_error"
                )
                last_error = LLMError(
                    f"HTTP {exc.code}: {detail}",
                    kind=kind,
                )
                if exc.code not in (408, 429) and exc.code < 500:
                    break
            except LLMError as exc:
                last_error = exc
            except TimeoutError as exc:
                last_error = LLMError(f"请求超时：{exc}", kind="timeout")
            except (
                urllib.error.URLError,
                OSError,
                http.client.HTTPException,
            ) as exc:
                kind = (
                    "timeout"
                    if isinstance(getattr(exc, "reason", None), TimeoutError)
                    else "network"
                )
                last_error = LLMError(f"连接失败：{exc}", kind=kind)
            except ValueError as exc:
                last_error = LLMError(
                    f"响应不是合法 JSON：{exc}",
                    kind="invalid_response",
                )
            if attempt < self.provider.max_retries - 1:
                time.sleep(_retry_sleep(attempt, deadline))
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
        on_delta: Callable[[str], None] | None,
        on_reasoning: Callable[[str], None] | None = None,
        deadline: float | None = None,
        cancel_check: Callable[[], bool] | None = None,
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
            if cancel_check is not None and cancel_check():
                raise LLMError("用户已取消", kind="cancelled")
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
                reasoning_parts: list[str] = []
                tool_parts: dict[int, dict[str, str]] = {}
                usage: dict[str, Any] = {}
                finish = ""
                with urllib.request.urlopen(
                    request,
                    timeout=_request_timeout(
                        deadline,
                        _stream_timeout(self.provider),
                    ),
                ) as resp:
                    if cancel_check is not None:

                        def watch_cancel() -> None:
                            while True:
                                time.sleep(0.2)
                                is_closed = getattr(resp, "isclosed", None)
                                if callable(is_closed) and is_closed():
                                    return
                                if cancel_check():
                                    try:
                                        resp.close()
                                    except Exception:  # noqa: BLE001
                                        pass
                                    return

                        threading.Thread(
                            target=watch_cancel,
                            daemon=True,
                        ).start()
                    for raw_line in resp:
                        if cancel_check is not None and cancel_check():
                            raise LLMError(
                                "用户已取消",
                                emitted=emitted,
                                kind="cancelled",
                            )
                        if (
                            deadline is not None
                            and time.monotonic() >= deadline
                        ):
                            raise LLMError(
                                "超过本轮时间预算",
                                emitted=emitted,
                                kind="deadline",
                            )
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
                        reasoning = delta.get("reasoning_content")
                        if not isinstance(reasoning, str):
                            reasoning = delta.get("reasoning")
                        if isinstance(reasoning, str) and reasoning:
                            reasoning_parts.append(reasoning)
                            emitted = True
                            if on_reasoning is not None:
                                on_reasoning(reasoning)
                        text = delta.get("content")
                        if isinstance(text, str) and text:
                            content_parts.append(text)
                            emitted = True
                            if on_delta is not None:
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
                    cached_tokens=_cached_tokens(usage),
                    reasoning="".join(reasoning_parts),
                )
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", "replace")[:800]
                except OSError:
                    pass
                kind = (
                    "rate_limit"
                    if exc.code == 429
                    else "unavailable"
                    if exc.code >= 500 or exc.code == 408
                    else "request_error"
                )
                last_error = LLMError(
                    f"HTTP {exc.code}: {detail}",
                    emitted=emitted,
                    kind=kind,
                )
                if emitted or (
                    exc.code not in (408, 429) and exc.code < 500
                ):
                    break
            except LLMError as exc:
                if emitted:
                    exc.emitted = True
                last_error = exc
            except TimeoutError as exc:
                if cancel_check is not None and cancel_check():
                    raise LLMError(
                        "用户已取消",
                        emitted=emitted,
                        kind="cancelled",
                    ) from exc
                last_error = LLMError(
                    f"请求超时：{exc}",
                    emitted=emitted,
                    kind="timeout",
                )
            except (
                urllib.error.URLError,
                OSError,
                http.client.HTTPException,
            ) as exc:
                if cancel_check is not None and cancel_check():
                    raise LLMError(
                        "用户已取消",
                        emitted=emitted,
                        kind="cancelled",
                    ) from exc
                kind = (
                    "timeout"
                    if isinstance(getattr(exc, "reason", None), TimeoutError)
                    else "network"
                )
                last_error = LLMError(
                    f"连接失败：{exc}",
                    emitted=emitted,
                    kind=kind,
                )
            except ValueError as exc:
                if cancel_check is not None and cancel_check():
                    raise LLMError(
                        "用户已取消",
                        emitted=emitted,
                        kind="cancelled",
                    ) from exc
                last_error = LLMError(
                    f"响应不是合法 JSON：{exc}",
                    emitted=emitted,
                    kind="invalid_response",
                )
            if emitted:
                break
            if attempt < self.provider.max_retries - 1:
                time.sleep(_retry_sleep(attempt, deadline))
        raise last_error or LLMError("LLM 流式调用失败", emitted=True)
