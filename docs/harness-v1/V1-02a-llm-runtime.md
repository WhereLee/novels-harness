# V1-02a：LLM runtime（Responses + Chat）

> 父计划：`docs/开发404.md`
>
> 状态：V1-02a 设计文档，已按 2026-12-11 裁决更新；未实现
>
> 日期：2026-12-11
>
> DSH 基线：`da0d9842537f4ce472691d53ad9467eaa5a0b0a8`
>
> 范围：V1-02a = runtime + Responses + Chat；V1-02b = Messages，独立文档在开始 02b 前创建

## 1. 目标

在 `src/bookfriend/harness/llm/` 建立一个 provider-neutral 的 LLM runtime，作为 V1-03 Tool runtime、V1-04 AgentLoop、V1-05 Context 的共同底座。

V1-02a 只做：

- `LlmAdapter` / `PreparedLlmCall` / adapter registry；
- 流式 `StreamChunk` 协议与 `BlockAssembler`；
- Responses 与 Chat Completions 两个真实 provider adapter；
- 首 token 透传、取消、idle timeout；
- retry policy 与 attempt 级 retry executor；
- 显式 route plan 的 fallback executor；
- usage 归一化（disjoint 计数）；
- 错误 taxonomy 与 adapter failure 归一化；
- 为 V1-04 提供 attempt 帧、compact stream、assembled message；
- 为 reasoning block 做 Session schema 扩展。

不做：

- AgentLoop、turn/step、inbox；
- 向 Session append 事件；
- Tool runtime、tool 执行、approval；
- Context / prompt assembly / compaction；
- API / SSE / 前端 / server；
- 旧 `novel_harness.llm` 的替换或接入；
- 图片、文件、attachment、tool-addition/removal；
- DeepSeek Messages adapter（由 V1-02b 实现；V1-02a 只保证 seam）；
- 跨请求的 retry 状态持久化（V1-04 落 Session）；
- 插件 waterfall、Cordis 插件树；
- 自动跨 provider failover（本 V1 只做显式 route plan，见 §5）。

## 2. 非目标

1. **不写 Session**。V1-02a 不调用 `Session.append`；`assistant/message`、`assistant/attempt` 的持久化由 V1-04 根据 attempt 帧完成。这样“超时/重试不污染 session”是结构保证，而不是事后补丁。
2. **不接旧应用**。旧 `novel_harness/llm.py`、`bookfriend/agent.py`、server、前端均不改。
3. **不做 provider 插件市场**。只注册当前真实使用的协议 adapter。
4. **不做隐式 fallback**。没有配置 route plan 时，`LlmRuntime.stream()` 只尝试一个 provider/model；失败就是失败。
5. **不做 circuit breaker**。旧项目的全局 breaker 是进程级可变状态，V1-02a 不继承；如果以后需要，作为独立 policy 重新设计。
6. **V1-02a 不做 replay 签名持久化**。`ReplayEnvelope` 类型保留，但当前 Responses/Chat adapter 不产生 provider-private replay state；V1-02b 的 Messages adapter 会启用 thinking signature 的保存与回放。

## 3. Wiki 主张

本轮先读 wiki，再按 wiki 路径核对 DSH 源码。

| wiki 页面 | 主张 | 核对结果 | V1-02a 用途 |
|---|---|---|---|
| `12-llm-streaming.md` | `StreamChunk` 是封闭 union：block-start / text-delta / reasoning-delta / tool-call-delta / block-end / usage / finish；adapter 必须先发 usage、再发 terminal finish，finish 后不得再有 chunk | 与 `packages/llm/llm/src/types.ts:488-508` 一致 | 定义 Python 侧 `StreamChunk` 与 adapter 输出契约 |
| `12-llm-streaming.md` | `BlockAssembler` 是唯一装配算法；`max-tokens` 同时丢弃 tool-call block 和对应 replay metadata | 与 `assembler.ts:130-150` 一致 | 实现 assembler 与 max-tokens 规则 |
| `12-llm-streaming.md` | `LlmRuntime` final adapter boundary 把 adapter 选择/dispatch/iteration 失败归一化为 terminal error/aborted finish；middleware/consumer 失败仍然抛出 | 与 `index.ts:1058-1151`、`1182-1191` 一致 | runtime 错误边界 |
| `12-llm-streaming.md` | `TokenUsage` 计数 disjoint：input 是未缓存输入，cache read/write 单列，billed input 为三者之和；total 可选 | 与 `types.ts:174-196` 一致 | usage 归一化 |
| `12-llm-streaming.md` | retry policy 在 provider route 注册时冻结；默认 5 次、500ms 起、10s 上限、0.1 jitter、6 个默认可重试 code | 与 `retry-policy.ts:15-26`、`index.ts:432-438` 一致 | `RetryPolicy` 默认值与注册期冻结 |
| `12-llm-streaming.md` | `llm-retry` 在等待前写 durable `llm/retry`，等待成功后再写 `llm/retry-started`；abort 让等待返回 false | 与 `llm-retry/src/index.ts:180-188`、`84-97` 一致 | RetryExecutor 的 callback 顺序 |
| `12-llm-streaming.md` | 不存在跨 provider 自动 failover；step 准备后 provider/model 固定 | 与 `agent.ts:617-621`、wiki 12 §5.4 一致 | 与 `开发404` 的 fallback 要求冲突，见 §5 |
| `12-llm-streaming.md` | 取消在 chunk 之间检查；中断只提交 text/reasoning 前缀，tool call 被丢弃 | 与 `agent.ts:476-521`、`assembler.ts:162-179` 一致 | cancel 与 interrupted prefix |
| `12-llm-streaming.md` | DeepSeek adapter 的 watchdog 只限制“等待下一 chunk”，不限制总时长 | 与 `llm-deepseek/src/adapter.ts:70-93` 一致 | idle timeout 设计 |
| `12-llm-streaming.md` | SSE 未终止尾部不当 event；非法 JSON / event type 不一致 -> `MALFORMED_RESPONSE`；stop reason 封闭映射 | 与 `sse.ts:13-27`、`translate.ts:112-119` 一致 | SSE parser 与 finish 映射 |
| `12-llm-streaming.md` | `EMPTY_RESPONSE`、`INVALID_TOOL_ARGUMENTS`、`CONTENT_REFUSED` 的处理；refusal 先 yield usage 再抛错 | 与 `translate.ts:172-188` 一致 | adapter 错误路径 |
| `05-agent-loop.md` | 失败 finish 先写 `assistant/attempt`，再走 request-error；成功写 `assistant/message`；取消写 interrupted message 或 attempt | 与 `agent.ts:481-545` 一致 | V1-04 的消费契约；V1-02a 只提供 attempt 帧 |
| `03-session.md` | `assistant/message` 带 `message`、`stream`、可选 `usage`、可选 `interrupted`；空 content 不进入 derived history | 与 `core/session/src/types.ts:323-341`、`surface.ts` 一致 | attempt 结果形状 |
| `16-target-architecture.md` | 模型调用前必须 flush session（checkpoint）；失败 fail-closed | 与 `session-checkpoint-policy/src/index.ts:63-82` 一致 | V1-04 在调用 runtime 前 flush；V1-02a 不写 session |
| `17-migration-saas.md` | Phase 2 把 `ResponsesClient`/`ChatClient` 迁到 adapter，把 `ResilientClient`/`FallbackClient` 迁到 runtime + retry/fallback | 属于迁移计划，不是 DSH 事实 | adapter/retry/fallback 的命名来源 |

**结论**：wiki 12 对 DSH 流式、装配、retry、usage、cancel、错误 taxonomy 的描述与源码一致。真正需要裁决的是 `开发404` 要求 fallback，而 DSH 明确没有跨 provider 自动 failover；V1-02a 采用“显式 route plan + 首内容前才允许切换”的项目扩展，并在 §5 记录差异。

## 4. DSH 源码证据

### 4.1 请求 envelope 与 prepared call

**Evidence** `packages/llm/llm/src/types.ts:560-606`

```ts
export interface GenerateOptions<Purpose extends string = LlmRequestPurpose> {
  provider: string
  model: string
  reasoningEffort?: ReasoningEffortId
  messages: RequestMessage[]
  system?: string
  tools?: ToolSchema[]
  toolHistory?: ToolHistory
  temperature?: number
  maxTokens?: number
  stop?: string[]
  signal?: AbortSignal
  sessionId?: Branded<'SessionId'>
  purpose?: Purpose
}
```

**Evidence** `packages/llm/llm/src/index.ts:150-174`

```ts
export interface PreparedLlmCall {
  readonly config: LlmCallConfig
  readonly retryPolicy: ResolvedRetryPolicy
  readonly context?: LlmModelContext
  readonly inputModalities?: readonly ModelModality[]
  readonly systemPromptUpdate?: SystemPromptUpdate
  readonly toolUpdate?: ToolUpdate
  readonly adapterDefaults: LlmCallConfigAdapterDefaults
  stream(options: GenerateOptions): AsyncIterable<StreamChunk>
}
```

**Evidence** `packages/llm/llm/src/index.ts:994-1012`

```ts
      stream: (options: GenerateOptions): AsyncIterable<StreamChunk> => {
        if (dispatched) {
          throw new LlmError('a prepared LLM call can only be dispatched once', 'INVALID_PREPARED_CALL')
        }
        if (!callConfigEquals(options, resolvedConfig)) {
          throw new LlmError(
            'prepared LLM call config changed before adapter dispatch',
            'INVALID_PREPARED_CALL',
          )
        }
        dispatched = true
        return this.streamWithRegistration(options, { ... })
```

**判断**：V1-02a 必须有 `prepare_call` 与一次性 dispatch。retry 不能复用同一个 `PreparedLlmCall`，每次 retry 都要重新 prepare，否则会触发 `INVALID_PREPARED_CALL`。

### 4.2 StreamChunk 与 finish

**Evidence** `packages/llm/llm/src/types.ts:488-508`

```ts
export type StreamChunk =
  | { type: 'block-start'; index: number; blockType: ContentBlockType }
  | { type: 'text-delta'; index: number; text: string }
  | { type: 'reasoning-delta'; index: number; text: string }
  | { type: 'tool-call-delta'; index: number; id: ToolCallId; name?: string; argumentsDelta: string }
  | { type: 'block-end'; index: number; block: ContentBlock }
  | { type: 'usage'; usage: TokenUsage }
  | { type: 'finish'; reason: FinishReason; replayState?: ReplayEnvelope }
```

**Evidence** `packages/llm/llm/src/types.ts:159-172`

```ts
export interface FinishReasonMap {
  'stop': { kind: 'stop' }
  'tool-calls': { kind: 'tool-calls' }
  'max-tokens': { kind: 'max-tokens' }
  'aborted': { kind: 'aborted'; failure: LlmFailure }
  'error': { kind: 'error'; failure: LlmFailure }
}
```

**判断**：V1-02a 的 `StreamChunk` 必须逐字段对齐；Python 用 frozen dataclass，不用裸 dict。`finish` 必须是终止 chunk；runtime 在收到 finish 后停止继续 yield，adapter 若继续产出属于协议违规。

### 4.3 BlockAssembler

**Evidence** `packages/llm/llm/src/assembler.ts:62-93`

```ts
      case 'text-delta':
      case 'reasoning-delta': {
        const partial = this.ensure(chunk.index, chunk.type === 'text-delta' ? 'text' : 'reasoning')
        if (partial.block) return // closed by block-end; ignore stragglers
        partial.text += chunk.text
        return
      }
      case 'tool-call-delta': {
        const partial = this.ensure(chunk.index, 'tool-call')
        if (partial.block) return
        partial.toolCallId = chunk.id
        if (chunk.name) partial.toolCallName = chunk.name
        partial.toolCallArguments += chunk.argumentsDelta
        return
      }
```

