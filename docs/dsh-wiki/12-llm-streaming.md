# 12 · 模型请求、流式协议与重试

> 本页回答：DSH 如何把一次 agent step 变成一个 `GenerateOptions` 请求，adapter 如何产出 `StreamChunk`，assembler 如何还原 message/usage/finish，失败如何变成可重试事件，以及取消如何留下可恢复的中断记录。
>
> 范围：`packages/llm/llm`、`llm-retry`、`llm-deepseek` 的请求/流式/错误路径，以及 `agent-loop` 对流的消费。不展开 provider 的具体 HTTP 序列化细节。
>
> 依赖页面：[05-agent-loop](05-agent-loop.md)、[03-session](03-session.md)、[06-tools](06-tools.md)。

## 1. 结论摘要

| # | 结论 | 证据 |
|---|---|---|
| 1 | `GenerateOptions` 是完整请求 envelope；loop 构造的请求带进程内标记并 deep-freeze，`llm/stream` listener 只能读、不能改写。 | `packages/llm/llm/src/index.ts:66-78` |
| 2 | `PreparedLlmCall` 把 config、model metadata、retry policy 和 adapter dispatch 绑定到一次注册代际，且只能 dispatch 一次。 | `packages/llm/llm/src/index.ts:994-1012` |
| 3 | `StreamChunk` 是封闭 union；adapter 必须先发 `usage`、再发 terminal `finish`，`finish` 之后不得再有 chunk。 | `packages/llm/llm/src/types.ts:488-508` |
| 4 | `LlmRuntime` 的 final adapter boundary 只把 adapter 的 dispatch/iteration 失败归一化为 terminal `error`/`aborted` finish；middleware 和 consumer 失败仍然抛出。 | `packages/llm/llm/src/index.ts:1058-1061` |
| 5 | `BlockAssembler` 是唯一装配算法；`max-tokens` 会同时丢弃 tool call 和对应的 replay metadata 条目。 | `packages/llm/llm/src/assembler.ts:130-149` |
| 6 | `TokenUsage` 的计数是 disjoint 的；DeepSeek adapter 把 cache 读写单独累加，并在 `message_stop` 时合成 `totalTokens`。 | `packages/llm/llm/src/types.ts:174-196` |
| 7 | retry policy 在 provider route 注册时解析并冻结；默认 normal 模式是 5 次、500ms 起、10s 上限、10% jitter、6 个可重试 code。 | `packages/llm/llm/src/retry-policy.ts:15-26` |
| 8 | agent loop 在每次失败后提交 `assistant/attempt`，再走 `agent/request-error`；只有返回 `{kind:'retry'}` 才重试，否则抛 `LlmError`。 | `packages/core/agent-loop/src/agent.ts:523-545` |
| 9 | `llm-retry` 在等待前写 durable `llm/retry`，等待成功后再写 `llm/retry-started`；abort 会让等待返回 false，不产生 retry。 | `packages/llm/llm-retry/src/index.ts:180-188` |
| 10 | 不存在跨 provider 的自动 failover；step 准备后 provider/model 被固定，恢复只能在同一 route 上重试或先修复 durable surface。 | `packages/core/agent-loop/src/agent.ts:617-621` |
| 11 | 取消中断的流会提交 `assistant/message`（`interrupted:true`，仅可见 text/reasoning 前缀）或 `assistant/attempt`（没有可见内容）。 | `packages/core/agent-loop/src/agent.ts:484-507` |
| 12 | 进程内 live frame 与 durable compact stream 共用同一批 chunk；durable stream 保留 delta 边界、usage、finish 和 replay 状态。 | `packages/core/agent-loop/src/assistant-stream.ts:60-72` |

## 2. 模型请求

### 2.1 `GenerateOptions`

一次请求包含 provider/model、reasoning effort、完整 messages、可选 system、tools、toolHistory、sampling controls、signal、sessionId、purpose。loop 构造的请求会把历史消息、system prompt、工具声明都展开成 provider 将要看到的样子。

**Evidence** `packages/llm/llm/src/types.ts:564-577`

```ts
export interface GenerateOptions<Purpose extends string = LlmRequestPurpose> {
  /** Registered provider route selecting the adapter instance. */
  provider: string
  model: string
  /** Adapter-owned reasoning effort selected for this exact model. */
  reasoningEffort?: ReasoningEffortId
  /**
   * Ordered conversation messages, exactly as the provider sees them. A
   * loop-built request passes the derived history (dsh-agent-loop), whose
   * leading system-role message carries the system prompt; a hand-built
   * one-shot may include identity-free user inputs.
   */
  messages: RequestMessage[]
```

**Evidence** `packages/llm/llm/src/types.ts:581-586`

```ts
  system?: string
  /** Tool schemas (adapters map to the provider's `tools` field). */
  tools?: ToolSchema[]
  /** Session-folded tool history used for route projection; omission sends complete declarations without tool updates. */
  toolHistory?: ToolHistory
  temperature?: number
```

**Evidence** `packages/llm/llm/src/types.ts:594-606`

```ts
  signal?: AbortSignal
  /**
   * Session identity stamped by the loop for request routing. Replay uses it
   * to separate cursors; adapters may map it to model-hidden transport metadata.
   */
  sessionId?: Branded<'SessionId'>
  /**
   * Provider-neutral classification for an auxiliary model call. Adapters may
   * map the purpose to model-hidden transport metadata. Ordinary conversation
   * requests leave it unset.
   */
  purpose?: Purpose
}
```

工具调用在请求侧仍是原始 JSON 字符串：

**Evidence** `packages/llm/llm/src/types.ts:111-119`

```ts
/** A tool invocation requested by the model. */
export interface ToolCallBlock {
  type: 'tool-call'
  /** Provider-issued call id; correlates with the matching tool result. */
  id: ToolCallId
  name: string
  /** Raw JSON string as produced by the model. */
  arguments: string
}
```

【判断】这保证 provider adapter 不需要理解工具参数 schema；参数解析、校验和错误呈现都属于 tool runtime（见 [06-tools](06-tools.md)）。

### 2.2 请求冻结与 `llm/stream` 中间件

loop 构造的请求不是普通可变对象：它带 process-local identity，并在进入 `llm/stream` 时已经 deep-frozen。listener 可以读请求、调用 `next()` 或直接 yield 自己的 chunk，但不能修改请求内容。

**Evidence** `packages/llm/llm/src/index.ts:66-78`

```ts
  interface Events {
    /**
     * Waterfall around every streaming model call (retry, replay, routing).
     * Bound to the {@link LlmRuntime}; call `next()` to reach the resolved
     * adapter's stream, or yield your own chunks to short-circuit.
     * @param options - the full request. A LOOP-built request carries the
     *   process-local {@link markAgentLoopRequest} identity and arrives deep-frozen
     *   (mutation throws): its content is a pure function of the session log (the
     *   reconstructability Agent Note), so listeners read it, never rewrite it.
     *   Hand-built calls do not carry that marker; callers own their request
     *   inputs and must keep them unchanged until the stream settles.
     * @mode waterfall
     */
    'llm/stream'(this: LlmRuntime, options: GenerateOptions, next: () => AsyncIterable<StreamChunk>): AsyncIterable<StreamChunk>
```

`markAgentLoopRequest` / `isAgentLoopRequest` 用 `WeakSet` 记录请求对象身份，不改变对象本身：

**Evidence** `packages/llm/llm/src/call-config.ts:78-95`

