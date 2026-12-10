# V1-02b：Anthropic Messages adapter（DeepSeek + MiMo）

> 父计划：`docs/开发404.md`
>
> 状态：设计文档，待用户确认；未实现
>
> 日期：2026-12-11
>
> DSH 基线：`da0d9842537f4ce472691d53ad9467eaa5a0b0a8`
>
> 官方文档核对日期：2026-12-11

## 1. 目标

在 V1-02a 的 provider-neutral runtime 之上，新增一个共享的 `AnthropicMessagesAdapter`，同时服务：

- DeepSeek Messages：`https://api.deepseek.com/anthropic`
- MiMo Messages：当前 token-plan 控制台为 `https://token-plan-cn.xiaomimimo.com/anthropic`；官方公共示例为 `https://api.xiaomimimo.com/anthropic`

V1-02b 只做协议适配：

- Anthropic Messages 请求序列化；
- SSE 流式翻译；
- text / thinking / tool_use / tool_result；
- thinking signature 的保存与回放；
- usage、stop reason、refusal/content_filter、empty、malformed 映射；
- DeepSeek / MiMo 两条真实路由的 smoke test；
- 复用 V1-02a 的 runtime、transport、SSE、assembler、attempt、retry、fallback。

不做：

- files / images / audio / video；
- deferred tools；
- tool addition / removal；
- in-history system update；
- request extensions / pricing / compaction header；
- Session 写入；
- API / 前端 / server；
- 修改 V1-02a 的公共契约。

## 2. 非目标

1. **不写 Session**。V1-02b 只产生 `StreamChunk` / attempt 帧；`assistant/message`、`assistant/attempt` 仍由 V1-04 落账。
2. **不改 runtime**。`LlmRuntime`、`RetryExecutor`、`FallbackExecutor`、`BlockAssembler` 的公共签名不变；如果需要新增字段，先修 V1-02a 并重新审查。
3. **不做多模态**。当前书友小说问答不需要 image/audio/video；MiMo 和 DeepSeek 的 image 能力后置。
4. **不做 deferred tools / tool update**。这两项属于 V1-03/V1-04 的工具生命周期，不在 02b。
5. **不做 provider 插件化**。一个 `AnthropicMessagesAdapter` 类，用配置区分 DeepSeek/MiMo，不做插件市场或多协议继承树。
6. **不把官方 provider 文档当 DSH 事实**。DSH 源码决定 harness 行为；官方文档决定 wire 兼容性。两者冲突时分别记录。

## 3. Wiki 主张

| wiki 页面 | 主张 | 核对结果 | V1-02b 用途 |
|---|---|---|---|
| `12-llm-streaming.md` | DSH DeepSeek adapter 使用 Messages 协议；`StreamChunk`、usage、retry、cancel 由统一 runtime 处理 | 与 `packages/llm/llm-deepseek` 和 `packages/llm/llm` 源码一致 | 02b 只新增 adapter，不复制 runtime |
| `12-llm-streaming.md` | DeepSeek Messages 的 `message_start` / `content_block_*` / `message_delta` / `message_stop` 生命周期；usage 在 finish 前 | 与 `translate.ts` 一致 | SSE 翻译契约 |
| `12-llm-streaming.md` | thinking signature 通过 replay metadata 保存；跨 adapter 不透明 | 与 `replay.ts`、`serialize.ts` 一致 | 02b replay 设计 |
| `03-session.md` | `assistant/message` 携带 message/stream/usage/replay；空 content 不进入 derived history | 与 02a 实现一致 | 02b 不写 Session，但产物形状必须可被 V1-04 使用 |
| `05-agent-loop.md` | 失败先写 `assistant/attempt`，成功写 `assistant/message` | 与 02a attempt 帧设计一致 | 02b 只产生 attempt 结果 |
| `06-tools.md` | 模型 tool-call 保留原始 JSON 字符串；工具执行属于 tool runtime | 与 DSH `ToolCallBlock` / 02a 类型一致 | 02b 把 Messages `tool_use.input` 转成 arguments string |
| `17-migration-saas.md` | Phase 2 把旧 LLM 客户端迁到 adapter；DeepSeek/MiMo 路由可逐步切换 | 属于迁移计划 | 02b 的真实 smoke 是切换前的证据 |

**结论**：wiki 12 对 DSH DeepSeek Messages 的研究仍然有效。MiMo 是同一协议的另一家 provider，官方文档补充了 provider 差异；不改变 DSH 的 runtime 事实。