**Evidence** `packages/llm/llm/src/assembler.ts:130-150`

```ts
  private assembled(): { blocks: ContentBlock[]; replay: ReplayEnvelope | undefined } {
    const all = this.order.map(index => this.assemble(this.mustGet(index), index))
    const kept = this.finish.kind === 'max-tokens'
      ? all.map(block => block.type !== 'tool-call')
      : undefined
    const blocks = kept === undefined ? all : all.filter((_, position) => kept[position])
    const envelope = this._replayState
    if (envelope?.blocks === undefined) return { blocks, replay: envelope }
    if (envelope.blocks.length !== all.length) return { blocks, replay: undefined }
    return {
      blocks,
      replay: kept === undefined || blocks.length === all.length
        ? envelope
        : { response: envelope.response, blocks: envelope.blocks.filter((_, position) => kept[position]) },
    }
  }
```

**Evidence** `packages/llm/llm/src/assembler.ts:162-179`

```ts
  interruptedBlocks(): ContentBlock[] {
    return this.order
      .map((index) => {
        const partial = this.mustGet(index)
        const type = partial.block?.type ?? partial.blockType
        if (type !== 'text' && type !== 'reasoning') return undefined
        return this.assemble(partial, index)
      })
      .filter((block): block is ContentBlock =>
        (block?.type === 'text' || block?.type === 'reasoning') && block.text.trim() !== '')
  }
```

**判断**：
- 装配必须容忍 delta-only 协议（没有 block-start）。
- `block-end` 优先，已关闭的 index 后续 delta 忽略。
- `max-tokens` 的 keep/drop 同时作用于 blocks 与 replay metadata。
- 中断前缀只保留非空白 text/reasoning；tool call 一律丢弃。

### 4.4 Adapter failure 归一化

**Evidence** `packages/llm/llm/src/index.ts:1182-1191`

```ts
function adapterFailureChunk(error: unknown, signal?: AbortSignal): StreamChunk {
  const failure = normalizeLlmFailure(error)
  return {
    type: 'finish',
    reason: signal?.aborted || failure.code === 'ABORTED'
      ? { kind: 'aborted', failure }
      : { kind: 'error', failure },
  }
}
```

**Evidence** `packages/llm/llm/src/adapter-failure.ts:17-29`

```ts
export function normalizeLlmFailure(value: unknown): LlmFailure {
  const error = value instanceof Error
    ? value
    : new HarnessError(thrownMessage(value), 'UNKNOWN' satisfies BuiltinLlmFailureCode, { cause: value })
  const carried = ownFailureSnapshot(error)
  if (carried !== undefined && carried.code === ownErrorCode(error)) return carried
  return Object.freeze({ message: errorMessage(error), code: harnessErrorCode(error) })
}
```

**判断**：V1-02a 的 runtime 必须把 adapter throw 变成 terminal finish，而不是把异常漏给消费者；只有消费者自己的错误才继续抛出。Python 侧用 `LlmError`/`LlmFailure` 实现同样的边界。

### 4.5 Retry

**Evidence** `packages/llm/llm/src/retry-policy.ts:15-26`

```ts
const DEFAULT_MAX_RETRIES = 5
const DEFAULT_INITIAL_DELAY_MS = 500
const DEFAULT_MAX_DELAY_MS = 10_000
const DEFAULT_JITTER_RATIO = 0.1
const DEFAULT_RETRYABLE_CODES: readonly BuiltinLlmFailureCode[] = Object.freeze([
  EMPTY_RESPONSE_CODE,
  'INVALID_TOOL_ARGUMENTS',
  'RATE_LIMIT',
  'SERVER',
  'TIMEOUT',
  'TRANSPORT',
])
```

**Evidence** `packages/llm/llm/src/index.ts:432-438`

```ts
      const retryPolicy = adapter.providerRetryPolicy(provider)
        ?? resolveRetryPolicy(undefined, `llm: provider "${provider}" retryPolicy`)
      registrations.push({
        adapter,
        provider: { id: info.id, name: info.name },
        retryPolicy,
      })
```

**Evidence** `packages/llm/llm-retry/src/index.ts:180-188`

```ts
    agent.session.append('llm/retry', eventData)
    if (!await cancellableDelay(delayMs, fusedSignal)) return
    agent.session.append('llm/retry-started', { retryId, turn, step, retry })
    return { kind: 'retry' }
```

**Evidence** `packages/llm/llm-retry/src/index.ts:60-65`

```ts
function localDelay(config: ResolvedRetryPolicy, retry: number, random: () => number): number {
  const exponent = Math.min(retry - 1, 1024)
  const exponential = Math.min(config.initialDelayMs * 2 ** exponent, config.maxDelayMs)
  const jitter = 1 - config.jitterRatio + 2 * config.jitterRatio * random()
  return Math.min(exponential * jitter, config.maxDelayMs)
}
```

**判断**：
- DSH 的 `maxRetries` 是“首次请求之后还能重试几次”，不是总尝试次数；旧项目 `range(max_retries)` 是总次数，V1-02a 不能沿用。
- retry 状态以 provider+policyKey 为键；V1-02a 不在内部藏持久化状态，而是由调用方传入/保存 `RetryState`，V1-04 再落 Session。
- `llm/retry` 必须在等待前记录，`llm/retry-started` 在等待成功后记录；V1-02a 用 callback 暴露这两个时点。

### 4.6 取消与 idle timeout

**Evidence** `packages/llm/llm-deepseek/src/adapter.ts:70-93`

```ts
  private async * generate(options: GenerateOptions<string>, connection: C): AsyncGenerator<StreamChunk> {
    const consumer = new AbortController()
    const signal = options.signal === undefined ? consumer.signal : AbortSignal.any([consumer.signal, options.signal])
    using watchdog = idleWatchdog(signal, connection.streamIdleTimeoutMs, 'MESSAGES_IDLE')
    const iterator = this.request(options, connection, watchdog.signal, () => { watchdog.pulse() })
    try {
      while (true) {
        const next = await watchdog.next(iterator)
        if (next.done) return
        yield next.value
      }
    } catch (error) {
      if (timeoutOf(watchdog.signal, 'MESSAGES_IDLE') !== undefined) throw new LlmError('DeepSeek Messages stream idle timeout', 'TIMEOUT', { cause: error })
      if (options.signal?.aborted) throw new LlmError('DeepSeek Messages request aborted', 'ABORTED', { cause: error })
      if (error instanceof LlmError) throw error
      throw new LlmError('DeepSeek Messages transport failed', 'TRANSPORT', { cause: error })
    } finally {
      consumer.abort()
      void iterator.return(undefined).catch(() => {})
    }
  }
```

**判断**：
- watchdog 是 idle timeout，不是总时长；总时长由调用方 cancel 控制。
- 取消必须关闭底层请求，不能只在下一次循环检查。
- 错误映射顺序：idle timeout -> TIMEOUT；caller abort -> ABORTED；其他 -> TRANSPORT。

### 4.7 Usage

**Evidence** `packages/llm/llm/src/types.ts:174-196`

```ts
export interface TokenUsage {
  inputTokens: number
  outputTokens: number
  totalTokens?: number
  cacheReadTokens?: number
  cacheWriteTokens?: number
  reasoningTokens?: number
}
```

**Evidence** `packages/llm/llm-deepseek/src/translate.ts:35-44`

```ts
function updateUsage(usage: TokenUsage, raw: unknown): void {
  const fields = object(raw)
  const keys = { input_tokens: 'inputTokens', output_tokens: 'outputTokens', cache_read_input_tokens: 'cacheReadTokens', cache_creation_input_tokens: 'cacheWriteTokens' } as const
  for (const [wire, local] of Object.entries(keys)) {
    const value = fields[wire]
    if (value === undefined) continue
    if (!Number.isSafeInteger(value) || (value as number) < 0) return malformed(`invalid ${wire}`)
    usage[local] = value as number
  }
}
```

**Evidence** `packages/llm/llm-deepseek/src/translate.ts:172-188`

```ts
      usage.totalTokens = usage.inputTokens + usage.outputTokens + (usage.cacheReadTokens ?? 0) + (usage.cacheWriteTokens ?? 0)
      if (refused !== undefined) {
        yield { type: 'usage', usage }
        throw refused
      }
      if (reason === undefined || [...blocks.values()].some(block => !block.closed)) return malformed('message_stop without settled blocks and stop reason')
      if (blocks.size === 0 && reason.kind === 'stop') throw new LlmError('DeepSeek Messages returned no content', 'EMPTY_RESPONSE')
      if (reason.kind !== 'max-tokens') {
        for (const { content } of blocks.values()) {
          if (content.type === 'tool-call') checkToolArguments(content)
        }
      }
      yield { type: 'usage', usage }
      yield { type: 'finish', reason, replayState: replayState(model, [...blocks.values()].map(block => block.replay)) }
```

**判断**：
- usage 必须在 finish 之前；refusal 也要先报告已消耗 usage。
- `inputTokens` 是未缓存输入；不同 provider 的 wire 字段需要 adapter 自己减去 cache。
- `totalTokens` 缺失时由 aggregate 字段合成；不一致时省略，不伪造。
- `reasoningTokens` 是 output 的子集，不重复加到 total。

### 4.8 与 AgentLoop/Session 的边界

**Evidence** `packages/core/agent-loop/src/agent.ts:481-521`

```ts
      } catch (error: unknown) {
        if (!started) throw error
        if (signal.aborted) {
          const content = live.interruptedBlocks()
          if (content.length > 0) {
            live.settle('assistant/message', () => this.session.append('assistant/message', {
              turn, step,
              message: createAssistantMessage({ content, source: { provider: request.provider, model: request.model } }),
              interrupted: true,
              ...live.usage === undefined ? {} : { usage: live.usage },
              stream: live.stream,
            }, { surfaceOp: 'append' }).seq)
          } else {
            live.settle('assistant/attempt', () => this.session.append('assistant/attempt', { turn, step, stream: live.stream }).seq)
          }
        } else {
          live.settle('assistant/attempt', () => this.session.append('assistant/attempt', { turn, step, stream: live.stream }).seq)
        }
```

**Evidence** `packages/core/agent-loop/src/agent.ts:523-545`

```ts
        const finish = live.finish
        if (finish.kind === 'error' || finish.kind === 'aborted') {
          live.settle('assistant/attempt', () => this.session.append('assistant/attempt', { turn, step, stream: live.stream }).seq)
          const action = await this.dispatch.waterfall('agent/request-error', {
            turn, step, provider: request.provider, failure: finish.failure,
            retryPolicy: preparedCall?.retryPolicy, signal,
          }, () => Promise.resolve<RequestErrorAction>(undefined))
          signal.throwIfAborted()
          if (action?.kind !== 'retry') throw LlmError.fromFailure(finish.failure)
          continue
        }
```

**Evidence** `packages/core/session/src/types.ts:323-341`

```ts
  'assistant/message': {
    turn: number
    step: number
    message: AssistantMessage
    /** Exact timed model stream, compacted without joining delta boundaries. */
    stream: AssistantStreamRecord[]
    usage?: TokenUsage
    interrupted?: true
  }
```

**判断**：V1-02a 只负责产生 attempt 帧和结果；V1-04 才能决定写 `assistant/message` 还是 `assistant/attempt`。V1-02a 不越界写 Session。

## 5. 与 wiki / 计划的差异