```ts
/**
 * Mark one exact request object as assembled by dsh-agent-loop.
 * @param request - loop-owned request envelope before LLM dispatch.
 * @returns the same request object marked as created by the process-local agent loop.
 */
export function markAgentLoopRequest<T extends GenerateOptions>(request: T): T {
  AGENT_LOOP_REQUESTS.add(request)
  return request
}

/**
 * Test whether the exact request object was assembled by dsh-agent-loop.
 * @param request - request envelope observed at the LLM waterfall.
 * @returns whether {@link markAgentLoopRequest} recorded this object.
 */
export function isAgentLoopRequest(request: GenerateOptions): boolean {
  return AGENT_LOOP_REQUESTS.has(request)
}
```

【判断】“请求是 session log 的纯函数”是 harness 重建能力的基础：如果 middleware 能改请求，重放就无法保证与原始调用一致。因此 DSH 选择“只读 + 可短路”，而不是“可改写”。

### 2.3 `prepareCall` 与一次 dispatch

`prepareCall(config, signal, configure?)` 在同一个 adapter 注册代际内解析 model metadata、adapter defaults、reasoning effort、retry policy，并返回一个 `PreparedLlmCall`。`configure` 可以在默认值和校验之前选择具体 controls，但不能改变 provider/model 路由。

**Evidence** `packages/llm/llm/src/index.ts:955-971`

```ts
  async prepareCall(
    config: LlmCallConfig,
    signal?: AbortSignal,
    configure?: ConfigureCall,
  ): Promise<PreparedLlmCall> {
    signal?.throwIfAborted()
    const { provider, model, ...controls } = config
    const registration = this.registration(provider)
    const adapterCall = await registration.adapter.prepareCall(provider, model, signal)
    signal?.throwIfAborted()
    const modelInfo = this.normalizeModelInfo(registration, model, adapterCall.model)
    const proposed = configure === undefined
      ? config
      : { ...configure(deepFreeze(structuredClone(controls)), deepFreeze(modelInfo)), provider, model }
    signal?.throwIfAborted()
```

**Evidence** `packages/llm/llm/src/index.ts:150-164`

```ts
export interface PreparedLlmCall {
  /** Detached, deep-frozen config with any adapter-owned default materialized. */
  readonly config: LlmCallConfig
  /** Immutable retry policy captured with the adapter registration. */
  readonly retryPolicy: ResolvedRetryPolicy
  /** Detached context metadata resolved with the registration-bound call. */
  readonly context?: LlmModelContext
  /** Exact model modalities captured with the adapter dispatch generation. */
  readonly inputModalities?: readonly ModelModality[]
  /** Exact model system prompt update mode captured with the adapter dispatch generation. */
  readonly systemPromptUpdate?: SystemPromptUpdate
  /** Exact model tool update mode captured with the adapter dispatch generation. */
  readonly toolUpdate?: ToolUpdate
  /** Config fields materialized by the captured adapter rather than proposed by the caller. */
  readonly adapterDefaults: LlmCallConfigAdapterDefaults
```

`stream()` 只能调用一次；调用前会用 `callConfigEquals` 检查请求 controls 是否仍等于 prepared config，不等则 `INVALID_PREPARED_CALL`。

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
        return this.streamWithRegistration(options, {
          registration,
          config: resolvedConfig,
          modelInfo,
          dispatch: options => adapterCall.stream(options),
        })
```

**Evidence** `packages/llm/llm/src/call-config.ts:66-76`

```ts
export function callConfigEquals(a: LlmCallConfig, b: LlmCallConfig): boolean {
  if (
    a.provider !== b.provider
    || a.model !== b.model
    || a.reasoningEffort !== b.reasoningEffort
    || a.temperature !== b.temperature
    || a.maxTokens !== b.maxTokens
  ) return false
  if (a.stop === undefined || b.stop === undefined) return a.stop === b.stop
  return a.stop.length === b.stop.length && a.stop.every((s, i) => s === b.stop?.[i])
}
```

如果 step 的 route 没有注册 adapter，但 middleware 可能自行产出 stream，`prepareRequest` 会容忍 `NO_ADAPTER` 并继续用未 prepared 的 config；最终 dispatch 仍要求 adapter。

**Evidence** `packages/core/agent-loop/src/agent.ts:625-634`

```ts
      preparedCall = await this.loopCtx.llm.prepareCall(proposedConfig, signal)
      config = preparedCall.config
    } catch (error: unknown) {
      // Middleware may serve an unregistered route; terminal dispatch still requires an adapter.
      if (!(error instanceof LlmError) || error.code !== 'NO_ADAPTER') throw error
      config = proposedConfig
    }
```

### 2.4 请求投影：文件与图片

在 adapter dispatch 之前，`adapterStream()` 会做两类与 provider 能力相关的投影：`file` block 永远转成 handle text，不支持 image 的 route 会把 image 投影成 placeholder text。

**Evidence** `packages/llm/llm/src/index.ts:1095-1104`

```ts
      // Files are never dispatched natively: every route receives handle text.
      let projectedMessages: readonly RequestMessage[] = resolvedOptions.messages
      if (projectedMessages.some(message => contentHasFile(message.content))) {
        projectedMessages = projectFilesToText(projectedMessages, ref => this.fileReadPath(ref))
      }
      if (modelInfo.inputModalities !== undefined
        && !modelInfo.inputModalities.includes('image')
        && projectedMessages.some(message => contentHasImage(message.content))) {
        projectedMessages = projectImagesForTextModel(projectedMessages)
      }
```

`projectToolUpdates()` 再按 route 的 `toolUpdate` 能力决定是否把 `tool-addition` / `tool-removal` 投影进 messages。投影后的 options 只在本地替换，不改变原始 frozen request。

**Evidence** `packages/llm/llm/src/index.ts:1105-1116`

```ts
      // Tool changes are logged on every route; the route's declared mode selects what it receives.
      const projectedTools = projectToolUpdates(projectedMessages, resolvedOptions.tools, modelInfo.toolUpdate, resolvedOptions.toolHistory)
      projectedMessages = projectedTools.messages
      let projectedOptions = resolvedOptions
      if (projectedMessages !== resolvedOptions.messages || projectedTools.tools !== resolvedOptions.tools) {
        projectedOptions = {
          ...resolvedOptions,
          messages: projectedMessages as RequestMessage[],
          ...projectedTools.tools === undefined ? {} : { tools: projectedTools.tools as ToolSchema[] },
        }
        if (Object.isFrozen(resolvedOptions)) deepFreeze(projectedOptions)
      }
      const stream = dispatch(this.forAdapter(projectedOptions, adapter))
```

## 3. 流式协议

### 3.1 `StreamChunk`

`StreamChunk` 是封闭 union：`block-start`、`text-delta`、`reasoning-delta`、`tool-call-delta`、`block-end`、`usage`、`finish`。`index` 关联同一 block 的 delta；`block-end` 携带完整 block，消费者不必自行拼装。

**Evidence** `packages/llm/llm/src/types.ts:488-508`

```ts
/**
 * Raw streaming protocol emitted by adapters.
 * Block indexes correlate interleaved deltas, and `block-end` carries the
 * assembled block. Adapters emit usage before the terminal finish and nothing
 * afterward; tool arguments remain raw JSON strings. An adapter implementation
 * may throw, but `LlmRuntime.stream()` normalizes that failure to a terminal
 * `error` or `aborted` finish before exposing it to consumers.
 */