## 4. DSH 源码证据

### 4.1 Messages 请求是 Anthropic 子集

**Evidence** `packages/llm/llm-deepseek/src/wire-types.ts:9-41`

```ts
export type WireBlock = WireInput
  | { type: 'tool_addition' | 'tool_removal'; tool: { type: 'tool_reference'; name: string } }
  | { type: 'thinking'; thinking: string; signature?: string }
  | { type: 'tool_use'; id: string; name: string; input: Record<string, unknown> }
  | { type: 'tool_result'; tool_use_id: string; content: WireInput[]; is_error?: boolean }

export type WireRequest = {
  model: string
  stream: true
  max_tokens: number
  messages: WireMessage[]
  system?: string
  thinking: { type: 'enabled' | 'disabled' }
  output_config?: { effort: 'low' | 'high' | 'max' }
  temperature?: number
  stop_sequences?: string[]
  tools?: { name; description; input_schema; defer_loading?: true }[]
}
```

**判断**：02b 实现这个子集，但不实现 `tool_addition` / `tool_removal` / `defer_loading`（明确非目标）。

### 4.2 请求序列化

**Evidence** `packages/llm/llm-deepseek/src/serialize.ts:27-40`

```ts
function assistant(message: Message, model: string, onReplayDegrade?): WireBlock[] {
  const replay = readReplay(message, model, onReplayDegrade)
  return message.content.flatMap((block, index): WireBlock | WireBlock[] => {
    switch (block.type) {
      case 'text': return block.text.length === 0 ? [] : { type: 'text', text: block.text }
      case 'reasoning': return {
        type: 'thinking', thinking: block.text,
        ...replay?.[index]?.signature === undefined ? {} : { signature: replay[index].signature },
      }
      case 'tool-call': return { type: 'tool_use', id: block.id, name: block.name, input: toolInput(block.arguments) }
      default: return unsupported(`assistant content ${block.type}`)
    }
  })
}
```

**Evidence** `serialize.ts:107-129`

```ts
    if (message.role === 'system') {
      if (message.content.some(block => block.type !== 'text')) return unsupported('non-text system message')
      const text = extractTextContent(message.content, { separator: '\n\n', trim: true })
      if (text.length === 0) continue
      if (inHistory && messages.length > 0) {
        systemUpdates.push({ role: 'system', content: [{ type: 'text', text }] })
      } else {
        historySystem = [historySystem, text].filter(Boolean).join('\n\n')
      }
      continue
    }
    const content: WireBlock[] = message.role === 'assistant'
      ? assistant(message, options.model, onReplayDegrade)
      : message.role === 'tool'
        ? [{ type: 'tool_result', tool_use_id: message.toolCallId, content: input(message.content), ...message.isError === undefined ? {} : { is_error: message.isError } }]
        : message.content.flatMap((block): WireBlock[] => input([block]))
```

**Evidence** `serialize.ts:151-167`

```ts
  return {
    model: options.model, stream: true, messages,
    max_tokens: options.maxTokens ?? model?.maxTokens ?? connection.maxTokens,
    thinking: { type: effort === 'off' ? 'disabled' : 'enabled' },
    ...effort === 'off' ? {} : { output_config: { effort: effort as 'low' | 'high' | 'max' } },
    ...system.length === 0 ? {} : { system },
    ...options.temperature === undefined ? {} : { temperature: options.temperature },
    ...options.stop === undefined ? {} : { stop_sequences: options.stop },
    ...options.tools === undefined ? {} : { tools: ... },
  }
```

**判断**：

- 02b 使用相同 request 形状；
- `reasoning` block 只通过 replay signature 回放；
- tool-call 的 `arguments` 字符串要解析成 object 再发给 Messages；
- tool result 是 user message 内的 `tool_result` block；
- 02b 不支持 `in-history` system update；只接受 leading system。

### 4.3 SSE 翻译

**Evidence** `packages/llm/llm-deepseek/src/translate.ts:46-64`

```ts
function startBlock(event, index): Block {
  const native = object(event.content_block)
  switch (native.type) {
    case 'text': content = { type: 'text', text: string(native.text) }; replay = { type: 'text' }; break
    case 'thinking':
      content = { type: 'reasoning', text: string(native.thinking) }
      replay = { type: 'reasoning', ...native.signature === undefined ? {} : { signature: string(native.signature) } }
      break
    case 'tool_use':
      content = { type: 'tool-call', id: ..., name: ..., arguments: JSON.stringify(object(native.input)) }
      if (!content.id || !content.name) return malformed('empty tool identity')
      replay = { type: 'tool-call' }
      break
  }
}
```