### 5.1 `开发404` 要求 fallback，DSH 明确没有自动 failover

- DSH 事实：`agent.ts:617-621` 在 step 准备后固定 provider/model；`RequestErrorAction` 只有 `retry | undefined`；wiki 12 §5.4 明确“不存在跨 provider 自动 failover”。
- 计划要求：`开发404` V1-02a 范围包含 fallback。
- 旧 `FallbackClient` / `ResilientClient` 已经有 `emitted` 守卫：内容输出后不切换。新设计保留这个安全底线，但把“备用路线”从隐式环境变量/别名改成显式 `RoutePlan`。
- 裁决：**不做隐式 failover**。V1-02a 提供显式 `RoutePlan` / `FallbackExecutor`：
  - 调用方必须在开始前给出有序 route plan；
  - 只有当前 route 在**没有产生任何内容 chunk**（text/reasoning/tool-call）时，才允许切到下一条 route；
  - 一旦产生内容，后续失败只能 terminal 或同 route retry，不能换 provider；
  - `CONTENT_REFUSED`、`CONTEXT_WINDOW_EXCEEDED`、`INVALID_REQUEST` 不触发 fallback。
- 这是项目扩展，不是 DSH 行为；实现后在 `17-migration-saas.md` 标注。

注意：**同 route retry 允许在已产生内容后继续**；失败 attempt 由 V1-04 写成 `assistant/attempt`，最终聊天记录只来自成功 attempt。**fallback 不允许在内容后换 provider**。两者不是同一件事：retry 是同一个“大脑”重来，fallback 是换“大脑”。

### 5.2 DSH retry 在 AgentLoop/`llm-retry`，V1-02a 还没有 AgentLoop

- DSH 事实：adapter 只做一次 provider attempt；retry 由 `llm-retry` 监听 `agent/request-error`，重试计数从 Session projection 恢复。
- 裁决：V1-02a 提供独立的 `RetryExecutor`：
  - 它执行 attempt 循环、backoff、可取消等待；
  - 它不写 Session，通过 `on_retry_scheduled` / `on_retry_started` callback 暴露 DSH 的两个 durable 时点；
  - 调用方传入 `RetryState`，V1-04 用 Session projection 提供持久实现。
- 这不是降级：retry 真的执行、真的可取消、真的按 provider+policyKey 计数；只是持久化归属留给 V1-04。

### 5.3 DSH 只有 idle timeout，旧项目有总 deadline

- DSH 事实：`idleWatchdog` 只限制等待下一 chunk；总时长由 caller signal 控制。
- 旧项目：`deadline` + `_request_timeout` + `stream_timeout`。
- 裁决：
  - adapter 配置 `request_timeout_s`（连接/响应头）和 `stream_idle_timeout_s`（chunk 间空闲）；
  - 不提供隐藏的总时长；
  - 调用方可用 `CancelToken.deadline()` 表达总预算；deadline 取消归类为 ABORTED（caller-owned），idle watchdog 归类为 TIMEOUT（provider/transport）。

### 5.4 Usage 的 cache 语义因协议不同

- DSH Messages：`input_tokens` 已经是未缓存输入，cache read/write 单列。
- OpenAI Responses / Chat：`input_tokens` / `prompt_tokens` 通常包含 cached tokens。
- 裁决：adapter 必须做协议特定归一化：
  - Responses/Chat：`inputTokens = prompt_total - cacheRead`；
  - Messages（未来）：`inputTokens = input_tokens`；
  - `totalTokens` 保留 provider total，或由 `uncached + cacheRead + cacheWrite + output` 合成；
  - 不一致时省略 total，不伪造。

### 5.5 V1-01 的 message schema 只有 text/tool-call

- V1-01 事实：`events.py:_validate_blocks` 只接受 `text` 和 `tool-call`。
- DSH 事实：assistant content 可以是 `text`、`reasoning`、`image`、`file`、`tool-call` 等。
- 裁决：V1-02a 扩展 **reasoning** block；image/file/tool-addition/removal 仍拒绝。原因：
  - 当前两个 provider 都会流式输出 reasoning；
  - 不扩展就无法持久化真实 assistant message，只能丢弃 reasoning，属于降级；
  - image/file 需要 attachment 服务，不在 V1-02a。

### 5.6 V1-01 的 `stream` 记录是简化格式

- V1-01 事实：`stream` 只接受 `{kind: text|reasoning, text, time}`。
- DSH 事实：`AssistantStreamRecord` 是 compact delta run（text-chunks / reasoning-chunks / tool-call-chunks / raw chunk），保留 delta 边界、usage、finish、replay。
- 裁决：V1-02a 定义并测试 DSH 形状的 `AssistantStreamRecord` 与 accumulator；**但 V1-02a 不写 Session**，所以不改 `_validate_stream`。V1-04 落事件时再迁移 stream 校验。V1-02a 的 `AttemptOutcome.stream` 使用新格式，V1-04 直接消费。

### 5.7 旧项目的 circuit breaker 不继承

- 旧项目 `_CircuitBreaker` 是进程级 `_BREAKERS` dict + lock，跨 provider/model 共享失败计数。
- DSH 没有这个机制；它把路由选择放在 step 之前。
- 裁决：V1-02a 不做 breaker。需要时作为显式 `RoutePolicy` 在 V1-04 之上实现，不藏进 adapter。

### 5.8 `maxRetries` 语义差异

- 旧项目：`for attempt in range(max_retries)`，`max_retries` 是总尝试次数。
- DSH：`maxRetries` 是首次请求之后还能重试几次。
- 裁决：V1-02a 用 DSH 语义；旧配置如果要保持 10 次总尝试，应配 `max_retries=9`。

### 5.9 协议范围最终裁决：三种都做，拆 V1-02a / V1-02b

- **2026-12-11 用户裁决**：Responses、Chat Completions、Messages 三种协议都做。
- **V1-02a**：runtime + Responses + Chat + retry/fallback/timeout/cancel/usage/errors + reasoning schema。
- **V1-02b**：共享 Anthropic Messages adapter（DeepSeek + MiMo）+ thinking/signature + tool_use/tool_result + Messages usage/stop/refusal + conformance。
- **顺序**：V1-02a 完成并审查 → V1-02b 完成并审查 → V1-03。
- **理由**：
  - 三种协议不互斥，runtime 保持协议中立；
  - 一个 V1 不能同时承担 runtime、两个 OpenAI 协议和 Messages 的完整审查面；
  - 02a 先覆盖书友真实路由，02b 单独验收 DSH Messages 行为；
  - 02a 必须在**不改 runtime/loop/session 公共接口**的前提下允许新增 Messages adapter；02b 不得修改 02a 的公共契约，除非先修 02a 并重新审查。
- **否决项**：不再把“只做 Responses/Chat”当作最终范围；02a 不做 Messages 只是分阶段，不是永久不做。

### 5.10 V1-02b 的验收边界

- CI：协议级 mock Messages server + DSH fixture + V1-02a 回归。
- 真实端点：DeepSeek 与 MiMo 两条 Messages 路由各至少一次 smoke test 才能宣称对应路由生产可用；任一路由不可用，只标记该路由未验证。
- 2026-12-11 官方核对：DeepSeek `https://api.deepseek.com/anthropic`，MiMo `https://api.xiaomimimo.com/anthropic`（当前 token-plan 为 `https://token-plan-cn.xiaomimimo.com/anthropic`）都支持 Anthropic Messages；02b 使用一个共享 adapter。
- 02b 不实现 DSH `llm-deepseek` 的 files/images/betas/extensions；这些是 DSH 的额外能力，不是当前书友小说问答的必要条件。若未来需要，单独扩展。
- 02b 必须复用 02a 的 `LlmRuntime`/`StreamChunk`/`BlockAssembler`/`RetryExecutor`，不能复制第二套 runtime。
- 02b 必须在 replay 中校验 provider+model；共享 adapter 时不能把 DeepSeek 的 thinking signature 串到 MiMo。

### 5.11 V1-02 裁决记录（2026-12-11）

| # | 裁决 | 结论 | 文档位置 |
|---|---|---|---|
| 1 | Fallback | 显式 `RoutePlan`；首内容前才允许切换；不做隐式 failover | §5.1、§6.9 |
| 2 | Retry | V1-02a 实现 `RetryExecutor`；V1-04 负责 `llm/retry` 持久化与恢复 | §5.2、§6.8 |
| 3 | Session 写入 | LLM runtime 不写 Session；只发 attempt 帧；V1-04 落账 | §2、§6.6 |
| 4 | Schema | 只扩展 reasoning；image/file/tool-addition/removal 后置 | §5.5、§6.13 |
| 5 | 协议 | Responses / Chat / Messages 三种都做；拆 V1-02a / V1-02b | §5.9、§6.11.4 |
| 6 | Circuit breaker | 不继承旧全局 breaker；需要时另设显式 route policy | §5.7 |

## 6. 设计契约

### 6.1 包结构

```text
src/bookfriend/harness/llm/
  __init__.py
  types.py          # content blocks, messages, StreamChunk, FinishReason, TokenUsage, GenerateOptions
  errors.py         # LlmFailure, LlmError, failure codes, HTTP/transport classification
  cancel.py         # CancelToken, CancelReason, deadline helper
  sse.py            # SSE frame parser
  transport.py      # HttpTransport protocol + UrllibHttpTransport
  assembler.py      # BlockAssembler
  stream.py         # AssistantStreamAccumulator / AssistantStreamRecord
  attempts.py       # AttemptAccumulator, AttemptStart/Chunk/End, CallFrame, AttemptOutcome
  adapter.py        # LlmAdapter, PreparedAdapterCall, LlmProviderInfo, LlmResolvedModelInfo
  runtime.py        # LlmRuntime, PreparedLlmCall, adapter registry
  retry.py          # RetryPolicy, RetryState, RetryExecutor
  fallback.py       # RoutePlan, FallbackExecutor
  adapters/
    __init__.py
    openai_responses.py
    openai_chat.py
    # V1-02b: anthropic_messages.py（02a 不创建）
  config.py         # LlmProviderConfig, LlmModelConfig
```

依赖方向：

```text
harness.llm -> harness.session.types (freeze_json only)
harness.agent (V1-04) -> harness.llm
harness.llm 不 import novel_harness / bookfriend.agent / bookfriend.server
```

`harness.llm` 只复用 `session.types.freeze_json` 做无损 JSON 冻结，不依赖 session 的事件校验；避免 llm 与 session 的双向依赖。

### 6.2 类型

内容块：

```python
@dataclass(frozen=True)
class TextBlock:
    type: Literal["text"] = "text"
    text: str

@dataclass(frozen=True)
class ReasoningBlock:
    type: Literal["reasoning"] = "reasoning"
    text: str

@dataclass(frozen=True)
class ToolCallBlock:
    type: Literal["tool-call"] = "tool-call"
    id: str
    name: str
    arguments: str

ContentBlock = TextBlock | ReasoningBlock | ToolCallBlock
```

消息：

```python
@dataclass(frozen=True)
class ModelMessageSource:
    kind: Literal["model"] = "model"
    provider: str
    model: str
    replay_state: Any | None = None

@dataclass(frozen=True)
class AssistantMessage:
    role: Literal["assistant"] = "assistant"
    content: tuple[ContentBlock, ...]
    source: ModelMessageSource

@dataclass(frozen=True)
class ToolResultMessage:
    role: Literal["tool"] = "tool"
    tool_call_id: str
    content: tuple[TextBlock, ...]
    is_error: bool = False

@dataclass(frozen=True)
class UserMessage:
    role: Literal["user"] = "user"
    content: tuple[TextBlock, ...]

@dataclass(frozen=True)
class SystemMessage:
    role: Literal["system"] = "system"
    content: tuple[TextBlock, ...]

@dataclass(frozen=True)
class DeveloperMessage:
    role: Literal["developer"] = "developer"
    content: tuple[TextBlock, ...]
```