export type StreamChunk =
  | { type: 'block-start'; index: number; blockType: ContentBlockType }
  | { type: 'text-delta'; index: number; text: string }
  | { type: 'reasoning-delta'; index: number; text: string }
  | { type: 'tool-call-delta'; index: number; id: ToolCallId; name?: string; argumentsDelta: string }
  | { type: 'block-end'; index: number; block: ContentBlock }
  | { type: 'usage'; usage: TokenUsage }
  | {
    type: 'finish'
    reason: FinishReason
    /** Replay metadata for a successful response; see {@link ReplayEnvelope}. */
    replayState?: ReplayEnvelope
  }
```

`FinishReason` 同样是 merge-extensible map；当前内置 `stop`、`tool-calls`、`max-tokens`、`aborted`、`error`。`aborted` 和 `error` 都携带 `LlmFailure`。

**Evidence** `packages/llm/llm/src/types.ts:159-172`

```ts
export interface FinishReasonMap {
  'stop': { kind: 'stop' }
  'tool-calls': { kind: 'tool-calls' }
  'max-tokens': { kind: 'max-tokens' }
  'aborted': { kind: 'aborted'; failure: LlmFailure }
  'error': { kind: 'error'; failure: LlmFailure }
}

/** Any known finish reason, derived from `FinishReasonMap`; switch on `kind` and fall through unknowns (merge-extensible). */
export type FinishReason = FinishReasonMap[keyof FinishReasonMap]
```

`ReplayEnvelope` 是 adapter-private 的 lossless JSON：`response` 是响应级 metadata，`blocks` 是逐 block metadata，并且必须与 emitted block 数量对齐。

**Evidence** `packages/llm/llm/src/types.ts:467-486`

```ts
/**
 * Adapter-private lossless-JSON state for replaying a successful response,
 * carried by a terminal `finish` chunk and stored on the assembled assistant
 * message's model source. Both halves stay opaque to the harness; only the
 * split is shared vocabulary, so assembly can keep stored metadata aligned
 * with stored content without reading either half.
 */
export interface ReplayEnvelope {
  /** Response-level adapter-private metadata (ids, native stop reason). */
  response: unknown
  /**
   * Per-block adapter-private metadata, one entry per emitted block in
   * first-seen stream order. When assembly drops a block it drops the entry at
   * the same position; entries whose length does not match the emitted block
   * count discard the whole envelope. An adapter whose metadata is independent
   * of block structure omits this field and the envelope passes through
   * assembly unchanged.
   */
  blocks?: readonly unknown[]
}
```

### 3.2 装配：`BlockAssembler`

assembler 容忍 delta-only 协议，也容忍没有 `block-start` 的 stream。已由 `block-end` 关闭的 index 会忽略后续 delta，避免 malformed adapter 继续增长内存或破坏已完成的 block。

**Evidence** `packages/llm/llm/src/assembler.ts:62-76`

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
        if (partial.block) return // closed by block-end; ignore stragglers
        partial.toolCallId = chunk.id
        if (chunk.name) partial.toolCallName = chunk.name
        partial.toolCallArguments += chunk.argumentsDelta
        return
      }
```

`usage` 和 `finish` 都是“后到覆盖先到”：最后一个 `usage` 生效，`finish` 记录 reason 和 replay state。没有任何 `finish` 时默认 `{kind:'stop'}`。

**Evidence** `packages/llm/llm/src/assembler.ts:85-93`

```ts
      case 'usage': {
        this._usage = chunk.usage
        return
      }
      case 'finish': {
        this._finish = chunk.reason
        this._replayState = chunk.replayState
        return
      }
```

**Evidence** `packages/llm/llm/src/assembler.ts:186-189`

```ts
  get finish(): FinishReason {
    return this._finish ?? { kind: 'stop' }
  }
```

`max-tokens` 是最重要的装配规则：截断的 tool call 不可安全执行，所以一次性 keep/drop 决策同时删除 tool-call block 和 replay envelope 中对应位置的条目，保证 `blocks()` 与 `replayState` 不矛盾。

**Evidence** `packages/llm/llm/src/assembler.ts:130-149`

```ts
  /**
   * The one shared keep/drop decision over all seen blocks: max-token
   * truncation drops tool calls that cannot be executed safely. Emitted blocks
   * and replay metadata both derive from this result, so they cannot disagree.
   */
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

### 3.3 adapter failure 归一化

`LlmRuntime` 在 final adapter boundary 把 adapter 选择、dispatch、iterator 构造和 iteration 的失败转换成 terminal `error`/`aborted` finish；middleware 和下游 consumer 的失败仍然是 thrown error。

**Evidence** `packages/llm/llm/src/index.ts:1058-1061`

```ts
  /**
   * Final adapter boundary. Adapter selection, dispatch, iterator construction,
   * and iteration failures become one terminal failure chunk. Middleware and
   * downstream consumer failures remain thrown plugin or consumer errors.
   */
```

**Evidence** `packages/llm/llm/src/index.ts:1182-1191`

```ts
/** Convert one adapter throw into the stream protocol's terminal outcome. */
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

`normalizeLlmFailure` 对非 Error 的 thrown value 也生成 `UNKNOWN`；对跨包 Error，只有当自带的 `failure` 与 `error.code` 一致时才信任其结构化 facts，避免 SDK accessor 或伪造对象污染 taxonomy。

**Evidence** `packages/llm/llm/src/adapter-failure.ts:17-29`

```ts
export function normalizeLlmFailure(value: unknown): LlmFailure {
  const error = value instanceof Error
    ? value
    : new HarnessError(thrownMessage(value), 'UNKNOWN' satisfies BuiltinLlmFailureCode, { cause: value })
  // Cross-package copies preserve own data but not class identity. Trust the
  // carried facts only when both own properties agree after validation.
  const carried = ownFailureSnapshot(error)
  if (carried !== undefined && carried.code === ownErrorCode(error)) return carried
  return Object.freeze({
    message: errorMessage(error),
    code: harnessErrorCode(error),
  })
}
```

如果 consumer 提前停止迭代，runtime 的 `finally` 会调用 `iterator.return()`，关闭 provider 侧请求。这是“consumer 失败不伪装成模型 finish”的另一面。

**Evidence** `packages/llm/llm/src/index.ts:1146-1151`

```ts
    } finally {
      if (!completed) {
        const close = iterator.return?.bind(iterator)
        if (close) await close()
      }
    }
```

### 3.4 live frame 与 durable compact stream

AgentLoop 每收到一个 chunk 就同时：

1. 交给 `AssistantStreamAccumulator` 做 compact 记录；
2. 交给 `BlockAssembler` 装配；
3. 发出 process-local `agent/assistant-stream` 的 `chunk` frame。

**Evidence** `packages/core/agent-loop/src/assistant-stream.ts:60-72`

```ts
  /** Snapshot one chunk once, then feed durable compaction, assembly, and live publication. */
  push(chunk: StreamChunk): void {
    const timed = this.accumulator.push({ time: Date.now(), chunk })
    this.assembler.push(timed.chunk)
    this.emit({
      type: 'chunk',
      attemptId: this.attemptId,
      revision: this.nextRevision(),
      index: this.index++,
      time: timed.time,
      chunk: timed.chunk,
    })
  }
```

`AssistantStreamFrame` 只有 `start` / `chunk` / `end` 三种。`end` 的 `outcome` 要么是已经持久化的 `committed`（带 eventType 和 seq），要么是 `abandoned`；因此 UI 看到的终止一定发生在 durable append 之后。