**Evidence** `translate.ts:66-89`

```ts
  if (delta.type === 'text_delta' && content.type === 'text') { ... text-delta }
  if (delta.type === 'thinking_delta' && content.type === 'reasoning') { ... reasoning-delta }
  if (delta.type === 'signature_delta' && content.type === 'reasoning') { replay.signature += ...; return undefined }
  if (delta.type === 'input_json_delta' && content.type === 'tool-call') { ... tool-call-delta }
```

**Evidence** `translate.ts:112-119`

```ts
function stopReason(raw) {
  switch (raw) {
    case 'end_turn': case 'stop_sequence': return { kind: 'stop' }
    case 'tool_use': return { kind: 'tool-calls' }
    case 'max_tokens': return { kind: 'max-tokens' }
    default: return malformed(`unsupported stop reason ${String(raw)}`)
  }
}
```

**Evidence** `translate.ts:172-188`

```ts
      usage.totalTokens = usage.inputTokens + usage.outputTokens + (usage.cacheReadTokens ?? 0) + (usage.cacheWriteTokens ?? 0)
      if (refused !== undefined) {
        yield { type: 'usage', usage }
        throw refused
      }
      if (reason === undefined || [...blocks.values()].some(block => !block.closed)) return malformed(...)
      if (blocks.size === 0 && reason.kind === 'stop') throw new LlmError('... no content', 'EMPTY_RESPONSE')
      if (reason.kind !== 'max-tokens') {
        for (const { content } of blocks.values()) {
          if (content.type === 'tool-call') checkToolArguments(content)
        }
      }
      yield { type: 'usage', usage }
      yield { type: 'finish', reason, replayState: replayState(model, [...]) }
```

**判断**：

- 02b 的 SSE 翻译遵循同一生命周期；
- 02b 需要扩展 stop reason：MiMo 的 `content_filter` / `repetition_truncation`，DeepSeek 的 `refusal`；
- 02b 只做 text/thinking/tool-call，不做 service/server tool blocks。

### 4.4 thinking replay

**Evidence** `replay.ts:7-10, 29-31, 39-64`

```ts
export interface ReplayBlock {
  type: 'text' | 'reasoning' | 'tool-call'
  signature?: string
}

export function replayState(model: string, blocks: ReplayBlock[]): ReplayEnvelope {
  return { response: { kind: 'deepseek-messages', version: 1, model }, blocks }
}

export function readReplay(message, model, onDegrade) {
  ...
  if (response.kind !== 'deepseek-messages' || response.version !== 1) return fail(...)
  if (response.model !== message.source.model) return fail(...)
  if (!Array.isArray(envelope.blocks) || envelope.blocks.length !== message.content.length) return fail(...)
  ...
}
```

**判断**：

- replay envelope 必须与 assistant content 按 index 对齐；
- 只保留 reasoning signature；
- 块数量、块类型、model 不匹配就丢弃；
- 02b 因为一个 adapter 同时服务 DeepSeek/MiMo，必须额外校验 **provider**，不能只校验 model；
- 02a `LlmRuntime.for_adapter` 只按 adapter 实例剥离 replay；共享 adapter 时它不会剥离，所以 02b 的 `read_replay` 必须自己校验 `provider + model`。

### 4.5 endpoint / auth / 错误

**Evidence** `messages-api.ts:9-17`

```ts
export function messagesApiRoot(baseURL: string): string {
  const base = baseURL.replace(/\/+$/u, '')
  return new URL(base).pathname.endsWith('/v1') ? base : `${base}/v1`
}
```

**Evidence** `adapter.ts:151-163`

```ts
        const response = await fetch(messagesURL, {
          method: 'POST', signal: live, body: extensions.payload, redirect: 'error',
          headers: {
            ...attributionHeaders(),
            'content-type': 'application/json', 'accept': 'text/event-stream',
            'anthropic-version': '2023-06-01',
            ...betas.length === 0 ? {} : { 'anthropic-beta': betas.join(',') },
            ...
            ...auth.headers,
          },
        })
```

**Evidence** `transport.ts:34-54`