说明：

- `replay_state` 只允许 lossless JSON；当前两个 adapter 不产生。
- user/system/developer 不带 source；durable event 类型已表达来源。V1-04 若要补 source，向后兼容。
- image/file/tool-addition/removal 不在本 V1 的类型里。
- 所有 dataclass 在构造时 deep-freeze 序列/映射字段；`ToolSchema.parameters`、`headers`、`extra_body` 不接受可变对象。

请求：

```python
@dataclass(frozen=True)
class ToolSchema:
    name: str
    description: str
    parameters: dict[str, Any]
    defer_loading: bool = False

@dataclass(frozen=True)
class GenerateOptions:
    provider: str
    model: str
    messages: tuple[RequestMessage, ...]
    system: str | None = None
    tools: tuple[ToolSchema, ...] | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    stop: tuple[str, ...] | None = None
    reasoning_effort: str | None = None
    cancel: CancelToken | None = None
    session_id: str | None = None
    purpose: str | None = None

@dataclass(frozen=True)
class LlmCallConfig:
    provider: str
    model: str
    reasoning_effort: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    stop: tuple[str, ...] | None = None
```

`call_config_equals(a, b)` 按字段比较（`stop` 逐项）；`prepare_call` 用它做 dispatch 前校验。

`TokenUsage`：

```python
@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int
    output_tokens: int
    total_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    reasoning_tokens: int | None = None
```

构造时校验：

- 所有计数是非负 safe int；
- `reasoning_tokens <= output_tokens`；
- 若 `total_tokens` 存在，必须 `>= input_tokens + output_tokens + cache_read + cache_write`（否则 adapter 应省略 total，而不是构造矛盾值）。

`FinishReason`：

```python
@dataclass(frozen=True)
class Stop: kind: Literal["stop"] = "stop"
@dataclass(frozen=True)
class ToolCalls: kind: Literal["tool-calls"] = "tool-calls"
@dataclass(frozen=True)
class MaxTokens: kind: Literal["max-tokens"] = "max-tokens"
@dataclass(frozen=True)
class Aborted: kind: Literal["aborted"] = "aborted"; failure: LlmFailure
@dataclass(frozen=True)
class Error: kind: Literal["error"] = "error"; failure: LlmFailure
FinishReason = Stop | ToolCalls | MaxTokens | Aborted | Error
```

`LlmFailure` / `LlmError`：

```python
@dataclass(frozen=True)
class LlmFailure:
    message: str
    code: str
    status: int | None = None
    provider_retry_after_ms: int | None = None
    request_id: str | None = None

class LlmError(Exception):
    failure: LlmFailure
    @classmethod
    def from_failure(cls, failure: LlmFailure, cause: BaseException | None = None) -> "LlmError": ...
```

failure code 词汇（merge-extensible）：

```text
ABORTED, AUTH, CONTENT_REFUSED, CONTEXT_WINDOW_EXCEEDED, EMPTY_RESPONSE,
INVALID_REQUEST, INVALID_RESPONSE, INVALID_TOOL_ARGUMENTS, MALFORMED_RESPONSE,
MISSING_CREDENTIAL, NO_ADAPTER, QUOTA, RATE_LIMIT, SERVER, STREAM_CLOSED,
TIMEOUT, TRANSPORT, UNKNOWN, HTTP_<status>
runtime: DUPLICATE_ADAPTER, INVALID_ADAPTER, INVALID_PREPARED_CALL,
         REGISTRATION_DISPOSED, UNSUPPORTED_REASONING_EFFORT,
         INVALID_MODEL_INFO, INVALID_MODEL_CONTEXT, INVALID_MODEL_MAX_TOKENS
```

`ReplayEnvelope`：

```python
@dataclass(frozen=True)
class ReplayEnvelope:
    response: Any
    blocks: tuple[Any, ...] | None = None
```

`StreamChunk`：

```python
@dataclass(frozen=True)
class BlockStart:
    type: Literal["block-start"] = "block-start"
    index: int
    block_type: str

@dataclass(frozen=True)
class TextDelta:
    type: Literal["text-delta"] = "text-delta"
    index: int
    text: str

@dataclass(frozen=True)
class ReasoningDelta:
    type: Literal["reasoning-delta"] = "reasoning-delta"
    index: int
    text: str

@dataclass(frozen=True)
class ToolCallDelta:
    type: Literal["tool-call-delta"] = "tool-call-delta"
    index: int
    id: str
    name: str | None
    arguments_delta: str

@dataclass(frozen=True)
class BlockEnd:
    type: Literal["block-end"] = "block-end"
    index: int
    block: ContentBlock

@dataclass(frozen=True)
class UsageChunk:
    type: Literal["usage"] = "usage"
    usage: TokenUsage

@dataclass(frozen=True)
class FinishChunk:
    type: Literal["finish"] = "finish"
    reason: FinishReason
    replay_state: ReplayEnvelope | None = None

StreamChunk = BlockStart | TextDelta | ReasoningDelta | ToolCallDelta | BlockEnd | UsageChunk | FinishChunk
```

`to_record()` / `from_record()` 用于 durable stream 与测试 fixture；字段名使用 camelCase（`blockType`、`argumentsDelta`、`replayState`），与 DSH 一致。

### 6.3 Stream 协议约束

1. `index` 是非负 safe int；同一 index 的 delta 在 block-end 前累积。
2. `block-start` 可选；delta-only 合法。
3. `block-end` 携带完整 block，第一次关闭生效；之后同 index 的 delta 忽略。
4. `usage` 最多一个生效值，最后到者胜；必须在 terminal `finish` 之前。
5. `finish` 是终止 chunk；runtime 在 yield finish 后停止读取 adapter，并关闭 iterator。
6. `finish` 缺失时，assembler 默认 `stop`；但 adapter 契约要求显式 finish。
7. `tool-call` 的 `arguments` 是原始 JSON 字符串，不在 adapter 里解析成 dict；解析/校验属于 tool runtime（V1-03）。
8. `max-tokens` 时，assembler 丢弃所有 tool-call block；被截断的 JSON 不抛 `INVALID_TOOL_ARGUMENTS`。

### 6.4 BlockAssembler

公开方法：

```python
class BlockAssembler:
    def push(self, chunk: StreamChunk) -> None: ...
    def blocks(self) -> tuple[ContentBlock, ...]: ...
    def interrupted_blocks(self) -> tuple[ContentBlock, ...]: ...
    @property
    def usage(self) -> TokenUsage | None: ...
    @property
    def finish(self) -> FinishReason: ...
    @property
    def replay_state(self) -> ReplayEnvelope | None: ...
    def message(self, source: ModelMessageSource) -> AssistantMessage: ...
```

行为：

- 按 first-seen index 保序；
- `BlockStart` 只创建 partial，不重复；
- `TextDelta` / `ReasoningDelta` 追加；
- `ToolCallDelta` 设置 id、可选 name、追加 arguments；
- `BlockEnd` 设置 authoritative block；
- `UsageChunk` 覆盖 usage；
- `FinishChunk` 设置 finish / replay；
- `blocks()` 在 max-tokens 时过滤 tool-call；
- `interrupted_blocks()` 只保留非空白 text/reasoning；
- `replay_state` 的 `blocks` 长度与全部 block 数不一致时返回 None；max-tokens 过滤时同步过滤 replay blocks。

### 6.5 Compact stream

```python
AssistantStreamRecord =
  TextChunks(time0, index, dt, texts)
  | ReasoningChunks(time0, index, dt, texts)
  | ToolCallChunks(time0, index, dt, id, name?, args)
  | RawChunk(time, chunk)
```

`AssistantStreamAccumulator`：

- `push(time_ms, chunk)` 返回冻结的 `TimedStreamChunk`；
- 连续同 index 的 text/reasoning delta 合成 run，保留 `dt` 间隔；
- tool-call delta 只有 id、index、name 都相同且时间连续时才合并；
- 其他 chunk 原样保存；
- `snapshot()` 返回不可变 records；
- `expand(records)` 重建原始 timed chunk 序列，校验字段；
- `last_chunk(records, "usage")`、`join_text(records)`、`first_token_time(records)`、`assemble(records)` 供 V1-04/06 消费。

### 6.6 Attempt 帧

V1-02a 不写 Session，但 retry 必须按 attempt 结算；否则“先输出一半，再重试”会让消费者无法区分两次尝试。

```python
@dataclass(frozen=True)
class AttemptStart:
    type: Literal["attempt-start"] = "attempt-start"
    attempt_id: str
    provider: str
    model: str

@dataclass(frozen=True)
class AttemptChunk:
    type: Literal["attempt-chunk"] = "attempt-chunk"
    attempt_id: str
    index: int
    time: int
    chunk: StreamChunk

@dataclass(frozen=True)
class SuccessOutcome:
    kind: Literal["success"] = "success"
    message: AssistantMessage
    usage: TokenUsage | None
    finish: FinishReason
    stream: tuple[AssistantStreamRecord, ...]
    replay_state: ReplayEnvelope | None

@dataclass(frozen=True)
class FailureOutcome:
    kind: Literal["failure"] = "failure"
    failure: LlmFailure
    usage: TokenUsage | None
    stream: tuple[AssistantStreamRecord, ...]

@dataclass(frozen=True)
class AbortedOutcome:
    kind: Literal["aborted"] = "aborted"
    failure: LlmFailure
    visible_blocks: tuple[ContentBlock, ...]
    usage: TokenUsage | None
    stream: tuple[AssistantStreamRecord, ...]

AttemptOutcome = SuccessOutcome | FailureOutcome | AbortedOutcome

@dataclass(frozen=True)
class AttemptEnd:
    type: Literal["attempt-end"] = "attempt-end"
    attempt_id: str
    index: int
    outcome: AttemptOutcome
```

`RetrySchedule` / `RetryStarted` / `FallbackSchedule` 是 call-level 帧，定义在 §6.8、§6.9。`CallFrame` 是它们的 union：

```python
CallFrame = AttemptStart | AttemptChunk | AttemptEnd | RetrySchedule | RetryStarted | FallbackSchedule
```

`AttemptAccumulator`：

- 持有 `AssistantStreamAccumulator` + `BlockAssembler`；
- `push(chunk)` 记录时间、喂两个组件、返回 `AttemptChunk`；
- `finish_success()` 产出 `SuccessOutcome`；
- `finish_failure(failure)` 产出 `FailureOutcome`；
- `finish_aborted(failure)` 产出 `AbortedOutcome`（`visible_blocks = interrupted_blocks()`）；
- 不做持久化，不决定写哪个事件。

V1-04 映射：

- `SuccessOutcome` -> `assistant/message`；
- `FailureOutcome` -> `assistant/attempt`，再走 request-error；
- `AbortedOutcome` 且 `visible_blocks` 非空 -> `assistant/message {interrupted: true}`；
- `AbortedOutcome` 且无可见内容 -> `assistant/attempt`。

`AttemptEnd` 是 settlement barrier：调用方必须先持久化/处理它，再消费后续 `RetrySchedule` / `FallbackSchedule`；持久化失败必须终止，不能继续 retry/fallback。V1-02a 的 executor 只负责发出帧，不替调用方做这个决定。

### 6.7 LlmRuntime