**Evidence** `packages/core/agent/src/runtime-types.ts:154-173`

```ts
/** One process-local live assistant streaming publication. */
export type AssistantStreamFrame =
  | {
    readonly type: 'start'
    readonly attemptId: LlmAttemptId
    /** Monotone within one attached Agent lifecycle; replacement restarts at 1. */
    readonly revision: number
    readonly turn: number
    readonly step: number
  }
  | {
    readonly type: 'chunk'
    readonly attemptId: LlmAttemptId
    readonly revision: number
    /** Dense zero-based position within the attempt. */
    readonly index: number
    /** Safe-integer timestamp reused by the durable embedded stream. */
    readonly time: number
    readonly chunk: StreamChunk
  }
```

**Evidence** `packages/core/agent/src/runtime-types.ts:174-188`

```ts
  | {
    readonly type: 'end'
    readonly attemptId: LlmAttemptId
    readonly revision: number
    /** Number of chunk frames emitted by this attempt. */
    readonly index: number
    /** Durable settlement committed before this notification, or live abandonment without one. */
    readonly outcome:
      | {
        readonly kind: 'committed'
        readonly eventType: 'assistant/message' | 'assistant/attempt'
        readonly seq: SessionSeq
      }
      | { readonly kind: 'abandoned' }
  }
```

durable compact stream 对连续 delta 做 run-length packing：同一 index 的 text/reasoning delta 合成 `text-chunks`/`reasoning-chunks`，保留 `time0` 和逐成员 `dt`；tool-call delta 只有在 id、index、name 都相同且时间连续时才合并。这样既不合并 token 边界，也不重复事件 envelope。

**Evidence** `packages/llm/llm/src/assistant-stream.ts:107-126`

```ts
  push(value: TimedStreamChunk): TimedStreamChunk {
    const time = safeTime(value.time)
    const chunk = snapshotChunk(value.chunk)
    const timed = deepFreeze({ time, chunk })
    const previous = this.records.at(-1)
    switch (chunk.type) {
      case 'text-delta':
      case 'reasoning-delta': {
        safeIndex(chunk.index, chunk.type)
        if (typeof chunk.text !== 'string') throw new TypeError(`${chunk.type} text must be a string`)
        const type = chunk.type === 'text-delta' ? 'text-chunks' : 'reasoning-chunks'
        const gap = previous !== undefined && previous.type === type ? safeGap(previous.lastTime, time) : undefined
        if (previous !== undefined && previous.type === type && previous.index === chunk.index && gap !== undefined) {
          previous.dt.push(gap)
          previous.texts.push(chunk.text)
          previous.lastTime = time
        } else {
          this.records.push({ type, time0: time, index: chunk.index, dt: [], texts: [chunk.text], lastTime: time })
        }
        return timed
      }
```

`settle()` 先执行同步 durable append，成功后才发出 `end` frame；如果 append 失败，就 `abandon()` 并重新抛出。这保证 live UI 不会看到“已提交”的假象。

**Evidence** `packages/core/agent-loop/src/assistant-stream.ts:79-98`

```ts
  settle(
    eventType: 'assistant/message' | 'assistant/attempt',
    append: () => SessionSeq,
  ): void {
    let seq: SessionSeq
    try {
      seq = append()
    } catch (error: unknown) {
      this.abandon()
      throw error
    }
    this.terminal = true
    this.emit({
      type: 'end',
      attemptId: this.attemptId,
      revision: this.nextRevision(),
      index: this.index,
      outcome: { kind: 'committed', eventType, seq },
    })
  }
```

## 4. Token usage

### 4.1 disjoint 计数

`TokenUsage` 的 `inputTokens` 是“未缓存输入”，cache read/write 单独计；billed input 是三者之和。`totalTokens` 是完整的 prompt+output 总量，provider 给就保留，否则由权威的聚合计数合成；`reasoningTokens` 只是信息，不应再次加到 total。

**Evidence** `packages/llm/llm/src/types.ts:174-183`

```ts
/**
 * Token accounting for one model call (cache fields are optional).
 *
 * Counts are DISJOINT: `inputTokens` is uncached input only; cached input is
 * reported separately as `cacheReadTokens`/`cacheWriteTokens` (billed input =
 * sum of the three). Adapters whose providers fold cache hits into a total
 * prompt count (DeepSeek's `prompt_tokens`) subtract them out.
 */
export interface TokenUsage {
  inputTokens: number
  outputTokens: number
```

**Evidence** `packages/llm/llm/src/types.ts:184-196`

```ts
  /**
   * Exact full-call total including aggregate prompt and output tokens.
   *
   * Adapters preserve a provider total or derive it from authoritative
   * aggregate prompt/output counters; they omit it when unavailable or
   * inconsistent.
   */
  totalTokens?: number
  cacheReadTokens?: number
  cacheWriteTokens?: number
  reasoningTokens?: number
}
```

### 4.2 DeepSeek 的 usage 翻译

DeepSeek Messages 的 usage 字段是累计式的：`message_start` 和 `message_delta` 都可能带 `usage`，adapter 逐字段覆盖。`input_tokens`、`output_tokens`、`cache_read_input_tokens`、`cache_creation_input_tokens` 分别映射到 DSH 的四个计数。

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

`message_stop` 时先合成 `totalTokens`，再按情况 yield `usage` 和 `finish`。如果 provider 返回 `refusal`，adapter 会先 yield 已消耗的 usage，再抛 `CONTENT_REFUSED`；拒绝的 token 仍然计费。

**Evidence** `packages/llm/llm-deepseek/src/translate.ts:172-188`

```ts
    } else {
      usage.totalTokens = usage.inputTokens + usage.outputTokens + (usage.cacheReadTokens ?? 0) + (usage.cacheWriteTokens ?? 0)
      if (refused !== undefined) {
        // Tokens consumed before a refusal are billed, so report them before failing.
        yield { type: 'usage', usage }
        throw refused
      }
      if (reason === undefined || [...blocks.values()].some(block => !block.closed)) return malformed('message_stop without settled blocks and stop reason')
      if (blocks.size === 0 && reason.kind === 'stop') throw new LlmError('DeepSeek Messages returned no content', 'EMPTY_RESPONSE')
      // Truncated tool JSON is retained in the stream, then pruned by the shared assembler.
      if (reason.kind !== 'max-tokens') {
        for (const { content } of blocks.values()) {
          if (content.type === 'tool-call') checkToolArguments(content)
        }
      }
      yield { type: 'usage', usage }
      yield { type: 'finish', reason, replayState: replayState(model, [...blocks.values()].map(block => block.replay)) }
      return
    }
```

【判断】usage 只在 `message_stop` 后发，符合 adapter 契约的“usage before finish, nothing after finish”。`EMPTY_RESPONSE` 和 `INVALID_TOOL_ARGUMENTS` 都是默认可重试 code，因此这两类失败会被 `llm-retry` 自动再采样。

### 4.3 usage 的持久化位置

usage 不单独占一条 session event，而是随 `assistant/message` 一起提交；失败的 attempt 没有 usage 字段（它没有完成）。中断的 message 可以带 usage，因为 provider 已报告已消耗的 token。