```ts
export function providerError(raw, status, headers?): LlmError {
  ...
  if (status === 401 || status === 403 || ...) code = 'AUTH'
  else if (isQuotaExceededError(detail) || status === 402) code = 'QUOTA'
  else if (status === 429 ...) code = 'RATE_LIMIT'
  else if (isContextWindowExceededError(detail)) code = 'CONTEXT_WINDOW_EXCEEDED'
  else if (status === 400 || status === 413 ...) code = 'INVALID_REQUEST'
  else if (status >= 500 ...) code = 'SERVER'
  ...
}
```

**判断**：

- endpoint root 逻辑和 DSH 一致：base 是 `/anthropic` 时追加 `/v1`，再 `/messages`；
- 02b 发 `anthropic-version: 2023-06-01`，不发 `anthropic-beta`（除非未来做 files/tool changes）；
- auth 由 provider 配置决定；Bearer 对两家都可用。

## 5. 官方 provider 证据（2026-12-11）

### 5.1 DeepSeek

- `https://api-docs.deepseek.com/guides/anthropic_api/`
- `https://api-docs.deepseek.com/api/create-message/`

事实：

- base URL：`https://api.deepseek.com/anthropic`；
- SDK 追加 `/v1/messages`；直接 HTTP 可用 `/anthropic/v1/messages`，也兼容 `/anthropic/messages`；
- auth：`x-api-key` 或 `Authorization: Bearer`；
- 模型：`deepseek-flash`、`deepseek-v4-pro`；
- 支持 text、thinking、tool_use/tool_result、streaming；
- 没有 `data: [DONE]`，以 `message_stop` 结束；
- `message_start` 有 usage，但最终以 `message_delta.usage` 为准，不要累加；
- `input_tokens` 不含 cache hit；`cache_read_input_tokens` 单列；`cache_creation_input_tokens` 目前恒为 0；
- `is_error` 在 tool_result 上会被忽略；
- `stop_reason`：`end_turn`、`max_tokens`、`stop_sequence`、`tool_use`、`refusal`、`null`；
- `output_config.effort` 支持 `low/high/max`；
- thinking 默认 enabled；thinking 模式 temperature 固定 1.0。

### 5.2 MiMo

- `https://mimo.mi.com/docs/en-US/api/chat/anthropic-api-post`

事实：

- 公共端点：`https://api.xiaomimimo.com/anthropic/v1/messages`；
- 当前 token-plan 控制台给的 Anthropic base：`https://token-plan-cn.xiaomimimo.com/anthropic`（用户 2026-12-11 截图确认；不记录 key）；
- auth：`api-key` 或 `Authorization: Bearer`；
- 模型：`mimo-v2.6-flash`、`mimo-v2.6-pro`、`mimo-v2.6-pro-ultraspeed`；
- 支持 text、thinking、tool_use/tool_result、streaming；
- 默认 `max_tokens` 131072，范围 `[1, 131072]`；
- thinking 默认 enabled；thinking 模式 temperature 固定 1.0、top_p 固定 0.95；
- `stop_reason`：`end_turn`、`max_tokens`、`tool_use`、`content_filter`、`repetition_truncation`；
- thinking block 带 signature；流式 delta 类型包含 `text_delta`、`thinking_delta`、`input_json_delta`。

### 5.3 结论

两家都真正支持 Anthropic Messages，02b 不需要 mock-only 假设。真实 smoke 是退出标准的一部分。

## 6. 与 wiki / 02a 的差异

### 6.1 共享 adapter，不是 DeepSeek-specific

DSH 的 `llm-deepseek` 是 DeepSeek-specific。02b 用一个 `AnthropicMessagesAdapter` 服务两家，用配置区分：

- endpoint；
- auth style；
- 是否发送 `output_config.effort`；
- model catalog；
- 默认 max_tokens / thinking effort。

这不是“降级”：协议行为相同，provider 差异显式配置。

### 6.2 MiMo 的 stop reason 扩展

DSH `stopReason` 是封闭映射：

- `end_turn` / `stop_sequence` -> Stop；
- `tool_use` -> ToolCalls；
- `max_tokens` -> MaxTokens；
- 其他 -> MALFORMED_RESPONSE。

MiMo 额外有：

- `content_filter` -> `CONTENT_REFUSED`（先 usage 后抛）；
- `repetition_truncation` -> `Stop`，原始 reason 保留在 replay response 里，供审计/展示。

02b 把这视为 provider 扩展，不改变 DSH 的封闭映射语义；未知 reason 仍然 `MALFORMED_RESPONSE`。