```python
class LlmRuntime:
    def register_adapter(self, providers: Sequence[str], adapter: LlmAdapter) -> AdapterRegistrationHandle: ...
    def list_providers(self) -> tuple[LlmProviderInfo, ...]: ...
    def provider_retry_policy(self, provider: str) -> RetryPolicy: ...
    def prepare_call(self, config: LlmCallConfig, cancel: CancelToken | None = None,
                     configure: Callable[[LlmCallConfig, LlmResolvedModelInfo], LlmCallConfig] | None = None) -> PreparedLlmCall: ...
    def stream(self, options: GenerateOptions) -> Iterator[StreamChunk]: ...
```

`register_adapter`：

- `providers` 非空、无重复、非空字符串；
- 已注册的 provider 冲突 -> `DUPLICATE_ADAPTER`，all-or-nothing；
- 每个 provider 的 `provider_info` 必须 id 对齐、name 非空；
- retry policy 在注册时解析并冻结；
- 返回 handle：`dispose()` + `replace(providers)`；`replace` 先验证全部候选，再原子替换；dispose 后 replace -> `REGISTRATION_DISPOSED`；
- 内部用 `threading.RLock` 保护 registry 读写；不是模块级 dict。

`prepare_call`：

1. `cancel.raise_if_cancelled()`；
2. 查 registration，没有 -> `NO_ADAPTER`；
3. `adapter.prepare_call(provider, model, cancel)` 返回 `PreparedAdapterCall(model_info, stream)`；
4. `normalize_model_info` 校验 provider/id/name/context/maxTokens/modalities/reasoning；
5. 可选 `configure` 在默认值和校验前选择 controls，但不能改 provider/model；
6. `resolve_call_config` 物化 default maxTokens / reasoning effort；显式不支持的 effort -> `UNSUPPORTED_REASONING_EFFORT`；
7. deep-freeze config；
8. 返回 `PreparedLlmCall`：config、retry_policy、context_window、input_modalities、system_prompt_update、tool_update、adapter_defaults、`stream(options)`。

`PreparedLlmCall.stream`：

- 只能 dispatch 一次；重复 -> `INVALID_PREPARED_CALL`；
- `call_config_equals(options, config)` 不成立 -> `INVALID_PREPARED_CALL`；
- dispatch 走 `runtime.stream_with_registration`。

`LlmRuntime.stream`：

- 单 attempt，不 retry、不 fallback；
- 无 adapter -> in-band terminal `finish(error, NO_ADAPTER)`（与 DSH adapter boundary 一致）；
- adapter prepare/dispatch/iteration 失败 -> terminal `finish(error|aborted)`；
- 消费者提前停止 -> `finally` 关闭 adapter iterator；
- 收到 finish 后停止继续 yield，并关闭 iterator；
- 不写 Session，不调用 tool，不解析 tool 参数。

`for_adapter`：

- 对每条 assistant message，如果 `source.replay_state` 存在，且历史 provider 当前不属于目标 adapter，则剥离 replay_state，只保留 provider/model；
- 当前两个 adapter 不产生 replay state，但测试用 fake adapter 覆盖。

### 6.8 Retry

```python
@dataclass(frozen=True)
class RetryPolicy:
    mode: Literal["normal", "always"] = "normal"
    max_retries: int = 5
    retryable_codes: frozenset[str] = frozenset({
        "EMPTY_RESPONSE", "INVALID_TOOL_ARGUMENTS", "RATE_LIMIT",
        "SERVER", "TIMEOUT", "TRANSPORT",
    })
    initial_delay_ms: int = 500
    max_delay_ms: int = 10_000
    jitter_ratio: float = 0.1

@dataclass(frozen=True)
class RetryState:
    retry: int = 0
    retry_id: str | None = None

@dataclass(frozen=True)
class RetrySchedule:
    type: Literal["retry-schedule"] = "retry-schedule"
    retry_id: str
    provider: str
    policy_key: str
    retry: int
    max_retries: int | None
    delay_ms: int
    failure: LlmFailure

@dataclass(frozen=True)
class RetryStarted:
    type: Literal["retry-started"] = "retry-started"
    retry_id: str
    retry: int

@dataclass(frozen=True)
class AttemptRun:
    provider: str
    model: str
    stream: Iterator[StreamChunk]
```

`RetryExecutor`：

```python
class RetryExecutor:
    def stream(
        self,
        attempt_factory: Callable[[RetryState], AttemptRun],
        policy: RetryPolicy,
        state: RetryState,
        cancel: CancelToken,
        on_scheduled: Callable[[RetrySchedule], None] | None = None,
        on_started: Callable[[RetryStarted], None] | None = None,
        random: Callable[[], float] | None = None,
        clock: Callable[[], int] | None = None,
        *,
        provider: str,
        model: str,
    ) -> Iterator[CallFrame]: ...
```

`attempt_factory` 必须在每次调用时重新 `prepare_call` 并返回新的 `AttemptRun`；不能复用一次性 `PreparedLlmCall`。factory 绑定一条 route，`provider/model` 是该 route 的身份；`AttemptRun.provider/model` 是本次 attempt 的实际路由。

**factory 失败**：`prepare_call`/factory 抛出的异常必须被 executor 捕获，合成 `AttemptStart` + 空 stream 的 `AttemptEnd(failure|aborted)`，再按 retry/fallback policy 决策；不能让异常直接穿透，否则 `NO_ADAPTER` 等 fallback code 永远不可达。

行为：

1. 每次 attempt 用新的 `AttemptAccumulator` 和新的 `attempt_id`；
2. 逐 chunk yield `AttemptChunk`；
3. attempt 结束 yield `AttemptEnd`；
4. `SuccessOutcome` -> 结束；
5. `AbortedOutcome` -> 结束，不 retry；
6. `FailureOutcome`：
   - code 不在 `retryable_codes` -> 结束；
   - `normal` 且 `state.retry >= max_retries` -> 结束；
   - `providerRetryAfterMs` 存在且 > `max_delay_ms`：normal -> 结束；always -> 本地 backoff；
   - 计算 delay（bounded exponential + symmetric jitter，指数上限 1024，最后 clamp `max_delay_ms`）；
   - `retry = state.retry + 1`；
   - `retry_id` 首次生成 UUID，后续复用；
   - 构造 `RetrySchedule`，先调用 `on_scheduled`（V1-04 在这里 append `llm/retry`），再 yield `RetrySchedule` frame，再 `cancel.wait(delay)`；
   - 等待被取消 -> 不再发起下一次 attempt，不调用 `on_started`；上一条 `AttemptEnd(failure)` 是最后一条 outcome，由调用方决定 turn/step 收尾；
   - 等待成功 -> 调用 `on_started`（V1-04 在这里 append `llm/retry-started`），yield `RetryStarted` frame，更新 state，进入下一次 attempt。
7. `maxRetries` 是首次之后的重试次数；`max_retries=0` 表示不重试。
8. `always` 模式无上限，直到成功、取消或调用方停止；测试必须用 cancel 收尾。`always` 忽略 `max_retries` / `retryable_codes`，但字段仍保留在类型里，便于配置复用。
9. `state` 由调用方持有；V1-04 用 Session projection 恢复 `retry`/`retry_id`，V1-02a 不藏全局状态。Executor 内部维护当前 retry；每个 `RetrySchedule` 都携带 `retry`/`retry_id`，调用方据此持久化。结束时最后一条 schedule 即最新状态；没有 schedule 则 state 不变。
10. `random` 只用于测试确定性；生产默认 `random.random`。
11. `on_scheduled` / `on_started` 抛错视为 fail-closed：不继续等待或重试，向上传播。V1-04 的 Session append 失败不能被吞。

`policy_key`：canonical JSON，包含 mode、maxRetries、排序后的 retryableCodes、initialDelayMs、maxDelayMs、jitterRatio（always 不包含 maxRetries/codes）。改变 policy 产生新 key，不复用旧计数。

### 6.9 Fallback

```python
@dataclass(frozen=True)
class Route:
    provider: str
    model: str
    retry_policy: RetryPolicy | None = None

@dataclass(frozen=True)
class RoutePlan:
    routes: tuple[Route, ...]
    allow_fallback_codes: frozenset[str] = frozenset({
        "AUTH", "QUOTA", "RATE_LIMIT", "SERVER", "TIMEOUT",
        "TRANSPORT", "NO_ADAPTER", "EMPTY_RESPONSE",
    })

@dataclass(frozen=True)
class FallbackSchedule:
    type: Literal["fallback-schedule"] = "fallback-schedule"
    from_provider: str
    from_model: str
    to_provider: str
    to_model: str
    failure: LlmFailure
```

`FallbackExecutor.stream`：

- 校验 routes 非空、provider/model 非空、不重复（同 provider+model）；
- 对每条 route 调 `RetryExecutor.stream`，把 frames 透传；记录该 route 是否产生过**内容 chunk**（text-delta / reasoning-delta / tool-call-delta / block-end with non-empty text/reasoning/tool-call）；
- 当前 route 以 `FailureOutcome` 结束：
  - 若产生过内容 chunk -> 结束，不 fallback；
  - 若 code 不在 `allow_fallback_codes` -> 结束；
  - 若还有下一条 route -> yield `FallbackSchedule(from, to, failure)`，进入下一条；
- `AbortedOutcome` -> 结束；
- 所有 route 失败 -> 最后一条的 `FailureOutcome`；
- `FallbackSchedule` 只是帧，不写 Session；V1-04 若需要 durable fallback 记录，再增加事件（本 V1 不加）。

`FallbackExecutor`：

```python
class FallbackExecutor:
    def stream(
        self,
        plan: RoutePlan,
        attempt_factory: Callable[[Route], Callable[[RetryState], AttemptRun]],
        default_policy: RetryPolicy,
        state_for_route: Callable[[Route, RetryPolicy], RetryState],
        cancel: CancelToken,
        on_scheduled: Callable[[RetrySchedule], None] | None = None,
        on_started: Callable[[RetryStarted], None] | None = None,
    ) -> Iterator[CallFrame]: ...
```

retry 状态按 provider+policyKey 隔离；每条 route 通过 `state_for_route` 取自己的 `RetryState`，不能把 primary 的 retry 计数带到 fallback。V1-04 用 Session projection 实现这个回调。

**为什么不允许内容后 fallback**：DSH 在 step 准备后固定 provider/model，避免把不同 provider 的 token、cache、content policy 混在一起。V1-02a 的 route plan 是显式扩展，但仍然遵守“内容一旦开始就固定路由”的底线。

### 6.10 Transport / SSE / timeout / cancel

#### 6.10.1 HTTP transport

```python
@dataclass(frozen=True)
class HttpRequest:
    method: str
    url: str
    headers: Mapping[str, str]
    body: bytes
    timeout_s: float

class HttpResponse(Protocol):
    status: int
    headers: Mapping[str, str]
    def iter_bytes(self) -> Iterator[bytes]: ...
    def close(self) -> None: ...

class HttpTransport(Protocol):
    def open(self, request: HttpRequest, cancel: CancelToken) -> HttpResponse: ...

class TransportError(Exception):
    kind: Literal["timeout", "network", "cancelled"]
```

`UrllibHttpTransport`：

- `open` 不因 HTTP 非 2xx 抛错，而是返回带 status/headers/body 的 response，让 adapter 分类 provider error；
- 网络/连接错误 -> `TransportError`；
- `open` 注册 cancel 回调，取消时关闭 response；`close` 注销并 join watcher；
- `iter_bytes` 每次 read 前检查 cancel；读取超时 -> `TransportError("timeout")`；
- 不把响应体一次性读入内存。

#### 6.10.2 SSE