**Evidence** `packages/core/session/src/types.ts:333-347`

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
  /**
   * One model attempt that committed no surface message. The embedded stream
   * preserves a failed, retried, cancelled, or stream-error attempt that
   * reached settlement without fabricating model-visible history.
   */
  'assistant/attempt': { turn: number; step: number; stream: AssistantStreamRecord[] }
```

## 5. 重试与恢复

### 5.1 retry policy 在注册时冻结

retry policy 不是请求时临时决定，而是 provider route 注册时通过 `adapter.providerRetryPolicy(provider)` 解析并冻结在 `AdapterRegistration` 上。`PreparedLlmCall.retryPolicy` 捕获的是同一个值。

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

默认 normal 策略是 5 次 retry、500ms 初始 delay、10s 上限、0.1 jitter；默认可重试 code 只有 `EMPTY_RESPONSE`、`INVALID_TOOL_ARGUMENTS`、`RATE_LIMIT`、`SERVER`、`TIMEOUT`、`TRANSPORT`。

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

【判断】`LLM_FAILURE_CODES` 中标记 `retryChoice` 的 code 不等于默认重试。比如 `MALFORMED_RESPONSE`、`STREAM_CLOSED`、`QUOTA` 可以作为 policy 选择，但不在默认集合里。

**Evidence** `packages/llm/llm/src/error.ts:76-83`

```ts
/** A failure code from {@link LLM_FAILURE_CODES}, or an unclassified provider HTTP status. */
export type BuiltinLlmFailureCode = keyof typeof LLM_FAILURE_CODES | `HTTP_${number}`

/** The {@link LLM_FAILURE_CODES} entries marked as retry-policy choices, in definition order. */
export const RETRY_CODE_CHOICES: readonly BuiltinLlmFailureCode[] = Object.freeze(
  (Object.keys(LLM_FAILURE_CODES) as (keyof typeof LLM_FAILURE_CODES)[])
    .filter(code => 'retryChoice' in LLM_FAILURE_CODES[code]),
)
```

### 5.2 agent loop 的失败恢复点

每次请求失败（`finish.kind === 'error' | 'aborted'`）时，loop 先把当前 attempt 的 compact stream 作为 `assistant/attempt` 持久化，再调用 `agent/request-error` waterfall。payload 包含 turn/step/provider/failure/retryPolicy/turn signal。

**Evidence** `packages/core/agent-loop/src/agent.ts:523-545`

```ts
        const finish = live.finish
        if (finish.kind === 'error' || finish.kind === 'aborted') {
          live.settle(
            'assistant/attempt',
            () => this.session.append('assistant/attempt', { turn, step, stream: live.stream }).seq,
          )
          const action = await this.dispatch.waterfall(
            'agent/request-error', {
              turn,
              step,
              provider: request.provider,
              failure: finish.failure,
              retryPolicy: preparedCall?.retryPolicy,
              signal,
            },
            () => Promise.resolve<RequestErrorAction>(undefined),
          )
          signal.throwIfAborted()
          if (action?.kind !== 'retry') {
            throw LlmError.fromFailure(finish.failure)
          }
```

`RequestErrorAction` 只有 `{kind:'retry'}` 或 `undefined`；没有“换 provider”“降级到另一个模型”等动作。默认 `undefined` 让失败终止。

**Evidence** `packages/core/agent/src/runtime-types.ts:148-149`

```ts
/** Action returned by a listener that owns model-request recovery. */
export type RequestErrorAction = { kind: 'retry' } | undefined
```

**Evidence** `packages/core/agent/src/runtime-types.ts:375-390`

```ts
    /**
     * Handle one failed model-request attempt before the loop retries or closes
     * its step. A listener returns `{ kind: 'retry' }` without calling `next()`
     * when it owns recovery, or calls `next()` to delegate. The default
     * `undefined` leaves the failure terminal.
     * @param payload.agent - the agent whose request failed.
     * @param payload.turn - the turn containing the failed request.
     * @param payload.step - the step containing the failed request attempt.
     * @param payload.provider - the provider selected for the failed request.
     * @param payload.failure - serializable facts normalized at the final adapter boundary.
     * @param payload.retryPolicy - the policy of the adapter registration that served the failed request.
     * @param payload.signal - the turn abort signal.
     * Scope-filtered dispatch (`@deepseek-ai/dsh-scope`): agent-scoped listeners receive only that agent.
     * @mode waterfall
     */
    'agent/request-error'(this: Scoped<Agent>, payload: { agent: Agent; turn: number; step: number; provider: string; failure: LlmFailure; retryPolicy: ResolvedRetryPolicy | undefined; signal: AbortSignal }, next: () => Promise<RequestErrorAction>): Promise<RequestErrorAction>
```

`while (true)` 的 retry 循环会重新执行 `prepareRequest()`；`firstAttempt` 只用于区分首次输入 admission 与 retry 的 system update 重建。

**Evidence** `packages/core/agent-loop/src/agent.ts:429-432`

```ts
    const { assembly } = decision
    let firstAttempt = true
    while (true) {
      const { config, preparedCall } = await this.prepareRequest(turn, step, decision.selection, signal)
```

### 5.3 `llm-retry`：durable、cancellable、policy-driven

`llm-retry` 插件自身没有配置；retry policy 属于每个 provider。它注册一个 `agent/request-error` listener，并用 session projection 持久化“某个 provider+policyKey 已经重试到第几次”。

**Evidence** `packages/llm/llm-retry/src/index.ts:25-38`

```ts
/** This policy executor has no config; providers own `retryPolicy`. */
export type Config = Readonly<Record<string, never>>

/** Runtime schema for {@link Config}. */
export const Config = z.object({}) as unknown as z<Config>

function validateConfig(config: Config): void {
  const [key] = Object.keys(config)
  if (key === undefined) return
  if (key === 'retryPolicy') {
    throw new Error('llm-retry: retryPolicy belongs under each provider configuration')
  }
  throw new Error(`llm-retry: unknown key "${key}"`)
}
```

**Evidence** `packages/llm/llm-retry/src/index.ts:123-135`

```ts
  const projectionReady = ctx.sessionProjections.register({
    key: 'llmRetry',
    stateVersion: 1,
    stateSchema: llmRetryStateSchema,
    init: () => ({}),
    apply: (state, event) => {
      if (event.type === 'step/start' || event.type === 'turn/end') return {}
      if (event.type !== 'llm/retry') return state
      const key = retryStateKey(event.data.provider, event.data.policyKey)
      const entry = state[key]
      if (entry?.retry === event.data.retry && entry.retryId === event.data.retryId) return state
      return { ...state, [key]: { retry: event.data.retry, retryId: event.data.retryId } }
    },
```

【判断】因为 `llm/retry` 是 durable event、projection 又从事件折叠，重试计数可以跨 host 重启恢复；`step/start` 和 `turn/end` 会清空计数，所以“每 step 最多 N 次”是真正按 step 重置的。

backoff 是 bounded exponential + symmetric jitter；`retry` 从 1 开始，指数上限被 `Math.min(retry - 1, 1024)` 保护，最终 delay 再被 `maxDelayMs` 截断。

**Evidence** `packages/llm/llm-retry/src/index.ts:60-65`

```ts
function localDelay(config: ResolvedRetryPolicy, retry: number, random: () => number): number {
  const exponent = Math.min(retry - 1, 1024)
  const exponential = Math.min(config.initialDelayMs * 2 ** exponent, config.maxDelayMs)
  const jitter = 1 - config.jitterRatio + 2 * config.jitterRatio * random()
  return Math.min(exponential * jitter, config.maxDelayMs)
}
```

normal 模式只处理 `retryableCodes` 里的 failure；`always` 模式先委托 downstream，如果 downstream 返回 retry 就直接采用（不再重复写自己的 retry 事件），否则自己无限重试。若 downstream 抛错，`always` 只记录 warning 并继续自己的重试。

**Evidence** `packages/llm/llm-retry/src/index.ts:195-215`

```ts
    if (policy === undefined) return next()
    const llmRetryProjectionHandle = await projectionReady
    if (signal.aborted || ctx.fiber.uid === null || lifetime.signal.aborted) return
    if (policy.mode === 'always') {
      const fusedSignal = AbortSignal.any([signal, lifetime.signal])
      // The loop and plugin lifetime stay open until delegated recovery settles.
      // An abort then wins before the decision or fallback can mutate later state.
      const downstream = await settleDownstream(next)
      if (fusedSignal.aborted) return
      if (downstream.type === 'error') {
        ctx.logger.warn(
          `llm-retry: provider "${provider}" always policy ignored a downstream recovery failure: %o`,
          downstream.error,
        )
      }
      if (downstream.type === 'decision' && downstream.decision?.kind === 'retry') {
        return downstream.decision
      }
    } else if (!policy.retryableCodes.includes(failure.code)) {
      return next()
    }
```

重试次数与 `providerRetryAfterMs` 的处理：

**Evidence** `packages/llm/llm-retry/src/index.ts:217-238`

```ts
    const policyKey = retryPolicyKey(policy)
    const retryState = llmRetryProjectionHandle.stateOf(agent.session)
    const previous = retryState[retryStateKey(provider, policyKey)]
    const previousRetry = previous?.retry ?? 0
    if (policy.mode === 'normal' && previousRetry >= policy.maxRetries) return next()
    const retry = previousRetry + 1
    const retryId = previous?.retryId ?? brandString<RetryId>(randomUUID())
    let delayMs: number
    if (failure.providerRetryAfterMs !== undefined
      && Number.isFinite(failure.providerRetryAfterMs)
      && failure.providerRetryAfterMs > 0) {
      if (failure.providerRetryAfterMs > policy.maxDelayMs) {
        if (policy.mode === 'normal') return next()
        delayMs = localDelay(policy, retry, random)
      } else {
        delayMs = failure.providerRetryAfterMs
      }
    } else {
      delayMs = localDelay(policy, retry, random)
    }
```

`retryPolicyKey` 包含 policy 的所有有效字段（normal 还包含排序后的 retryableCodes）。改变 policy 会产生新的 key，因此不会复用旧计数。

**Evidence** `packages/llm/llm-retry/src/index.ts:67-78`

```ts
function retryPolicyKey(policy: ResolvedRetryPolicy): string {
  return policy.mode === 'always'
    ? JSON.stringify([policy.mode, policy.initialDelayMs, policy.maxDelayMs, policy.jitterRatio])
    : JSON.stringify([
      policy.mode,
      policy.maxRetries,
      [...policy.retryableCodes].sort(),
      policy.initialDelayMs,
      policy.maxDelayMs,
      policy.jitterRatio,
    ])
}
```

每次 retry 的 scheduling 顺序是：先 append `llm/retry`（durable，包含 delay 和 failure），再 await cancellable delay；delay 成功后才 append `llm/retry-started`，然后返回 `{kind:'retry'}`。所以 host 在等待中崩溃也能从日志看出“曾计划过这次重试”。

**Evidence** `packages/llm/llm-retry/src/index.ts:180-188`

```ts
    agent.session.append('llm/retry', eventData)
    if (!await cancellableDelay(delayMs, fusedSignal)) return
    agent.session.append('llm/retry-started', { retryId, turn, step, retry })
    return { kind: 'retry' }
```

**Evidence** `packages/llm/llm-retry/src/types.ts:15-28`

```ts
/** Durable payload recorded before one provider-routed model-request retry wait. */
export type LlmRetryEventData =
  | {
    retryId: RetryId
    turn: number
    step: number
    provider: string
    mode: 'normal'
    policyKey: string
    retry: number
    maxRetries: number
    delayMs: number
    failure: LlmFailure
  }
```

**Evidence** `packages/llm/llm-retry/src/types.ts:42-48`

```ts
/** Durable transition recorded after one retry delay completes. */
export interface LlmRetryStartedEventData {
  retryId: RetryId
  turn: number
  step: number
  retry: number
}
```

等待本身是可取消的：signal 已 abort 直接返回 false；否则 `setTimeout` 和 abort listener 竞争，abort 时清 timer 并返回 false。

**Evidence** `packages/llm/llm-retry/src/index.ts:84-97`

```ts
function cancellableDelay(delayMs: number, signal: AbortSignal): Promise<boolean> {
  if (signal.aborted) return Promise.resolve(false)
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', onAbort)
      resolve(true)
    }, delayMs)
    function onAbort(): void {
      clearTimeout(timer)
      resolve(false)
    }
    signal.addEventListener('abort', onAbort, { once: true })
  })
}
```

插件 disposal 会 abort 所有 active recovery 并等待它们 settle：

**Evidence** `packages/llm/llm-retry/src/index.ts:248-252`

```ts
  ctx.effect(() => async () => {
    disposeListener()
    lifetime.abort(new Error('llm-retry plugin disposed'))
    await Promise.allSettled([...active])
  }, 'llm-retry: abort and drain active recovery')