DeepSeek 的 `refusal` -> `CONTENT_REFUSED`；`stop_sequence` -> Stop。

### 6.3 `is_error`

DeepSeek 官方说 tool_result 的 `is_error` 会被忽略；MiMo 支持。02b 仍然发送 `is_error`（MiMo 有效，DeepSeek 忽略），不把 DeepSeek 的忽略当成错误。

### 6.4 usage 来源

DSH DeepSeek 使用累计 usage；DeepSeek 官方明确最终以 `message_delta.usage` 为准，不要累加 `message_start`。02b：

- 记录 `message_start` usage 作为 fallback；
- 收到 `message_delta` 后覆盖为最终 cumulative usage；
- 不把两次 usage 相加。

### 6.5 共享 adapter 的 replay 风险

02a `for_adapter` 只在“历史 provider 由另一个 adapter 实例拥有”时剥离 replay。共享 adapter 时，DeepSeek 历史的 signature 可能被带到 MiMo 请求。02b 的 `read_replay` 必须校验：

- envelope kind/version；
- `provider`；
- `model`；
- block count/type；
- signature 只允许 reasoning。

任一项不匹配 -> 丢弃 replay，不带 signature。

### 6.6 不做 system/tool update

DSH `serialize.ts` 支持 in-history system update 和 tool changes。02b 只支持：

- leading `system` / leading SystemMessage / DeveloperMessage text -> top-level `system`；
- 非 leading SystemMessage -> `INVALID_REQUEST`（明确拒绝，不静默错序）；
- tool addition/removal -> `UNSUPPORTED_CONTENT` / `INVALID_REQUEST`；
- deferred tools -> 不支持。

这些留给 V1-03/V1-04/V1-05。

## 7. 设计契约

### 7.1 包结构

```text
src/bookfriend/harness/llm/adapters/
  anthropic_messages.py       # adapter + provider config
  messages_serialize.py       # request body + history pairing
  messages_translate.py       # SSE -> StreamChunk
  messages_replay.py          # signature envelope read/write
```

不改 `src/bookfriend/harness/llm/` 下 02a 的公共类型。若发现需要新增公共字段，先修 02a 并重新审查。

### 7.2 provider 配置

02b 不复用 `LlmProviderConfig` 的 `base_url` 语义去猜协议；定义 adapter 自己的配置：

```python
@dataclass(frozen=True)
class AnthropicMessagesConfig:
    provider: str
    display_name: str
    messages_base_url: str          # e.g. https://api.deepseek.com/anthropic
    api_key: str
    auth_style: Literal["bearer", "x-api-key", "api-key"] = "bearer"
    headers: Mapping[str, str] = field(default_factory=dict)
    request_timeout_s: float = 120.0
    stream_idle_timeout_s: float = 360.0
    max_output_tokens: int = 65536
    models: tuple[LlmModelConfig, ...] = ()
    retry_policy: RetryPolicy | None = None
    supports_output_effort: bool = False
```

路由示例：

```text
deepseek-messages:
  messages_base_url = https://api.deepseek.com/anthropic
  models = deepseek-flash, deepseek-v4-pro
  supports_output_effort = true

mimo-messages:
  messages_base_url = https://token-plan-cn.xiaomimimo.com/anthropic
  models = mimo-v2.6-flash, mimo-v2.6-pro
  supports_output_effort = false
```

endpoint 计算：

```python
base = messages_base_url.rstrip("/")
root = base if urlparse(base).path.endswith("/v1") else base + "/v1"
url = root + "/messages"
```

兼容用户直接给 `/anthropic/v1` 或 `/anthropic/v1/messages` 的情况。

auth：

- 默认 `Authorization: Bearer <key>`，两家都支持；
- DeepSeek 可选 `x-api-key`；
- MiMo 可选 `api-key`；
- key 不写日志、不进事件、不进错误 message。

### 7.3 请求序列化

wire 形状：

```json
{
  "model": "...",
  "stream": true,
  "max_tokens": 65536,
  "messages": [...],
  "system": "...",
  "thinking": {"type": "enabled"},
  "output_config": {"effort": "high"},
  "temperature": 0.2,
  "stop_sequences": ["..."],
  "tools": [{"name": "...", "description": "...", "input_schema": {...}}]
}
```

规则：