```python
@dataclass(frozen=True)
class SseEvent:
    event: str | None
    data: str
    id: str | None = None
    retry_ms: int | None = None
```

`parse_sse(chunks, on_activity)`：

- UTF-8 incremental decoder；统一 CRLF/CR；
- comment/keep-alive 也调用 `on_activity`；
- 多行 `data:` 用 `\n` 连接；
- 空行 dispatch；未终止尾部不 dispatch；
- `[DONE]` 作为 data 交给 adapter；
- 非法 JSON 由 adapter 转 `MALFORMED_RESPONSE`；
- 单帧超过上限（默认 1 MiB）-> `MALFORMED_RESPONSE`。

`CancelToken`：

```python
class CancelReason(str, Enum):
    USER = "user"
    DEADLINE = "deadline"
    IDLE_TIMEOUT = "idle_timeout"
    DISPOSED = "disposed"

class CancelToken:
    def cancel(self, reason: CancelReason = CancelReason.USER) -> None: ...
    @property
    def cancelled(self) -> bool: ...
    @property
    def reason(self) -> CancelReason | None: ...
    def raise_if_cancelled(self) -> None: ...  # LlmError(ABORTED)
    def wait(self, timeout_s: float | None) -> bool: ...  # True if cancelled
    @classmethod
    def combine(cls, *tokens: CancelToken) -> CancelToken: ...
    @classmethod
    def deadline(cls, seconds: float, reason: CancelReason = CancelReason.DEADLINE) -> CancelToken: ...
```

约束：

- 线程安全；`cancel` 幂等；
- `combine` 返回的 token 在任一子 token 取消时取消，reason 取最先取消者；
- `deadline` 用 daemon timer；token 被 GC 前 cancel 以清理 timer；
- adapter 在 connect、每次 read 前、每次 yield 前检查；
- transport 在 cancel 时关闭底层 response，不能只等 read timeout。

`IdleWatchdog`：

- 由 adapter/transport 创建，绑定一个派生 `CancelToken`；
- `pulse()` 在收到任何 SSE 字节/事件（包括 comment/keep-alive）时重置；
- `stream_idle_timeout_s` 超时 -> cancel(IDLE_TIMEOUT)；
- adapter 捕获后映射 `TIMEOUT`；
- 关闭时停止 monitor 线程并 join。

`request_timeout_s`：

- 连接 + 响应头阶段；
- 超时 -> `TransportError(kind="timeout")` -> `TIMEOUT`；
- 不控制总流时长。

总预算：

- 调用方用 `CancelToken.deadline()`；取消原因 DEADLINE -> `ABORTED`；
- V1-04 的 turn 时间预算用这个机制，不在 adapter 里藏 deadline。

### 6.11 Adapters

#### 6.11.1 通用 adapter 契约

```python
class LlmAdapter(ABC):
    @abstractmethod
    def provider_info(self, provider: str) -> LlmProviderInfo: ...
    def provider_retry_policy(self, provider: str) -> RetryPolicy | None: return None
    def prepare_call(self, provider: str, model: str, cancel: CancelToken | None = None) -> PreparedAdapterCall: ...
    @abstractmethod
    def stream(self, options: GenerateOptions) -> Iterator[StreamChunk]: ...
```

`LlmProviderInfo`：

```python
@dataclass(frozen=True)
class LlmProviderInfo:
    id: str
    name: str
```

`PreparedAdapterCall`：

```python
@dataclass(frozen=True)
class PreparedAdapterCall:
    model: LlmResolvedModelInfo
    stream: Callable[[GenerateOptions], Iterator[StreamChunk]]
```

adapter 负责拼接 endpoint：`base_url` 已以 `/responses` 或 `/chat/completions` 结尾时不重复拼接；`api_key` 为空时在发请求前抛 `MISSING_CREDENTIAL`。

`ReasoningEffort`：

```python
@dataclass(frozen=True)
class ReasoningEffort:
    id: str
    name: str
    description: str | None = None
```

`LlmResolvedModelInfo`：

```python
@dataclass(frozen=True)
class LlmResolvedModelInfo:
    provider: str
    id: str
    name: str
    description: str | None = None
    context_window: int | None = None
    default_max_tokens: int | None = None
    input_modalities: tuple[str, ...] | None = None
    reasoning_efforts: tuple[ReasoningEffort, ...] | None = None
    default_reasoning_effort: str | None = None
    system_prompt_update: Literal["in-history"] | None = None
    tool_update: Literal["in-history", "addition-only"] | None = None
```

`normalize_model_info` 校验：

- provider/id 与请求一致；
- name 非空；
- context_window > 0；
- default_max_tokens > 0；
- input_modalities 只含 text/image；
- reasoning efforts id/name 非空且唯一，default 必须在 efforts 内；
- system_prompt_update / tool_update 枚举合法。

#### 6.11.2 `OpenAIResponsesAdapter`

配置：`LlmProviderConfig`（base_url、api_key、headers、timeouts、models、extra_body、retry_policy）。

请求：

- `model`、`input`、`max_output_tokens`、`stream: true`、`store: false`；
- system/developer text -> `instructions`（`\n\n` 连接）；
- user -> `{"role":"user","content":[{"type":"input_text","text":...}]}`；
- assistant -> text -> `{"role":"assistant","content":[{"type":"output_text","text":...}]}`；tool-call -> `function_call` item；
- tool result -> `function_call_output`；
- tools -> `{"type":"function","name","description","parameters"}`；
- `extra_body` 合并（provider 扩展，如 thinking）。

流事件：

| Responses event | 输出 |
|---|---|
| `response.output_item.added`（message） | `block-start` text（按 output_index） |
| `response.output_text.delta` | `text-delta` |
| `response.output_item.added`（reasoning） | `block-start` reasoning |
| `response.reasoning_text.delta` / `response.reasoning_summary_text.delta` | `reasoning-delta` |
| `response.output_item.added`（function_call） | `block-start` tool-call + `tool-call-delta`（id/name/空 args） |
| `response.function_call_arguments.delta` | `tool-call-delta` |
| `response.output_item.done` | `block-end`（完整 block；tool-call 非 max-tokens 时校验 JSON object） |
| `response.completed` | `usage` + `finish` |
| `response.incomplete` | `max-tokens` 或 `CONTENT_REFUSED`/`ERROR` |
| `response.failed` / `error` | `LlmError`（provider code/status 分类） |
| `[DONE]` | 结束；若之前没有 completed/incomplete -> `STREAM_CLOSED` |

`response.completed` / `response.incomplete` 到达时仍有未关闭 block -> `MALFORMED_RESPONSE`。

finish 映射：

- `completed`：有 tool-call -> `tool-calls`，否则 `stop`；
- `incomplete_details.reason == "max_output_tokens"` -> `max-tokens`；
- `incomplete_details.reason == "content_filter"` -> `CONTENT_REFUSED`；
- 其他 incomplete -> `INVALID_RESPONSE`。

空响应：

- completed 且没有任何 block -> `EMPTY_RESPONSE`；
- 有 tool-call 但 args 不是 JSON object，且 finish 不是 max-tokens -> `INVALID_TOOL_ARGUMENTS`。

#### 6.11.3 `OpenAIChatAdapter`

请求：

- `model`、`messages`、`temperature`、`max_tokens`、`stream: true`；
- `stream_options: {"include_usage": true}`（config 可关）；
- system/developer -> system message；
- user -> user；
- assistant -> content text + `tool_calls`；
- tool -> `{"role":"tool","tool_call_id","content"}`；
- tools -> `{"type":"function","function":{"name","description","parameters"}}`；
- `extra_body` 合并。

流事件：

- `choices[0].delta.reasoning_content` / `.reasoning` -> reasoning block + delta；
- `choices[0].delta.content` -> text block + delta；
- `choices[0].delta.tool_calls[]` 按 `index` 合并 id/name/arguments -> tool-call block + delta；
- `choices[0].finish_reason`：`stop` -> stop；`tool_calls` -> tool-calls；`length` -> max-tokens；`content_filter` -> CONTENT_REFUSED；其他非空 -> INVALID_RESPONSE；
- `finish_reason` 之后只接受 usage 或 `[DONE]`；若再出现 content/tool delta -> `MALFORMED_RESPONSE`；
- 最终 usage chunk（可能 choices 为空）在 finish 前被消费；adapter 延迟到 `[DONE]`/EOF 才发 `finish`，保证 usage 在前；
- `[DONE]` 正常结束；EOF 无 `[DONE]` 且无 finish -> `STREAM_CLOSED`；
- 空响应 -> `EMPTY_RESPONSE`；
- tool args 校验同上。

#### 6.11.4 V1-02b 的 Messages adapter（本 V1 不实现，但必须留 seam）

DSH 的 `llm-deepseek` 是 Messages API（thinking/tool_use/content_block），当前书友的 DeepSeek/MiMo 路由走 OpenAI-compatible Responses/Chat。用户已裁决三种协议都做，但拆成两个 V1：

- V1-02a：只实现 Responses + Chat；
- V1-02b：实现 Messages adapter。

V1-02a 必须保证以下 seam，使 02b 不需要改 runtime：

- `ReasoningBlock` / `ToolCallBlock` / `ReplayEnvelope` / `TokenUsage` 已能表达 Messages 的 thinking、tool_use、cache 和 signature；
- `LlmAdapter` / `PreparedLlmCall` / `LlmRuntime` 中不出现 Responses/Chat 专属分支；
- `for_adapter` 按 adapter 实例剥离 replay state，避免跨 adapter 透传 signature；
- `StreamChunk` 的 block-start/end 与 reasoning-delta 足以表达 Messages 的 content_block 生命周期；
- `FinishReason` 已覆盖 stop / tool-calls / max-tokens / aborted / error；
- `GenerateOptions.reasoning_effort` 能映射 Messages 的 thinking effort。

02b 新增 `adapters/deepseek_messages.py`、Messages serialize/translate（具体文件名在 02b 文档定），复用 02a 的 transport/SSE/assembler/attempt/retry。02b 不实现 DSH `llm-deepseek` 的 files/images/betas/extensions。

### 6.12 Usage 归一化

统一规则：

- `input_tokens` 必须是未缓存输入；
- `cache_read_tokens` / `cache_write_tokens` 单独计；
- `total_tokens` 是完整 prompt+output（含 cache），不是“未缓存 + output”；
- `reasoning_tokens` 是 output 子集；
- 所有计数非负 safe int。

Responses：

```text
prompt_total = usage.input_tokens
cached = usage.input_tokens_details.cached_tokens
input_uncached = prompt_total - cached
output = usage.output_tokens
reasoning = usage.output_tokens_details.reasoning_tokens
total = usage.total_tokens 或 prompt_total + output
cache_read = cached
cache_write = None
```

Chat：

```text
prompt_total = usage.prompt_tokens
cached = usage.prompt_tokens_details.cached_tokens
         | usage.prompt_cache_hit_tokens
         | usage.cached_tokens
         | usage.cache_read_input_tokens
input_uncached = prompt_total - cached
output = usage.completion_tokens
reasoning = usage.completion_tokens_details.reasoning_tokens
            | usage.reasoning_tokens
total = usage.total_tokens 或 prompt_total + output
cache_read = cached
cache_write = None
```

异常：

- 负数/非整数 -> `MALFORMED_RESPONSE`；
- cached > prompt_total -> `MALFORMED_RESPONSE`；
- reasoning > output -> `MALFORMED_RESPONSE`；
- total < input_uncached + cached + output -> 省略 total（不 fail，provider 可能给的是近似值）；
- total 存在且一致 -> 保留。