```

### 5.4 没有跨 provider failover

DSH 的恢复动作只有 `retry`，没有 `switch-provider`。step 准备阶段捕获 `selection.provider/model` 后，`agent/request` waterfall 提出的任何不同 provider/model 都会被拒绝；换路由必须发生在 step 准备之前（`agent.model.select()`）。

**Evidence** `packages/core/agent-loop/src/agent.ts:617-621`

```ts
    if (proposedConfig.provider !== selection.provider || proposedConfig.model !== selection.model) {
      throw new Error(`agent "${this.id}": agent/request proposed "${proposedConfig.provider}/${proposedConfig.model}" after step preparation fixed "${selection.provider}/${selection.model}"; use agent.model.select() before step preparation`)
    }
```

真正接近“failover”的是 durable surface 修复后的 retry：

- **context overflow**：`compaction-basic` 监听 `CONTEXT_WINDOW_EXCEEDED`，压缩 surface 后返回 retry；有独立的 `maxOverflowRetries` 预算，并要求 `replaceGeneration` 确实推进。
- **image offload**：`compaction-image-offload` 监听 `IMAGE_OFFLOAD_REQUIRED`，记录 image/offload 并直接 retry；它不消耗 retry budget。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:240-250`

```ts
    ctx.on('agent/request-error', async (
      { agent, failure, signal },
      next,
    ) => {
      if (failure.code !== CONTEXT_WINDOW_EXCEEDED_CODE || signal.aborted) return next()
      this.overflowAgents.set(agent.session, agent)
      const target = routedTarget(agent.session)
      if (target === undefined) return next()
      const policy = resolveTargetPolicy(this.config, target)
      const retries = this.overflowRetries.get(agent) ?? 0
      if (retries >= policy.maxOverflowRetries) return next()
```

**Evidence** `packages/compaction/compaction-basic/src/index.ts:278-283`

```ts
      if (signal.aborted
        || agent.session.surface.replaceGeneration <= generation) return next()
      if (result !== null) logResult(result, 'context overflow recovery')
      this.overflowRetries.set(agent, retries + 1)
      return { kind: 'retry' }
```