1. `options.system` + leading `SystemMessage` / `DeveloperMessage` text 合并为 top-level `system`（`\n\n`）。
2. `UserMessage` -> user text block；`ToolResultMessage` -> user `tool_result` block。
3. `AssistantMessage`：
   - text -> `text` block；
   - reasoning -> `thinking` block，signature 从 replay 读取；
   - tool-call -> `tool_use` block，`arguments` 解析成 object；无效 JSON -> `{}`（DSH `toolInput` 行为），但新模型输出要校验。
4. `tools`：只发 `name` / `description` / `input_schema`；不发 `type`；不发 `defer_loading`。
5. `thinking`：
   - effort `off` -> `{"type":"disabled"}`；
   - effort `low/high/max` -> `{"type":"enabled"}`；
   - effort 未指定 -> 省略，使用 provider 默认；
   - `supports_output_effort` 为 true 且 effort 非 off 时发 `output_config`。
6. `temperature`：
   - thinking 禁用时发送；
   - thinking 启用时省略，避免被 provider 固定值覆盖造成误解。
7. `stop_sequences` 来自 `options.stop`。
8. `max_tokens`：`options.max_tokens` 或 model/config 默认。
9. 非 leading `SystemMessage`：拒绝 `INVALID_REQUEST`；不静默挪到前面。
10. `tool_addition` / `tool_removal` / `defer_loading`：不支持，明确报错。

### 7.4 SSE 翻译

状态：

- `blocks: dict[wire_index, block]`；
- `usage_initial` / `usage_final`；
- `stop_reason`；
- `replay_blocks`（按 emitted block 顺序）；
- `finished`。

事件：

| SSE | 输出 |
|---|---|
| `message_start` | 记录 initial usage；不输出 chunk |
| `ping` | 忽略；pulse watchdog |
| `content_block_start` | `BlockStart`；text/thinking 初始文本（如果有）；tool_use 的 id/name/input |
| `content_block_delta` `text_delta` | `TextDelta` |
| `content_block_delta` `thinking_delta` | `ReasoningDelta` |
| `content_block_delta` `signature_delta` | 不输出 chunk；累积 signature（DeepSeek；MiMo 若 block 带 signature 也存） |
| `content_block_delta` `input_json_delta` | `ToolCallDelta` |
| `content_block_stop` | `BlockEnd`；tool args 校验（非 max-tokens） |
| `message_delta` | 记录 stop_reason 和 final usage |
| `message_stop` | 校验所有 block closed；发 usage + finish |
| `error` | provider error |

结束：

- 没有 `[DONE]`；以 `message_stop` 结束；
- 流在 `message_stop` 前结束 -> `STREAM_CLOSED`；
- `message_stop` 时仍有 open block -> `MALFORMED_RESPONSE`；
- `message_stop` 时没有 stop reason -> `MALFORMED_RESPONSE`；
- 空内容 + Stop -> `EMPTY_RESPONSE`；
- refusal / content_filter -> 先 `UsageChunk`，再 `CONTENT_REFUSED`；
- 非 max-tokens 的 tool args 不是 JSON object -> `INVALID_TOOL_ARGUMENTS`；
- 未知 stop reason -> `MALFORMED_RESPONSE`，但 MiMo `repetition_truncation` 例外映射 Stop。

### 7.5 finish / 错误

| 条件 | FinishReason / error |
|---|---|
| `end_turn` / `stop_sequence` | `Stop` |
| `tool_use` | `ToolCalls` |
| `max_tokens` | `MaxTokens` |
| DeepSeek `refusal` | `CONTENT_REFUSED` |
| MiMo `content_filter` | `CONTENT_REFUSED` |
| MiMo `repetition_truncation` | `Stop`（raw reason 保留在 replay） |
| 空 stop | `EMPTY_RESPONSE` |
| 非法 tool args | `INVALID_TOOL_ARGUMENTS` |
| 未到 message_stop | `STREAM_CLOSED` |
| block 未关闭 / 未知 reason | `MALFORMED_RESPONSE` |
| HTTP 401/403 | `AUTH` |
| 402 / quota | `QUOTA` |
| 429 | `RATE_LIMIT` |
| 400/413 | `INVALID_REQUEST` |
| context overflow | `CONTEXT_WINDOW_EXCEEDED` |
| 5xx/overloaded | `SERVER` |
| 未知 HTTP | `HTTP_<status>` |

### 7.6 usage

Messages usage：

```text
inputTokens = input_tokens
outputTokens = output_tokens
cacheReadTokens = cache_read_input_tokens
cacheWriteTokens = cache_creation_input_tokens
totalTokens = input + output + cacheRead + cacheWrite
```