### 6.13 Session schema 扩展

V1-02a 需要改 `src/bookfriend/harness/session/events.py`：

1. `_validate_blocks` 接受 `reasoning`：
   - `type == "reasoning"`；
   - `text` 是字符串（允许空）；
   - 只在 assistant message 上允许（与 tool-call 一样）。
2. `assistant/message` 的 `source`（如果存在）：
   - `kind == "model"`；
   - `provider` / `model` 非空字符串；
   - `replayState` 如果是 lossless JSON；
   - 不存在时仍接受（V1-01 fixtures 兼容）；V1-04 写事件时必须带。
3. `assistant/message` 的 `usage`（如果存在）：
   - `inputTokens` / `outputTokens` 必填非负 int；
   - `totalTokens` / `cacheReadTokens` / `cacheWriteTokens` / `reasoningTokens` 可选非负 int；
   - `reasoningTokens <= outputTokens`；
   - 不要求 total 一致（与 adapter 的“省略不一致 total”一致）。
4. 不改 `_validate_stream`；DSH compact stream 的 session 校验迁移放 V1-04。
5. 不改事件词汇表；`assistant/attempt` 已存在。

测试要求：

- 新增 reasoning block 正例；
- tool-call 在 user message 上仍拒绝；
- reasoning 在 user message 上拒绝；
- 非法 source/usage 拒绝；
- 全部 V1-01 测试保持通过。

### 6.14 配置与依赖方向

```python
@dataclass(frozen=True)
class LlmModelConfig:
    id: str
    name: str
    context_window: int | None = None
    max_tokens: int | None = None
    input_modalities: tuple[str, ...] = ("text",)
    reasoning_efforts: tuple[ReasoningEffort, ...] = ()
    default_reasoning_effort: str | None = None
    system_prompt_update: str | None = None
    tool_update: str | None = None

@dataclass(frozen=True)
class LlmProviderConfig:
    provider: str
    display_name: str
    base_url: str
    api_key: str
    headers: Mapping[str, str] = field(default_factory=dict)
    request_timeout_s: float = 120.0
    stream_idle_timeout_s: float = 360.0
    max_output_tokens: int = 65536
    models: tuple[LlmModelConfig, ...] = ()
    retry_policy: RetryPolicy | None = None
    extra_body: Mapping[str, Any] = field(default_factory=dict)
    include_usage: bool = True
```

- core 不读环境变量；app/domain composition 负责把 `MIMO_*` / `DEEPSEEK_*` 映射成 `LlmProviderConfig`（后续 V1）。
- core 不 import `novel_harness.config`。
- 测试用 fixture 构造 config，不发真实网络请求（本地 HTTP server 除外）。

### 6.15 实现顺序

1. `types.py` / `errors.py` / `cancel.py`：先冻结词汇表和错误 taxonomy。
2. `sse.py` / `transport.py`：SSE 与可取消 HTTP。
3. `assembler.py` / `stream.py` / `attempts.py`：装配与 attempt 帧。
4. `adapter.py` / `runtime.py`：registry、prepare、stream、adapter boundary。
5. `retry.py` / `fallback.py`：policy、executor、callbacks。
6. `adapters/openai_responses.py` / `openai_chat.py`：真实协议。
7. `session/events.py` reasoning/source/usage 扩展。
8. 测试与前向兼容（fake Messages-like adapter）。
9. 文档反哺。
10. V1-02b 另做 Messages adapter，不塞进 02a。

## 7. 验收标准

V1-02a 完成必须全部满足。

### 7.1 流式

- 本地 SSE server 发送第一个 text delta 后暂停，客户端在第二个 delta 发送前就 yield 第一个 delta（首 token 透传，不缓冲整条响应）。
- adapter 输出的 chunk 顺序满足：block-start 在 delta 前；block-end 在 delta 后；usage 在 finish 前；finish 后 runtime 不再 yield。
- delta-only stream（无 block-start/end）也能装配出正确 message。
- 阻塞/静默 stream 不拖死调用方，idle timeout 能触发。

### 7.2 取消

- connect 阶段取消 -> 2 秒内 `ABORTED`；worker 线程可能短暂残留到 `request_timeout`，但不得持有响应或影响后续调用。
- 流式阶段取消 -> 2 秒内结束，底层 socket 被关闭，attempt outcome 是 aborted。
- 静默流取消 -> 2 秒内结束，不依赖下一次 read 返回。
- retry 等待中取消 -> 不再发起下一次 attempt，不调用 `on_started`。
- 取消幂等；重复 cancel 不抛异常。

### 7.3 超时

- `stream_idle_timeout_s` 触发 -> `TIMEOUT`，attempt 失败，不产生成功 message。
- `request_timeout_s` 触发 -> `TIMEOUT`。
- 总时长只由 caller cancel 控制；runtime 没有隐藏 total timeout。
- timeout 不写 Session；attempt recorder 只看到 failure 帧。

### 7.4 Retry

- 429 -> retry -> 成功。
- 500 -> 按 policy 重试到上限，然后 terminal。
- 400/401/403 -> 默认不重试。
- `providerRetryAfterMs` 在 maxDelay 内被采用；超过 maxDelay 时 normal 放弃、always 用本地 backoff。
- `max_retries=0` 不重试；`max_retries=N` 最多 N 次额外尝试。
- `always` 模式在取消前持续重试；测试用 cancel 收尾。
- callback 顺序：`on_scheduled` -> wait -> `on_started` -> 下一次 attempt；取消时没有 `on_started`。
- retry 计数从传入 `RetryState` 恢复；policy 变化产生新 `policy_key`，不复用旧计数。
- 每次 retry 重新 prepare，不复用一次性 `PreparedLlmCall`。

### 7.5 Fallback

- 显式 route plan：primary AUTH 失败且无内容 -> fallback 成功。
- primary 已产生 text/tool-call delta 后失败 -> 不 fallback，terminal。
- primary 失败码不在 `allow_fallback_codes` -> 不 fallback。
- fallback 也失败 -> 返回最后一条 route 的 failure。
- 取消 -> 不 fallback。
- 没有 route plan 时 `LlmRuntime.stream` 不 fallback。

### 7.6 装配

- 交错 text/reasoning/tool-call block 保序。
- 重复 block-end / 关闭后 delta 被忽略。
- max-tokens 丢弃 tool-call block，并同步裁剪 replay blocks。
- interrupted prefix 只保留非空白 text/reasoning，不含 tool-call。
- usage 最后到者胜；finish 默认 stop（无 finish 时）。
- `replay_state.blocks` 长度不匹配时整块丢弃。

### 7.7 Usage

- Responses fixture：input/output/cache/reasoning/total 与预期一致。
- Chat fixture：prompt 包含 cached 时正确减去；`prompt_cache_hit_tokens` / `cached_tokens` / `input_tokens_details` 都能识别。
- `reasoning_tokens <= output_tokens`；非法计数 -> `MALFORMED_RESPONSE`。
- total 不一致时省略，不构造矛盾值。
- refusal 先 yield usage 再抛 `CONTENT_REFUSED`。

### 7.8 错误分类

- HTTP 401/403 -> AUTH；402/quota 文案 -> QUOTA；429 -> RATE_LIMIT；5xx/overloaded -> SERVER；400/413 -> INVALID_REQUEST；未分类 -> `HTTP_<status>`。
- context overflow 文案 -> CONTEXT_WINDOW_EXCEEDED。
- 网络错误 -> TRANSPORT；超时 -> TIMEOUT；abort -> ABORTED。
- 非法 SSE/JSON/event type -> MALFORMED_RESPONSE。
- 空响应 -> EMPTY_RESPONSE。
- 完整 tool args 不是 JSON object（非 max-tokens）-> INVALID_TOOL_ARGUMENTS。
- adapter throw -> terminal finish；非 Error -> UNKNOWN；consumer 错误不被吞。

### 7.9 Session schema

- assistant reasoning block 可持久化并通过 V1-01 validator。
- assistant source/usage 形状按 §6.13 校验。
- text/tool-call 行为不变；V1-01 全部测试通过。
- V1-02a 不 append Session；没有新的 `assistant/message` 写入路径。

### 7.10 边界与质量

- core 不 import `novel_harness`、`bookfriend.agent`、`bookfriend.server`。
- 不修改 server/API/前端。
- 没有模块级可变 registry / 全局 dict 冒充注册表。
- 没有临时线程 + dict 冒充 retry/fallback 状态。
- ruff clean；全量后端测试通过；新增 V1-02a 测试通过。
- 不需要真实 API key；本地 SSE server + fake transport 即可验收。

### 7.11 V1-02a 对 V1-02b 的前向兼容

- 注册一个 fake Messages-like adapter（只实现测试用的协议形状），能发 thinking/reasoning、tool_use、usage、replay state；runtime 无需改动即可流式、装配、取消。
- runtime 不出现 provider/protocol 分支；`for_adapter` 正确剥离跨 adapter replay state。
- V1-02a 不验收真实 Messages；真实 Messages 在 V1-02b 验收。

## 8. 测试计划

新增：

```text
tests/test_harness_v1_02a_types.py
tests/test_harness_v1_02a_sse.py
tests/test_harness_v1_02a_assembler.py
tests/test_harness_v1_02a_stream.py
tests/test_harness_v1_02a_transport.py
tests/test_harness_v1_02a_adapters.py
tests/test_harness_v1_02a_runtime.py
tests/test_harness_v1_02a_retry.py
tests/test_harness_v1_02a_fallback.py
tests/test_harness_v1_02a_cancel.py
tests/test_harness_v1_02a_usage.py
tests/test_harness_v1_02a_session_schema.py
```

覆盖：

- types：frozen、JSON lossless、字段名、finish/usage 校验。
- sse：comments、CRLF、多行 data、`[DONE]`、非法 JSON、event type mismatch、未终止尾部、BOM、大帧上限。
- assembler：全部 chunk 类型、delta-only、交错、重复关闭、max-tokens、interrupted、replay 对齐、finish 默认。
- stream：run packing、dt 重建、tool-call 合并条件、expand 校验、first token/visible content。
- transport：本地 HTTP server、首字节、取消关闭、超时、HTTP 错误体、连接错误。
- responses adapter：文本/推理/tool call、usage、completed/incomplete/failed、空响应、非法 tool args、content filter。
- chat adapter：文本/推理/tool call by index、usage-only chunk、finish 延迟、`[DONE]`、EOF、空响应、非法 args。
- runtime：register/replace/dispose、重复 provider、prepare 默认值、dispatch once、config drift、NO_ADAPTER、adapter throw、consumer early close、for_adapter replay 剥离、fake Messages-like adapter 前向兼容。
- retry：正常/always、maxRetries、非重试码、retry-after、backoff 边界、取消、callback 顺序、state 恢复、policy key。
- fallback：成功、首内容前切换、首内容后禁止、码白名单、fallback 失败、取消。
- cancel：connect/stream/silent/retry wait、线程清理、幂等。
- usage：Responses/Chat 字段变体、cache 减法、reasoning、total 一致性、非法值。
- session schema：reasoning/source/usage 正反例；V1-01 回归。

真实边界：

- 本地 `http.server` SSE endpoint（真实 socket，不是 monkeypatch）验证首 token、取消、idle timeout。
- 不调用真实 provider；不依赖 API key。
- 可用录制 fixture 覆盖 provider JSON 形状。

## 9. 风险与回滚