**Evidence** `packages/compaction/compaction-image-offload/src/index.ts:27-32`

```ts
  ctx.on('agent/request-error', ({ agent, failure, signal }, next): Promise<RequestErrorAction> => {
    if (failure.code !== IMAGE_OFFLOAD_REQUIRED_CODE || failure.offloadImages === undefined || signal.aborted) return next()
    // A durable surface repair, not a provider retry: it spends no retry budget and logs no retry event.
    if (!offloadOldestImages(agent.session, agent.session.surface.nodes, failure.offloadImages)) return next()
    return Promise.resolve<RequestErrorAction>({ kind: 'retry' })
  })
```

还有一个容易误读的“adapter 内部 retry”：DeepSeek 对 stale file-id 的 400 响应最多重发一次请求，但它只 invalidates/reuploads 文件映射，不是 provider-level retry policy，也不会触发 `agent/request-error`。

**Evidence** `packages/llm/llm-deepseek/src/request-files.ts:151-165`

```ts
  /**
   * Invalidate every rejected mapping in one index update; only the first stale-id response permits another request.
   * @param detail - provider error fields used for stale-id classification.
   * @returns whether the caller should serialize and dispatch again.
   */
  async retry(detail: string): Promise<boolean> {
    if (this.used.length === 0 || !providerRejectedFileId(detail)) return false
    await this.files.invalidate(
      staleMappings(this.used, detail).map(file => ({ variantId: file.version.variantId, fileId: file.fileId })),
      this.connection,
    )
    if (this.retried) return false
    this.retried = true
    return true
  }
```

【判断】DSH 把“换 provider”留给 step 之上的模型选择，把“同一 provider 的失败恢复”留给 `llm-retry`，把“durable surface 修复”留给 compaction listener。三层职责分明，避免在流式错误处理里隐式切换计费/缓存/能力边界。

## 6. 取消与中断流

### 6.1 loop 的取消检查

AgentLoop 在 `for await` 的每次迭代前、每次迭代后以及整个 stream 结束后都调用 `signal.throwIfAborted()`。因此取消可以在 chunk 之间生效，而不是只能等 provider 关闭。

**Evidence** `packages/core/agent-loop/src/agent.ts:476-480`

```ts
        for await (const chunk of stream) {
          signal.throwIfAborted()
          live.push(chunk)
        }
        signal.throwIfAborted()
```

如果 `signal` 在 stream 消费期间 abort，`for await` 会抛出 `DOMException`/`AbortError`，进入 catch。此时 loop 根据 `signal.aborted` 决定是否提交 interrupted message。

**Evidence** `packages/core/agent-loop/src/agent.ts:481-507`

```ts
      } catch (error: unknown) {
        if (!started) throw error
        try {
          if (signal.aborted) {
            const content = live.interruptedBlocks()
            if (content.length > 0) {
              live.settle('assistant/message', () => this.session.append('assistant/message', {
                turn,
                step,
                message: createAssistantMessage({
                  content,
                  source: {
                    provider: request.provider,
                    model: request.model,
                    ...live.replayState === undefined ? {} : { replayState: live.replayState },
                  },
                }),
                interrupted: true,
                ...live.usage === undefined ? {} : { usage: live.usage },
                stream: live.stream,
              }, { surfaceOp: 'append' }).seq)
            } else {
              live.settle(
                'assistant/attempt',
                () => this.session.append('assistant/attempt', { turn, step, stream: live.stream }).seq,
              )
            }
          } else {
```

`interruptedBlocks()` 只保留 text/reasoning，并且只保留非空白内容；tool call 被故意丢弃，因为中断发生在 dispatch 之前，保留它会要求伪造一个 tool result。

**Evidence** `packages/llm/llm/src/assembler.ts:162-179`

```ts
  /**
   * Assemble the prefix an interrupted stream can safely finalize: closed and
   * open text/reasoning blocks with non-whitespace content, in stream order.
   * Tool calls are omitted because interruption precedes dispatch; retaining
   * one would require a fabricated result. Open unknown blocks are also omitted.
   * @returns the kept blocks; empty when nothing streamed before the interruption.
   */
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

【判断】`interrupted: true` 是“这是取消前已产生的可见前缀”的显式标记，而不是从 turn 边界推断。这样 replay 不会把中断 prefix 误当成完整回答。

### 6.2 DeepSeek 的 abort / idle timeout

DeepSeek adapter 把 caller signal 和内部 `consumer` signal 合成，并用 `idleWatchdog` 绑定整个请求。watchdog 只限制“等待下一 chunk”的时间，不限制总时长。

**Evidence** `packages/llm/llm-deepseek/src/adapter.ts:70-74`

```ts
  private async * generate(options: GenerateOptions<string>, connection: C): AsyncGenerator<StreamChunk> {
    const consumer = new AbortController()
    const signal = options.signal === undefined ? consumer.signal : AbortSignal.any([consumer.signal, options.signal])
    using watchdog = idleWatchdog(signal, connection.streamIdleTimeoutMs, 'MESSAGES_IDLE')
    const iterator = this.request(options, connection, watchdog.signal, () => { watchdog.pulse() })
```

错误映射区分三类：自己的 idle timeout → `TIMEOUT`；caller 已 abort → `ABORTED`；其他 → `TRANSPORT`。`LlmError` 原样透传，保留 provider 细节。

**Evidence** `packages/llm/llm-deepseek/src/adapter.ts:81-93`

```ts
    } catch (error) {
      if (timeoutOf(watchdog.signal, 'MESSAGES_IDLE') !== undefined) throw new LlmError('DeepSeek Messages stream idle timeout', 'TIMEOUT', { cause: error })
      if (options.signal?.aborted) throw new LlmError('DeepSeek Messages request aborted', 'ABORTED', { cause: error })
      if (error instanceof LlmError) throw error
      throw new LlmError('DeepSeek Messages transport failed', 'TRANSPORT', { cause: error })
    } finally {
      consumer.abort()
      // The abort above owns the socket teardown. A demand the deadline abandoned
      // can stay pending forever, and this generator queues its own return behind
      // that demand, so awaiting the drain would re-hang the settled outcome.
      /* v8 ignore next -- the detached drain only rejects while unwinding an abandoned request. */
      void iterator.return(undefined).catch(() => {})
    }