- `input_tokens` 是未缓存输入；
- `cache_creation_input_tokens` DeepSeek 目前恒 0；
- MiMo 没有 cache_creation 时 None；
- `output_tokens_details.thinking_tokens` 如果存在 -> `reasoningTokens`（该值已包含在 output 内，不重复加）；
- 只使用最终 `message_delta.usage`；`message_start.usage` 只作为 fallback；
- 绝不把 initial 和 final 相加。

### 7.7 replay / signature

Envelope：

```json
{
  "response": {
    "kind": "anthropic-messages",
    "version": 1,
    "provider": "deepseek-messages",
    "model": "deepseek-flash"
  },
  "blocks": [
    {"type": "text"},
    {"type": "reasoning", "signature": "..."},
    {"type": "tool-call"}
  ]
}
```

规则：

- `blocks` 与 assistant content 一一对应，顺序一致；
- 只允许 `text` / `reasoning` / `tool-call`；
- `signature` 只允许在 reasoning block；
- `read_replay(message, target_provider, target_model)` 必须同时匹配 provider 和 model；
- 不匹配 -> 丢弃 replay，不带 signature；
- block count/type 不匹配 -> 丢弃并记录 degrade；
- 共享 adapter 时，这一步是跨 provider 隔离的关键。

### 7.8 tool_use / tool_result

序列化：

- assistant `tool_use` block：`id`、`name`、`input` object；
- 下一条 user message 必须包含所有 `tool_result`，且在所有 text 之前；
- `tool_use_id` 必须匹配；
- 缺失、重复、顺序错误 -> `INVALID_REQUEST`；
- `tool_result` content 只支持 text（02b 不做 image/audio/video）；
- `is_error` 照常发送；DeepSeek 忽略，MiMo 使用。

### 7.9 provider 差异表

| 项 | DeepSeek | MiMo | 02b 处理 |
|---|---|---|---|
| base | `https://api.deepseek.com/anthropic` | token-plan `/anthropic` 或 `api.xiaomimimo.com/anthropic` | 配置 |
| auth | x-api-key / Bearer | api-key / Bearer | 默认 Bearer，可配 |
| `output_config.effort` | 支持 | 文档未列 | `supports_output_effort` |
| stop reason | refusal / stop_sequence | content_filter / repetition_truncation | 分别映射 |
| tool_result `is_error` | 忽略 | 支持 | 照常发送 |
| `[DONE]` | 无 | 无 | 以 message_stop 结束 |
| initial usage | 有，但最终以 message_delta 为准 | 流式 schema 有 usage | final 优先 |
| signature | thinking + signature_delta | thinking + block signature（有则存） | 统一 replay |
| max_tokens 默认 | 按模型 | 131072 | 配置/model |
| thinking 默认 | enabled | enabled | effort/config |

### 7.10 边界

- 不 import 旧 `novel_harness.llm`；
- 不 import `bookfriend.agent/server`；
- 不写 Session；
- 不改 API/前端；
- 不改 02a 公共类型；
- 不记录 key、signature、完整 prompt 到日志；
- 真实 smoke 使用小请求，避免成本和噪声。

## 8. 验收标准

1. **请求**
   - DeepSeek / MiMo 都能构造正确 endpoint、auth、system、messages、tools、thinking、max_tokens；
   - `output_config` 只发 DeepSeek；
   - leading system 合并，非 leading system 拒绝；
   - `stop_sequences` 映射；
   - 不发送 `[DONE]` 相关字段。
2. **流式**
   - text / thinking / tool_use 流式输出；
   - signature 不进入可见 text；
   - tool args 拼接完整；
   - `message_stop` 前所有 block 关闭；
   - 没有 `[DONE]` 也能正常结束。
3. **finish / 错误**
   - stop / tool-calls / max-tokens / refusal / content_filter / repetition_truncation / empty / stream-closed / malformed 都有确定结果；
   - HTTP 错误分类与 02a 一致。
4. **usage**
   - initial/final 不累加；
   - cache read/creation、total、thinking tokens 正确；
   - 两家真实 smoke 的 usage 可读。
5. **replay**
   - signature 保存、回放；
   - provider/model 不匹配丢弃；
   - block count/type 不匹配丢弃；
   - 同一 adapter 服务 DeepSeek/MiMo 时不串 signature。
6. **tools**
   - tool_use/tool_result 配对；
   - 非法配对拒绝；
   - `is_error` 在 MiMo 保留、DeepSeek 忽略不报错。