| 风险 | 影响 | 缓解 |
|---|---|---|
| Python `urllib` 阻塞读/连接无法立即取消 | 取消延迟、短时线程残留 | 流读取设 socket timeout；connect 用 worker + 50ms cancel 轮询；取消后 worker 获得响应会关闭；本地 socket 测试 |
| SSE 边界处理错误 | 丢 token / 误判 finish | 独立 parser + CRLF/多行/尾部测试 |
| retry 后部分内容重复 | UI 看到两次尝试 | attempt 帧带 attempt_id；V1-04/06 按尝试渲染；失败 attempt 不写成 assistant/message |
| fallback 违背 DSH 路由固定 | provider/cache 混乱 | 显式 route plan；内容后禁止切换；文档标注项目扩展 |
| usage cache 语义因协议不同 | 计费/预算偏差 | adapter 特定归一化；fixture 精确断言 |
| reasoning block 扩展触碰 V1-01 | 回归 | 只加 reasoning；V1-01 全量测试；source/usage 可选兼容 |
| 两个 adapter 范围过大 | V1-02a 延期 | 02a 只做当前真实协议；Messages 在 02b；image/file 后置 |
| 02a 抽象漏掉 Messages 需要 | 02b 被迫改 runtime | 02a 加 fake Messages-like adapter 测试 + 审查 gate |
| Messages 延后到 02b | 真实端点未验证 | 02b 用 mock + fixture + 真实 smoke；没有端点不宣称生产可用 |
| 无 Session 集成 | “不污染 session”只能在 LLM 层证明 | attempt recorder 测试；V1-04 再做真实 session 落盘验收 |
| 旧应用不受影响 | 无法端到端看到新 runtime | 预期如此；V1-04/06 再接 |

回滚：

- V1-02a 是独立包 `harness/llm/`，不接 server/API/前端；
- 删除 `harness/llm/` 与新增测试即可回滚；
- Session schema 扩展只增加 reasoning/source/usage 校验，回滚时恢复 `events.py` 即可；
- 旧应用始终走旧 `novel_harness.llm`，不受影响。

## 10. Wiki 反哺项

实现完成后：

1. `docs/dsh-wiki/17-migration-saas.md` 增加“V1-02a / V1-02b 实施注记”：
   - 实际包结构；
   - 02a 做 Responses/Chat；02b 做 Messages；02a 保证 seam；
   - retry executor 与 V1-04 的持久化分工；
   - 显式 route plan fallback 是项目扩展，DSH 没有自动 failover；
   - reasoning block schema 扩展；
   - `maxRetries` 语义与旧项目的差异；
   - 拆分原因与 Messages 真实端点验收边界。
2. `docs/开发404.md` 状态表更新 V1-02a / V1-02b 的文档链接与状态。
3. 如果实现中发现 wiki 12 的行号/片段漂移，按源码修正并重新跑证据审计。
4. 证据审计必须保持 `0 missing / 0 bad range / 0 snippet miss / 0 page without evidence`。

## 11. 实现结果（2026-12-11）

新增：

```text
src/bookfriend/harness/llm/
  __init__.py
  types.py
  errors.py
  cancel.py
  sse.py
  transport.py
  assembler.py
  stream.py
  attempts.py
  adapter.py
  runtime.py
  retry.py
  fallback.py
  config.py
  usage.py
  adapters/
    __init__.py
    common.py
    openai_responses.py
    openai_chat.py
```

修改：

```text
src/bookfriend/harness/session/events.py
  # reasoning block、assistant source、usage 形状校验
```

测试：

```text
tests/test_harness_v1_02a_types.py
tests/test_harness_v1_02a_sse.py
tests/test_harness_v1_02a_assembler.py
tests/test_harness_v1_02a_stream.py
tests/test_harness_v1_02a_transport.py
tests/test_harness_v1_02a_adapters.py
tests/test_harness_v1_02a_runtime.py
tests/test_harness_v1_02a_retry.py
tests/test_harness_v1_02a_fallback.py
tests/test_harness_v1_02a_cancel.py
tests/test_harness_v1_02a_usage.py
tests/test_harness_v1_02a_session_schema.py
```

结果：

- V1-02a 子集：107 passed；
- 全量后端：508 passed；
- ruff：clean；
- 本地真实 HTTP SSE server 覆盖首 token、取消关闭 socket、idle timeout；
- 未接 server/API/前端；未写 Session；
- V1-02b Messages adapter 未实现；fake Messages-like adapter 前向兼容测试已通过；
- 旧应用仍走 `novel_harness.llm`，未改动。

## 12. 审查记录

### 12.1 自审发现与修复（2026-12-11）

1. **`RetryExecutor` 消费 chunk 但没有 yield `AttemptChunk`**
   `FallbackExecutor` 因此看不到“是否已经产生内容”，消费者也丢失 attempt 帧。已改为 `yield from _consume(...)`，并补 fallback 内容测试。
2. **`UrllibHttpTransport` 使用 `read(8192)`**
   会阻塞到缓冲区填满或 EOF，首 token 实际不流式。已改为优先 `read1(8192)`，并补本地 SSE server 首 token 测试。
3. **idle timeout 不能中断阻塞 read**
   watchdog 取消 token 后，socket read 仍可能等到 5s 的 server 超时。已给流式响应设置 socket read timeout，并把 `TransportError(timeout)` 映射为 `TIMEOUT`；本地 SSE test 验证 <2s。
4. **`OpenAIResponsesAdapter.provider_info` 签名不接收 provider**
   registry 注册真实 adapter 时直接 TypeError。已修复，并加 `LlmRuntime` + 真实 adapter 集成测试。
5. **`AdapterRegistrationHandle.replace([])` 被拒绝**
   与 DSH 的“空 replace 合法、dispose 前可保持零 route”不一致。已加 `allow_empty`，并补测试。
6. **retry wait 中取消后仍可能 schedule fallback**
   `FallbackExecutor` 在 `RetryExecutor` 返回后没有再次检查取消。已加 `cancel.cancelled` 检查，并补测试。
7. **`AssistantStreamRecord` 没有 serializer**
   V1-04 无法持久化 compact stream。已增加 `assistant_stream_record_to_record/from_record` 与 round-trip 测试。
8. **空 `api_key` 没有 fail-closed**
   adapter 会带着无认证请求发出。已加 `MISSING_CREDENTIAL` 检查与测试。
9. **consumer 提前关闭时内层 iterator 未关闭**
   retry/fallback 生成器被关闭时，底层 attempt/HTTP iterator 可能残留。已在 `_consume`、`FallbackExecutor` 的 `finally` 中关闭。
10. **SSE BOM / 空 delta / 边界**
    补了 UTF-8 BOM、空 delta、bad tool args、content filter、incomplete max-tokens、failed event 等测试。

### 12.2 独立审查发现与修复（2026-12-11）

独立审查返回 6 个阻塞项，全部修复并补测试：

1. **Chat content_filter 丢失 usage**
   `_settle` 先调用 `_finish_reason` 抛 `CONTENT_REFUSED`，后发 usage。已改为 content_filter 时先 yield `UsageChunk` 再抛错；测试覆盖。
2. **空 tool-call name 崩溃**
   `ToolCallBlock` 拒绝空 name，但 DSH assembler 允许 `name: ''`；max-tokens 裁剪前先装配所有 block，截断 tool call 会崩。已允许空 name 以便 max-tokens 裁剪；正常 finish 的 adapter 仍以 `MALFORMED_RESPONSE` 拒绝空 name，避免进入 tool runtime。补 max-tokens 截断和空 name 测试。
3. **connect 阶段取消不可中断**
   `urlopen` 阻塞在 connect/响应头等待，cancel callback 尚未注册。已把 connect 放入 worker thread，主线程每 50ms 检查 cancel；取消时立即 ABORTED，worker 返回后关闭响应；补本地慢 header server 测试。
4. **缺少 totalTokens 合成**
   provider 未给 total 时返回 None。已按 `prompt_total + output`（含 cache write）合成；补测试。
5. **fallback 在 id-only tool-call delta 后仍可切换**
   `_chunk_has_content` 只在 delta 有参数/name 时算内容。已改为任何 `ToolCallDelta` 都算内容；补测试。
6. **Chat cache-write 重复计数**
   `cache_creation_input_tokens` 被读入 cache_write，但未从 prompt_total 扣除，导致 input/cache 不 disjoint。已按契约从 Chat 归一化中移除该字段；补测试。
7. **prepare/factory 失败绕过 attempt framing**
   `attempt_factory` 在 `RetryExecutor`/`FallbackExecutor` 中未被捕获；`prepare_call` 抛 `NO_ADAPTER` 时整个 plan 直接失败，allow-list 的 fallback 永远不可达。已让 executor 捕获 factory 异常，合成 `AttemptStart` + 空 stream 的 `AttemptEnd(failure|aborted)`，再交给 retry/fallback policy；补 `NO_ADAPTER` primary 与 retry factory-failure 测试。

非阻塞项同时修复：

- Session usage 校验不再强制 total 与 input/output 一致（只校验形状和 reasoning 子集）；
- Responses 未支持的 incomplete reason 改为 `INVALID_RESPONSE`；
- Retry consumer 异常不再被当作 adapter failure 触发 retry；
- retry 在 failure 后、schedule 前再检查 cancel，避免取消竞态仍写 retry 状态；
- Chat usage 在 tool 参数校验前 yield，invalid tool args 不再丢 usage；
- SSE 按收到的字节 pulse，CRLF 跨 chunk 不再拆成两个事件；
- `ToolCallDelta` 允许空 name，和 DSH 形状一致；
- `PreparedLlmCall` dispatch 加锁；
- `_for_adapter` 读取 registry 加锁；
- SSE BOM 分片、event type mismatch 补处理；
- IdleWatchdog 改为 deadline 检查，避免 pulse 丢失；
- Chat `include_usage` 改为配置项；
- 文档记录 connect worker 可能短时残留到 request_timeout；
- 修正文档中“retry wait 取消会 yield AttemptEnd(aborted)”的不准确描述。

### 12.3 审查 checklist

- [x] `StreamChunk` 字段名/位置与 DSH 对齐（`blockType`、`argumentsDelta`、`replayState`）。
- [x] usage 在 finish 前；finish 后 runtime 不再 yield。
- [x] max-tokens 同时裁剪 block 与 replay metadata。
- [x] interrupted prefix 不含 tool-call。
- [x] adapter throw 归一化；非 Error -> UNKNOWN；consumer 错误不被吞。
- [x] `prepare_call` 只能 dispatch 一次；config 漂移 -> INVALID_PREPARED_CALL。
- [x] registry dispose/replace 原子性；重复 provider 拒绝。
- [x] retry callback 顺序；取消时无 `retry-started`；`maxRetries` 语义。
- [x] fallback 只在首内容前；取消/内容后不切换。
- [x] cancel 真正关闭 socket；idle timeout 分类 TIMEOUT。
- [x] usage cache 减法与 total 一致性。
- [x] reasoning/source/usage schema 扩展不破坏 V1-01。
- [x] 02a 能在不改 runtime 的情况下注册 fake Messages-like adapter。
- [x] 02a 的公共类型已覆盖 thinking/tool_use/usage/replay seam。
- [x] core 不 import 旧模块；未改 server/API/前端。
- [x] 无临时 dict/thread 冒充 registry 或 retry 状态。
- [x] 全量测试、ruff、wiki 审计通过。

### 12.4 结论

自审 + 独立审查发现的阻塞项均已修复并补测试；V1-02a 子集 107 passed，全量后端 508 passed，ruff clean，wiki 证据审计 0/0/0/0。V1-02a 标记完成。

审查发现必须写入本文件与 `docs/开发404.md`；有阻塞问题必须修复并补测试，不能带入 V1-02b / V1-03。