```

### 6.3 SSE 与 stop reason

DeepSeek 使用 `eventsource-parser` 解析 SSE；未终止的尾部不会被当成一个 event。非法 JSON、event type 不一致、in-band `error` 都会变成 `MALFORMED_RESPONSE` 或 provider failure。

**Evidence** `packages/llm/llm-deepseek/src/sse.ts:13-27`

```ts
export async function* parseSse(body: ReadableStream<BufferSource>, activity: () => void): AsyncGenerator<Record<string, unknown>> {
  const events = body.pipeThrough(new TextDecoderStream()).pipeThrough(new EventSourceParserStream({ onComment: activity }))
  for await (const frame of events) {
    activity()
    let raw: unknown
    try { raw = JSON.parse(frame.data) } catch (_invalidSseJson) {
      throw new LlmError('DeepSeek Messages SSE contains invalid JSON', 'MALFORMED_RESPONSE')
    }
    const event = object(raw)
    if (typeof event.type !== 'string' || (frame.event !== undefined && frame.event !== event.type)) {
      throw new LlmError('DeepSeek Messages SSE event type mismatch', 'MALFORMED_RESPONSE')
    }
    if (event.type === 'error') throw providerError(event, undefined)
    yield event
  }
}
```

stop reason 的映射是封闭的：`end_turn`/`stop_sequence` → `stop`，`tool_use` → `tool-calls`，`max_tokens` → `max-tokens`；未知值直接 malformed。

**Evidence** `packages/llm/llm-deepseek/src/translate.ts:112-119`

```ts
function stopReason(raw: unknown): FinishReason {
  switch (raw) {
    case 'end_turn': case 'stop_sequence': return { kind: 'stop' }
    case 'tool_use': return { kind: 'tool-calls' }
    case 'max_tokens': return { kind: 'max-tokens' }
    default: return malformed(`unsupported stop reason ${String(raw)}`)
  }
}
```

`message_stop` 前必须所有 block 已 closed，且存在 stop reason；否则 `MALFORMED_RESPONSE`。空内容的正常 stop 被提升为 `EMPTY_RESPONSE`，而不是空 assistant message。

**Evidence** `packages/llm/llm-deepseek/src/translate.ts:179-188`

```ts
      if (reason === undefined || [...blocks.values()].some(block => !block.closed)) return malformed('message_stop without settled blocks and stop reason')
      if (blocks.size === 0 && reason.kind === 'stop') throw new LlmError('DeepSeek Messages returned no content', 'EMPTY_RESPONSE')
      // Truncated tool JSON is retained in the stream, then pruned by the shared assembler.
      if (reason.kind !== 'max-tokens') {
        for (const { content } of blocks.values()) {
          if (content.type === 'tool-call') checkToolArguments(content)
        }
      }
      yield { type: 'usage', usage }
      yield { type: 'finish', reason, replayState: replayState(model, [...blocks.values()].map(block => block.replay)) }
      return
```

### 6.4 replay state 的 adapter 边界

`ReplayEnvelope` 只会在“历史 provider 和当前 target provider 都由同一个 adapter 实例拥有”时透传；否则 `forAdapter()` 会剥掉 `replayState`，只保留 provider/model 的 neutral attribution。

**Evidence** `packages/llm/llm/src/index.ts:1021-1035`

```ts
  /** Remove replay state whose historical route is owned by another adapter. */
  private forAdapter(options: GenerateOptions, adapter: LlmAdapter): GenerateOptions {
    const messages: RequestMessage[] = options.messages.map((message) => {
      if (message.role !== 'assistant') return message
      const source = message.source
      if (source.replayState === undefined) return message
      if (this.adapters.get(source.provider)?.adapter === adapter) return message
      return freezeMessage({
        ...message,
        source: { kind: 'model', provider: source.provider, model: source.model },
      })
    })
```

【判断】这避免“A adapter 的私有 thinking signature 被 B adapter 误读”，同时保留 provider-neutral 内容作为 fallback。replay 的权威仍是 durable content，不是 adapter-private state。

## 7. Harness 依赖的不变量

1. **请求只读且可重建。** loop-built `GenerateOptions` 带 `markAgentLoopRequest` 身份并 deep-freeze；`llm/stream` 只能读或短路。
2. **一次 prepared call 只 dispatch 一次。** 重复调用或 config 漂移都是 `INVALID_PREPARED_CALL`。
3. **adapter 只负责一次 provider attempt。** 重试发生在 agent loop 的 `agent/request-error`，不在 adapter 内部循环。
4. **`usage` 在 `finish` 前，`finish` 后无 chunk。** 这是 adapter contract 的硬顺序。
5. **装配只有一套。** `BlockAssembler` 同时产出 blocks、usage、finish、replayState；`max-tokens` 的 keep/drop 同时作用于 blocks 和 replay metadata。
6. **失败有统一 taxonomy。** adapter throw 被归一化成 `LlmFailure`；非 Error 是 `UNKNOWN`；跨包 facts 必须自洽。
7. **重试计数 durable。** `llm/retry` 在等待前写入，projection 按 provider+policyKey 折叠，step/turn 边界重置。
8. **重试可取消。** signal abort 会让 `cancellableDelay` 返回 false，恢复 listener 返回 undefined，失败保持 terminal。
9. **没有隐式跨 provider failover。** step 准备后 provider/model 固定；换路由必须 `agent.model.select()`。
10. **中断不会伪造历史。** 取消只提交可见 text/reasoning 前缀并标记 `interrupted: true`；没有可见内容则提交 `assistant/attempt`。
11. **失败 attempt 也持久化。** `assistant/attempt` 保存 compact stream，重试前的失败仍可审计。
12. **live 终止在 durable commit 之后。** `end` frame 的 `committed` 携带 seq；append 失败则 `abandoned`。

## 8. 限制与未决问题

- **没有自动 failover**：跨 provider/model 的自动切换不在本页范围内；现有机制要求上层在 step 准备前选好路由。
- **adapter 内部仍可能有协议级重发**：DeepSeek 的 stale file-id 重试是一个 bounded 例外，不属于 provider retry policy。
- **retry 预算是 per provider+policyKey、per step**：多个并发 agent 共享同一 provider 时，各自的 session projection 独立计数。
- **`always` 模式没有上限**：它持续到成功、取消或插件 disposal；部署方需要自行保证 provider 不会永久 5xx。
- **`providerRetryAfterMs` 超过 `maxDelayMs` 时 normal 模式直接放弃**，不是 clamp 到 maxDelay；只有 `always` 会退回本地 backoff。
- **usage 依赖 adapter 正确性**：DeepSeek 的 `totalTokens` 由 DSH 合成；provider 若给出不一致的累计值，`updateUsage` 只做覆盖，不做跨字段校验。
- **中断 prefix 不含 tool call**：即使 provider 已经流出了完整 tool-call block，取消时也不会 dispatch；这是安全选择，但意味着已生成的 tool call 被丢弃。

## Files read

- `packages/llm/llm/src/types.ts`
- `packages/llm/llm/src/index.ts`
- `packages/llm/llm/src/assistant-stream.ts`
- `packages/llm/llm/src/assembler.ts`
- `packages/llm/llm/src/retry-policy.ts`
- `packages/llm/llm/src/error.ts`
- `packages/llm/llm/src/adapter-failure.ts`
- `packages/llm/llm/src/call-config.ts`
- `packages/llm/llm/src/message.ts`
- `packages/llm/llm/src/content.ts`（`projectFilesToText` / `projectImagesForTextModel` 调用点）
- `packages/llm/llm-retry/src/index.ts`
- `packages/llm/llm-retry/src/types.ts`
- `packages/llm/llm-retry/src/brand.ts`
- `packages/llm/llm-deepseek/src/adapter.ts`
- `packages/llm/llm-deepseek/src/sse.ts`
- `packages/llm/llm-deepseek/src/translate.ts`
- `packages/llm/llm-deepseek/src/types.ts`
- `packages/llm/llm-deepseek/src/request-files.ts`（stale file-id retry 例外）
- `packages/core/agent-loop/src/agent.ts`
- `packages/core/agent-loop/src/assistant-stream.ts`
- `packages/core/agent/src/runtime-types.ts`
- `packages/core/session/src/types.ts`
- `packages/compaction/compaction-basic/src/index.ts`（context overflow recovery）
- `packages/compaction/compaction-image-offload/src/index.ts`（image offload recovery）
- `docs/subsystems/llm-streaming.md`（orientation）