7. **真实 smoke**
   - DeepSeek 至少一次 text + thinking + tool_use；
   - MiMo 至少一次 text + thinking + tool_use；
   - 失败则记录具体路由/错误，不伪造成功。
8. **回归/边界**
   - V1-02a 107 个测试继续通过；
   - 全量后端、ruff、wiki 审计通过；
   - 不写 Session、不改 API/前端/旧应用；
   - 不修改 02a 公共契约。

## 9. 测试计划

新增：

```text
tests/test_harness_v1_02b_messages_serialize.py
tests/test_harness_v1_02b_messages_translate.py
tests/test_harness_v1_02b_messages_replay.py
tests/test_harness_v1_02b_messages_adapter.py
tests/test_harness_v1_02b_conformance.py
```

覆盖：

- serialize：system、messages、tools、thinking、output_config、stop_sequences、max_tokens、tool_result pairing；
- translate：text/thinking/signature/tool_use/usage/message_delta/message_stop/ping/error；
- replay：signature 保存、provider/model/block 校验、跨 provider 丢弃；
- adapter：DeepSeek/MiMo 配置、endpoint、auth、HTTP 错误、cancel/timeout；
- conformance：DSH fixture + DeepSeek/MiMo 录制 fixture；
- 真实 smoke：`RUN_LIVE_LLM=1` 时执行，使用两家 key；CI 默认 skip；
- 02a 回归。

真实 smoke 记录：

- provider、model、endpoint、日期；
- 是否 text/thinking/tool/usage 成功；
- 失败时记录 error code，不记录 key；
- 结果写入 V1-02b 文档“实现结果”。

## 10. 风险与回滚

| 风险 | 处理 |
|---|---|
| token-plan 网关的 `/anthropic` 路径与公共示例不同 | 已用控制台截图确认 base；smoke 再验证 `/v1/messages` |
| MiMo signature 流式细节与 DeepSeek 不同 | 兼容 `signature_delta` 和 block 内 signature；fixture + smoke |
| 共享 adapter 串 signature | replay 校验 provider+model+block count/type |
| DeepSeek 忽略 is_error | 不依赖；MiMo 仍保留 |
| 两家 stop reason 不同 | 显式映射表；未知 reason fail-closed |
| 真实 smoke 成本/网络 | 小 prompt、max_tokens 小、手动/条件运行 |
| DSH DeepSeek 能力很大 | 只做 text/thinking/tool 子集，files/images/betas/extensions 后置 |
| 02a 公共契约被改动 | 02b 文档和审查 gate 明确禁止；需要时先修 02a |
| key 泄漏 | 不记录 header/key；测试用 masked fixture |

回滚：

- 02b 只新增 adapter 文件；删除并恢复路由配置即可回滚；
- 不改 02a 内核、Session、API、前端；
- 旧应用仍走旧 client。

## 11. Wiki 反哺项

实现完成后：

1. `docs/dsh-wiki/17-migration-saas.md` 增加“V1-02b 实施注记”：
   - 共享 AnthropicMessagesAdapter；
   - DeepSeek/MiMo 官方端点与差异；
   - replay provider/model 校验；
   - 真实 smoke 结果；
   - 02b 不做的 files/images/betas/extensions。
2. 如果发现 wiki 12 的 DSH DeepSeek 行号/片段漂移，按源码修正并重跑证据审计。
3. 证据审计保持 0/0/0/0。

## 12. 审查记录

待实现后填写。至少覆盖：

- [ ] request body 字段位置/命名与 Anthropic Messages 一致；
- [ ] endpoint root 不重复 `/v1`；
- [ ] auth style 两家都可配；
- [ ] SSE 生命周期、无 `[DONE]`、ping；
- [ ] usage 只使用 final / 不累加；
- [ ] stop reason provider 差异；
- [ ] replay provider/model/block/signature 校验；
- [ ] tool_use/tool_result 配对与 is_error；
- [ ] 非 leading system / tool update 拒绝；
- [ ] cancel/timeout/retry/fallback 复用 02a；
- [ ] DeepSeek + MiMo 真实 smoke；
- [ ] V1-02a 回归；
- [ ] 未改 Session/API/前端/02a 公共契约；
- [ ] 无 key 泄漏。

审查发现必须写入本文件与 `docs/开发404.md`；有阻塞问题必须修复并补测试，不能带入 V1-03。
