# 08 · Compaction：触发、锁、摘要替换与工具结果剪枝

> 本页回答：compaction 何时被触发、如何选择可压缩的 surface span、如何用 `compaction/start` 与 `compaction/end` 形成 durable lock、摘要如何替换原历史，以及 model-free 的 tool-result pruning 如何先降低压力。AgentLoop 的 turn/step 见 [05-agent-loop](05-agent-loop.md)，prompt admission 见 [07-context](07-context.md)。

## 1. 结论摘要

| # | 结论 | 正文证据 |
|---|---|---|
| 1 | Compaction 是可选 capability：`CompactionEngine` 提供 `compactIfNeeded` / `compactNow` / `compactRegion`，具体 backend 决定 trigger policy、retention 与 summarization。 | §2.1 |
| 2 | `compaction/start` / `compaction/summary` / `compaction/end` 都是 log-only，不进入 surface；真正的历史替换由紧随 `compaction/summary` 的 `user/message` 完成，source 是 `compact-checkpoint`。 | §2.2、§6.1 |
| 3 | 自动触发有三条路径：`agent/pre-step` 的 pressure、模型切换前的 proposed-route pressure、以及 `agent/request-error` 的 `CONTEXT_WINDOW_EXCEEDED` recovery；manual `compactNow()` 走 `runMaintenance()` 的 idle 事务。 | §3 |
| 4 | Range selection 从当前 surface 尾部按 route-priced tokens 保留最近一段，再向前退到 tool-pairing balanced 的 cut；初始 `system/message` 永不进入范围。 | §4 |
| 5 | 事务先校验、同步写 `compaction/start`，再异步 summarize；摘要必须比被替换 span 的 route price 更小，提交时写 summary + checkpoint replacement + end。 | §5 |
| 6 | `compaction/summary` 会让 system-prompt 的 `sectionAdmissions` 置 `needsRebuild`，下一次 assembly 写完整 reset，以清理旧的 system nodes。 | §6.2 |
| 7 | Tool-result pruner 是 model-free 前置 pass：超过字符预算的 tool result 保留 head/tail，中间替换为 marker；每次替换前写 `compaction/prune` shadow price。 | §7 |
| 8 | 失败分类为 `ManualCompactionError` 的 `busy/cancelled/changed/summary/commit/persistence`；自动 pressure 失败通常只告警并继续，overflow 只有在 surface generation 前进时才 retry。 | §8 |

## 2. Service seam 与 durable vocabulary

### 2.1 三个入口

`CompactionEngine` 是 `ctx.compaction` 的抽象服务。`compactIfNeeded(agent, trigger, signal)` 用于自动策略，trigger 只有 `pressure` 与 `context-overflow`；`compactNow(agent, signal, sourceCommandId?)` 用于显式 idle-session 压缩；`compactRegion(start, end, agent, signal?)` 用于已选定的 inclusive balanced range。

**Evidence** `packages/compaction/compaction/src/index.ts:124-140`

```ts
  /**
   * Consider automatic compaction for one explicit trigger. Pressure policy
   * uses the latest durable routed request, while context-overflow policy may
   * force a useful balanced reduction even below the normal threshold. Return
   * `null` when no safe range can be compacted. A single oversized retained
   * unit or request envelope cannot be repaired through surface compaction.
   *
   * @param agent - agent context owning the session surface and routing options.
   * @param trigger - normal pressure or provider-confirmed context overflow.
   * @param signal - cancellation signal; model-backed implementations must forward it.
   * @returns the compaction result, or `null` if no compaction was needed.
   */
  abstract compactIfNeeded(
    agent: CompactionAgentContext,
    trigger: CompactionTrigger,
    signal: AbortSignal,
  ): Promise<CompactionResult | null>
```

`compactNow()` 的契约更严格：它必须同步开始一个 idle task，选择 range 时不能写 no-op，写入 standalone `compaction/start` 后才开始 summarize；这个 durable marker 就是 lock，直到一次 `compaction/end` 尝试。

**Evidence** `packages/compaction/compaction/src/index.ts:142-166`

```ts
  /**
   * Explicitly compact useful history even below automatic pressure thresholds.
   * Implementations synchronously start an idle task before any asynchronous
   * work, select a useful range without writing on a no-op, then
   * append a standalone `compaction/start` before summarization. That durable
   * marker is the compaction lock until one `compaction/end` attempt. Later waking
   * prompts remain accepted in FIFO order and start only after the optional
   * durability checkpoint and idle-task settlement. Context injected while the
   * summary runs may sit between the marker pair; only the selected span must
   * remain stable.
   *
   * @param agent - idle agent whose durable history should be compacted.
   * @param signal - cancellation scoped to this compaction request.
   * @param sourceCommandId - initiating command identity for a manual compaction.
   * @returns the compaction result, or `null` when no safe useful range exists.
   * @throws {@link ManualCompactionError} for expected busy, agent-cancellation,
   * changed-span, summarization/shrink, commit-stage, or persistence failures;
   * an aborted request preserves its exact abort reason. Failed attempts remain
   * visible in the log.
   */
  abstract compactNow(
```

`compactRegion()` 的目标 session 是 `agent.session`，range 是 surface position 而不是数值 seq 区间；开始和结束都必须 tool-pairing balanced。替换消息必须使用 `compactCheckpointSource` 和本次 `CompactionId`。

**Evidence** `packages/compaction/compaction/src/index.ts:168-193`

```ts
  /**
   * Compact a balanced range of conversation nodes into a single summary node.
   * The initial system node, when present, lies outside the selected range.
   * `start` and `end` name an inclusive span by surface position, not numeric seq
   * order; replacements can make visible seqs non-monotonic. Both edges must be
   * balanced so assistant tool calls remain paired with their results. A model-
   * backed implementation forwards cancellation and rejects active, missing,
   * reversed, or unbalanced ranges. The target session is `agent.session`.
   * Its replacement user message must use {@link compactCheckpointSource} with
   * the transaction's `CompactionId`.
   * Use {@link toolPairingBalancedBefore} and {@link toolPairingBalancedAfter}
   * for the edge checks.
   *
   * @param start - first surface seq, inclusive.
   * @param end - last surface seq, inclusive.
   * @param agent - context whose session is mutated and whose routing options guide summarization.
   * @param signal - optional cancellation; model-backed implementations must forward it.
   * @throws when compaction is active or the range is missing, reversed, or unbalanced.
   * @returns the appended event seqs, summary, replaced range, and token accounting.
   */
  abstract compactRegion(
```

### 2.2 事件：锁、摘要、结束、剪枝 shadow price

`compaction/start` 记录 `compactionId`、可选 `sourceCommandId`、以及 `turn: number | null`。数字 turn 表示自动事务严格嵌套在那个 open turn 内；`null` 表示 manual standalone 事务。

**Evidence** `packages/compaction/compaction/src/types.ts:17-33`

```ts
declare module '@deepseek-ai/dsh-session/types' {
  interface SessionEventMap {
    /**
     * Marks the start of a compaction — log-only, holds the lock until
     * `compaction/end`. A numbered owner is strictly enclosed by that open turn;
     * `null` identifies a standalone manual transaction between turns.
     */
    'compaction/start': { compactionId: CompactionId; sourceCommandId?: CommandId; turn: number | null }
    /**
     * Completed summary, its inputs, and its model call facts — log-only, no surfaceOp.
     * The summary content is in `data.summary`; the actual surface replacement
     * is performed by the immediately following `user/message` event that
     * shadows the compacted range. That adjacency is contractual — the
     * shadowed pricing fields are the replacement's shadow price, so a
     * consumer may pair a replacement with the metering event directly
     * before it (`compaction/prune` documents the shared protocol).
     */
    'compaction/summary': {
```

`compaction/summary` 保存 summary content、shadowed range/seqs、`shadowedTokenCount`、provider/model/maxTokens/usage，以及可选的 raw output / `llmStreamCall` 标记。`compaction/end` 释放 lock；`error` 记录失败尝试。

**Evidence** `packages/compaction/compaction/src/types.ts:34-72`

```ts
      compactionId: CompactionId
      sourceCommandId?: CommandId
      summary: ContentBlock[]
      shadowedRange: { start: SessionSeq; end: SessionSeq }
      shadowedSeqs: SessionSeq[]
      shadowedTokenCount: number
      /** The provider route that wrote the summary. */
      provider: string
      /**
       * The model that wrote the summary — the summarize call's envelope,
       * reported by the backend that made the call, logged so the one-shot
       * request is reconstructable from log + code and "which model wrote
       * this summary" has a durable answer (the reconstructability Agent Note).
       */
      model: string
```

**Evidence** `packages/compaction/compaction/src/types.ts:68-72`

```ts
    /**
     * Marks the end of a compaction — log-only, releases the lock. Its owner
     * matches `compaction/start`; `error` records an unsuccessful attempt.
     */
    'compaction/end': { compactionId: CompactionId; sourceCommandId?: CommandId; turn: number | null; error?: string }
```

`compaction/prune` 是 model-free prune 的 shadow price：它记录被替换 range 的 start/end、shadowed seqs 与 `shadowedTokenCount`（token-meter 固定启发式价格）。replacement 必须同步紧接在这个事件之后。

**Evidence** `packages/compaction/compaction/src/types.ts:73-89`

```ts
    /**
     * Shadow price of one model-free prune replacement — log-only, no
     * surfaceOp. The shared shadow-price protocol: a surface `replace` event
     * is priced by the metering event immediately before it (`compaction/summary`
     * for a summarizing compaction, this event for a prune), which states the
     * heuristic token price of the exact replaced range so a pure consumer
     * can subtract it without retaining per-node prices. The replacement MUST
     * be appended synchronously right after this event.
     */
    'compaction/prune': {
      /** The replaced range's first and last surface-node seqs (a surface-position span, like {@link CompactionResult.shadowedRange}). */
      shadowedRange: { start: SessionSeq; end: SessionSeq }
      /** The seqs of all shadowed surface nodes, in surface order. */
      shadowedSeqs: SessionSeq[]
      /** Heuristic price of the shadowed content under the token-meter's fixed estimator. */
      shadowedTokenCount: number
    }
```

### 2.3 Checkpoint source：跨 backend 的关联标识

替换历史的那条 `user/message` 必须带 `compact-checkpoint` source。source 里包含 `compactionId` 和可选 `sourceCommandId`；`isCompactCheckpointSource()` 只检查 `kind`，不依赖某个 backend 的私有形状。

**Evidence** `packages/compaction/compaction/src/checkpoint.ts:20-41`

```ts
/** Message source carried by a concrete compaction checkpoint. */
export type CompactionCheckpointSource = typeof COMPACT_CHECKPOINT_MARKER & {
  readonly compactionId: CompactionId
  readonly sourceCommandId?: CommandId
}

/**
 * Create a checkpoint source correlated with one compaction transaction.
 * @param compactionId - owning compaction identity.
 * @param sourceCommandId - initiating manual command, when present.
 * @returns immutable checkpoint source.
 */
export function compactCheckpointSource(
  compactionId: CompactionId,
  sourceCommandId?: CommandId,
): CompactionCheckpointSource {
  return Object.freeze({
    ...COMPACT_CHECKPOINT_MARKER,
    compactionId,
    ...sourceCommandId === undefined ? {} : { sourceCommandId },
  })
}
```

### 2.4 `CompactionResult` 的 shadowedRange 是位置 span

`CompactionResult` 包含 start/summary/end 三个 seq、summary blocks、shadowed range、shadowed seqs 和 token count。`shadowedRange` 是“第一个和最后一个被替换 surface node 的 seq”，不是数值 seq 区间；一次 replacement 把高 seq 的 summary node 放到旧位置后，`start` 可以大于 `end`。权威集合是 `shadowedSeqs`（surface order）。

**Evidence** `packages/compaction/compaction/src/types.ts:93-120`

```ts
/** Result of a successful compaction operation. */
export interface CompactionResult {
  /** Stable identity shared by this compaction's complete durable lifecycle. */
  compactionId: CompactionId
  /** Human command that initiated this compaction, when it was manual. */
  sourceCommandId?: CommandId
  /** The seq of the appended `compaction/start` event. */
  startSeq: SessionSeq
  /** The seq of the appended `compaction/summary` event. */
  summarySeq: SessionSeq
  /** The seq of the appended `compaction/end` event. */
  endSeq: SessionSeq
  /** The summary content blocks produced by the backend. */
  summary: ContentBlock[]
  /**
   * The surface-boundary pair that was shadowed: the seqs of the first
   * (`start`) and last (`end`) surface nodes of the replaced range. A
   * surface-POSITION span, not a numeric seq interval — after a prior replace
   * lands a fresh high-seq summary node at an older range's position, `start`
   * can be GREATER than `end`. {@link CompactionResult.shadowedSeqs} is the
   * authoritative set of shadowed nodes, in surface order.
   */
  shadowedRange: { start: SessionSeq; end: SessionSeq }
```

## 3. 触发路径

### 3.1 自动 pressure 与模型切换：`agent/pre-step`

`BasicCompactionEngine` 在 `auto` 为 true 时注册 `agent/pre-step` 监听。它在 `next()` 之前检查 proposed header 是否切换了 route：

- 若 `switchedHeader()` 返回新 header，则先用**上一个 route** 的 header 调 `compactPressure(..., requireBelowThreshold=true)`，成功后才 `next()`。
- 失败时抛 `LlmError(MODEL_SWITCH_COMPACTION_FAILED)`，消息说明“previous request model is preserved”，要求重试或换更大上下文窗口的模型。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:191-215`

```ts
    ctx.on('agent/pre-step', async (
      { agent, signal, modelSelection },
      next,
    ): Promise<PreStepDecision> => {
      if (signal.aborted) return next()
      const switched = switchedHeader(agent.session.requestHeader(), modelSelection)
      if (switched !== undefined) {
        // The step's route is fixed here, and the claimed input is still
        // recoverable: a failure returns it to the queue instead of losing it
        // behind `step/start`. The previous route summarizes the history.
        try {
          const result = await this.compactPressure(agent, switched, signal, true)
          if (result !== null) logResult(result, 'model switch')
        } catch (error: unknown) {
          signal.throwIfAborted()
          const message = error instanceof Error ? error.message : String(error)
          throw new LlmError(
            `Cannot switch to ${modelSelection.provider}/${modelSelection.model}: context compaction failed: ${message}. `
            + 'The previous request model is preserved; retry or select a model with a larger context window.',
            'MODEL_SWITCH_COMPACTION_FAILED',
            { cause: error },
          )
        }
        return next()
      }
```

没有切换 route 时，它调用 `compactIfNeeded(agent, 'pressure', signal)`。普通 pressure 失败只记 `warn` 并继续 turn；唯一的例外是 `TargetPressureConfigError`，它对同一个 target 只告警一次，避免每次 step 刷屏。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:216-227`

```ts
      try {
        const result = await this.compactIfNeeded(agent, 'pressure', signal)
        if (result !== null) logResult(result, 'step pressure')
      } catch (error: unknown) {
        if (error instanceof TargetPressureConfigError) {
          if (this.warnedPressureConfigTargets.has(error.targetKey)) return next()
          this.warnedPressureConfigTargets.add(error.targetKey)
        }
        const message = error instanceof Error ? error.message : String(error)
        ctx.logger.warn(`step compaction failed: ${message}; continuing the turn`)
      }
      return next()
```

### 3.2 context overflow recovery：`agent/request-error`

当模型请求以 `CONTEXT_WINDOW_EXCEEDED` 失败时，compaction-basic 在 `agent/request-error` 中尝试恢复：

- 记录 `overflowAgents`。
- 用 latest routed header 解析 target policy。
- 达到 `maxOverflowRetries` 就不再接管。
- 调 `compactIfNeeded(agent, 'context-overflow', signal)`；overflow 路径会先 prune，再以 `retainTokens = 0` 选 range，即允许更强的削减。
- 只有在 `session.surface.replaceGeneration` 前进后才返回 `{ kind: 'retry' }`；否则 `next()` 保留原始错误。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:240-255`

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

      const generation = agent.session.surface.replaceGeneration
      let result: CompactionResult | null
      try {
        result = await this.compactIfNeeded(agent, 'context-overflow', signal)
```

**Evidence** `packages/compaction/compaction-basic/src/index.ts:279-283`

```ts
      if (signal.aborted
        || agent.session.surface.replaceGeneration <= generation) return next()
      if (result !== null) logResult(result, 'context overflow recovery')
      this.overflowRetries.set(agent, retries + 1)
      return { kind: 'retry' }
```

如果 prune 已经落地、后续 summary 才失败，只要 `replaceGeneration` 前进，仍返回 retry；取消则始终优先。成功的 assistant message 会重置 overflow retry 序列。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:256-269`

```ts
      } catch (recoveryError: unknown) {
        const message = recoveryError instanceof Error ? recoveryError.message : String(recoveryError)
        // A model-free prune can land before later summary work fails. That
        // durable reduction is sufficient retry proof; do not discard it just
        // because the optional second phase threw. Cancellation still wins.
        // oxlint-disable-next-line typescript/no-unnecessary-condition -- the signal can abort while recovery is awaited.
        if (!signal.aborted && agent.session.surface.replaceGeneration > generation) {
          ctx.logger.warn(
            `context-overflow compaction failed after durable surface progress: ${message}; `
            + 'retrying from the replacement surface',
          )
          this.overflowRetries.set(agent, retries + 1)
          return { kind: 'retry' }
        }
```

### 3.3 manual：`compactNow()` 走 maintenance

`compactNow()` 先 `signal.throwIfAborted()`，再调用 `agent.runMaintenance()`。在 maintenance 中，它把 agent signal 与 caller signal 合并；没有 safe range 时返回 `null` 且不写任何事件；有 range 时用 `owner: null`、`stability: 'selected-span'` 和 `flush: () => ctx.sessions.flush(session)` 执行事务。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:444-463`

```ts
      return agent.runMaintenance(async (agentSignal) => {
        const operationSignal = AbortSignal.any([agentSignal, signal])
        try {
          operationSignal.throwIfAborted()
          const range = selectCompactableRange(
            agent.session,
            this.ctx.tokenMeter.measure(agent.session),
            0,
          )
          if (range === null) return null
          return await compactSurfaceRegion(
            this.regionDependencies(),
            agent.session,
            range.start,
            range.end,
            agent,
            {
              owner: null,
              stability: 'selected-span',
              ...sourceCommandId === undefined ? {} : { sourceCommandId },
              flush: async () => {
                await this.ctx.sessions.flush(agent.session)
              },
            },
            operationSignal,
          )
```

如果 agent 不 idle，`runMaintenance()` 同步抛错，`compactNow()` 把它包装成 `ManualCompactionError('busy')`；如果 agent signal 是本次 abort 的来源，则包装成 `cancelled`；否则保留原错误/abort reason。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:464-489`

```ts
        } catch (error: unknown) {
          if (agentSignal.aborted && operationSignal.reason === agentSignal.reason) {
            throw new ManualCompactionError(
              'cancelled',
              'manual compaction was cancelled',
              { cause: error },
            )
          }
          operationSignal.throwIfAborted()
          throw error
        }
      })
    } catch (error: unknown) {
      throw new ManualCompactionError(
        'busy',
        'manual compaction requires an idle agent with no waking queued work',
        { cause: error },
      )
    }
  }
```

### 3.4 预算与 target policy

`resolveTargetPolicy()` 先按 exact provider/model 查 `modelPolicies`，再用它覆盖默认的 threshold/headroom/retention/summarization/retries。没有 override 就继承默认 policy。

**Evidence** `packages/compaction/compaction-basic/src/config.ts:118-138`

```ts
export function resolveTargetPolicy(
  config: ResolvedConfig,
  target: Pick<LlmCallConfig, 'provider' | 'model'>,
): ResolvedTargetPolicy {
  const override = config.modelPolicies.find(policy => (
    policy.provider === target.provider && policy.model === target.model
  ))
  const inheritedRetention: ResolvedRetention = config.retainTokens === undefined
    ? { retainRatio: config.retainRatio }
    : { retainTokens: config.retainTokens }
  return deepFreeze({
    target: { provider: target.provider, model: target.model },
    thresholdRatio: override?.thresholdRatio ?? config.thresholdRatio,
    headroomTokens: override?.headroomTokens ?? config.headroomTokens,
    ...resolveRetention(override ?? {}, inheritedRetention),
    summarizationProvider: override?.summarizationProvider ?? config.summarizationProvider,
    summarizationModel: override?.summarizationModel ?? config.summarizationModel,
    maxTokens: override?.maxTokens ?? config.maxTokens,
    compactionRetries: override?.compactionRetries ?? config.compactionRetries,
    maxOverflowRetries: override?.maxOverflowRetries ?? config.maxOverflowRetries,
  })
}
```

`resolveCompactSpec()` 的关键公式见 [07-context §5.4](07-context.md#54-预算策略在-compaction-basic)；这里只强调：threshold 同时受 window fraction 和“扣掉 output reservation + headroom 后的 message budget”约束，retention 是 message budget 的比例（或显式 token 数）。

**Evidence** `packages/compaction/compaction-basic/src/config.ts:191-204`

```ts
  const thresholdTokens = Math.floor(Math.min(
    contextWindow * policy.thresholdRatio,
    pressureBudgetTokens,
  ))
  const retainTokens = policy.retainTokens === undefined
    ? Math.floor(messageBudgetTokens * policy.retainRatio)
    : policy.retainTokens
  if (retainTokens >= thresholdTokens) {
    throw new TargetPressureConfigError(
      targetKey,
      `BasicCompactionConfig: ${policy.target.provider}/${policy.target.model} retainTokens `
      + `(${retainTokens}) must be less than threshold tokens ${thresholdTokens}`,
    )
  }
```

## 4. Range selection：保留最近尾部并且不切断 tool pair

### 4.1 从尾部向前累计

`selectCompactableRange(session, measurement, retainTokens)` 先要求 token-meter 的 `measurement.nodes` 与当前 `session.surface.nodes` 完全一致；不一致直接抛错。然后确定 `firstIdx`：如果 surface 第 0 个节点是 `system/message`，从 1 开始；否则从 0 开始。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:118-136`

```ts
export function selectCompactableRange(
  session: Session,
  measurement: TokenMeasurement,
  retainTokens: number,
): { start: SessionSeq; end: SessionSeq } | null {
  const pricedNodes = measurement.nodes
  if (pricedNodes.length === 0) return null

  const surfaceNodes = session.surface.nodes
  if (surfaceNodes.length !== pricedNodes.length
    || surfaceNodes.some((seq, index) => seq !== pricedNodes[index]?.seq)) {
    throw new Error('compaction: token-meter surface does not match the current session surface')
  }
  // oxlint-disable-next-line typescript/no-non-null-assertion
  const firstIdx = systemHead(session, surfaceNodes[0]!) === undefined ? 0 : 1

  let accumulated = 0
  let keepFromIdx = pricedNodes.length
  for (let index = pricedNodes.length - 1; index >= 0; index -= 1) {
```

从尾部向前累加 `pricedNodes[index].tokens`，直到达到 `retainTokens`；`keepFromIdx` 就是最近尾部的起点。然后向前退，直到 `toolPairingBalancedBefore(surfaceNodes[keepFromIdx])` 为真。如果退到 `firstIdx` 或更前，返回 `null`（没有安全 range）。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:137-155`

```ts
    // oxlint-disable-next-line typescript/no-non-null-assertion
    accumulated += pricedNodes[index]!.tokens
    keepFromIdx = index
    if (accumulated >= retainTokens) break
  }
  if (keepFromIdx <= firstIdx) return null

  while (keepFromIdx > firstIdx) {
    // oxlint-disable-next-line typescript/no-non-null-assertion
    if (toolPairingBalancedBefore(session, surfaceNodes[keepFromIdx]!)) break
    keepFromIdx -= 1
  }
  if (keepFromIdx <= firstIdx) return null

  // oxlint-disable-next-line typescript/no-non-null-assertion
  const first = surfaceNodes[firstIdx]!
  // oxlint-disable-next-line typescript/no-non-null-assertion
  const cutoff = surfaceNodes[keepFromIdx - 1]!
  return { start: first, end: cutoff }
```

【判断】这是一种“保留最近上下文”的 retention：越靠近当前请求的节点越优先保留；旧历史从最前面开始被摘要。它不按 turn 边界切，允许一个超大 turn 的早期 closed steps 被压缩，只要工具调用/结果配对仍然完整。

### 4.2 Tool-pairing balance

balance 以当前 surface order 为准，不看 step marker。`assistant/message` 中的每个 tool-call 让 in-progress 计数增加，`tool/result` 让它减 1；任何时刻计数不能为负（否则是 orphan result）。一个 cut balanced 当且仅当计数为 0，即没有未回答的 tool call 跨过这个 cut。

**Evidence** `packages/compaction/compaction/src/tool-pairing.ts:29-38`

```ts
/** Return how one surface event changes the in-progress tool-call count. */
function eventDelta(event: SessionEvent): number {
  switch (event.type) {
    case 'assistant/message':
      return event.data.message.content.filter(block => block.type === 'tool-call').length
    case 'tool/result':
      return -1
    default:
      return 0
  }
}
```

**Evidence** `packages/compaction/compaction/src/tool-pairing.ts:112-125`

```ts
export function toolPairingBalancedBefore(session: Session, seq: SessionSeq): boolean {
  return cutBalance(balanceCache(session), seq, 0)
}

/**
 * Whether the cut immediately after a current surface sequence is tool-pairing balanced.
 * @param session - session whose surface is checked.
 * @param seq - event sequence whose trailing cut is checked.
 * @returns true when no unanswered tool call crosses the cut.
 * @throws when the seq is absent from the current surface, a surface sequence has no
 * matching log event, or a tool result has no preceding open call.
 */
export function toolPairingBalancedAfter(session: Session, seq: SessionSeq): boolean {
  return cutBalance(balanceCache(session), seq, 1)
}
```

### 4.3 显式 range 的校验

`validateSurfaceRegion()` 要求 start/end 都在当前 surface 上，start 的位置不能晚于 end；如果 start 是位置 0 且第 0 个节点是 system head，拒绝（初始 system message 受保护）；start 之前的 cut 必须 balanced，end 之后的 cut 也必须 balanced（否则会切断一对 tool call/result，或 step 仍未关闭）。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:341-360`

```ts
  const startIdx = nodes.indexOf(start)
  const endIdx = nodes.indexOf(end)
  if (startIdx === -1) throw new Error(`compactRegion: start seq ${start} not found in surface`)
  if (endIdx === -1) throw new Error(`compactRegion: end seq ${end} not found in surface`)
  if (startIdx > endIdx) {
    throw new Error(
      `compactRegion: start seq ${start} (position ${startIdx}) is after end seq ${end} (position ${endIdx}) on the surface`,
    )
  }
  // The validated start and end guarantee a nonempty surface.
  // oxlint-disable-next-line typescript/no-non-null-assertion
  if (startIdx === 0 && systemHead(session, nodes[0]!) !== undefined) {
    throw new Error('compactRegion: the selected range includes the protected initial system message')
  }
  // oxlint-disable-next-line typescript/no-non-null-assertion
  if (!toolPairingBalancedBefore(session, nodes[startIdx]!)) {
    throw new Error(`compactRegion: start seq ${start} is not a balanced boundary (would split a step's tool-call/result pair)`)
  }
  // oxlint-disable-next-line typescript/no-non-null-assertion
  if (!toolPairingBalancedAfter(session, nodes[endIdx]!)) {
    throw new Error(`compactRegion: end seq ${end} is not a balanced boundary (would split a step, or the step is still open)`)
  }
```

## 5. 事务：bracket、稳定性、摘要替换

### 5.1 入口状态与 lock 检查

`compactSurfaceRegion()` 首先校验 range，然后 `inspectCompactionEntryState()` 从日志尾部扫描出三个事实：当前 open turn、最新未匹配的 `compaction/start`、最新 `session/end-seed`。`assertCompactionInactive()` 如果发现 unmatched start，且没有更新的 `session/end-seed` 证明它是上一 lifecycle 的遗留，就抛 `busy`。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:183-203`

```ts
  if (options.owner === null) signal?.throwIfAborted()
  const selection = validateSurfaceRegion(session, start, end)
  const entryState = inspectCompactionEntryState(session)
  assertCompactionInactive(
    entryState.unmatchedCompactionStart,
    entryState.latestEndSeedSeq,
    'compaction',
  )

  let owner: number | null
  if (options.owner === null) {
    if (entryState.openTurn !== null) {
      throw new ManualCompactionError('busy', 'manual compaction: the session already has an open turn')
    }
    owner = null
  } else {
    if (entryState.openTurn === null) {
      throw new Error('compactRegion: no open turn — automatic compaction events must be enclosed in a turn')
    }
    owner = entryState.openTurn
  }
```

**Evidence** `packages/compaction/compaction-basic/src/region.ts:309-321`

```ts
function assertCompactionInactive(
  unmatchedCompactionStart: SessionEvent<'compaction/start'> | undefined,
  latestEndSeedSeq: SessionSeq | undefined,
  stage: string,
): void {
  if (unmatchedCompactionStart === undefined
    || (latestEndSeedSeq !== undefined
      && latestEndSeedSeq > unmatchedCompactionStart.seq)) return
  throw new ManualCompactionError(
    'busy',
    `${stage}: compaction already in progress; the session compaction lock is already active`,
  )
}
```

【判断】锁不是内存 mutex，而是 Session log 里的 `compaction/start`。这让“崩溃在 summary 中间”留下可检测的 orphan lock；也允许一个 manual compaction 的 marker pair 之间夹杂无关的 idle injection，只要 selected span 仍稳定。

### 5.2 start 与事务状态

确定 owner 后，事务生成 `compactionId` 与 lifecycle（含 `sourceCommandId`、`turn: owner`），同步 append `compaction/start`。此时 durable lock 已经生效，后续 summarize 可以 yield。`assertStable` 根据 `options.stability` 选择 whole-surface 检查或 selected-span 检查。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:205-220`

```ts
  const compactionId = brandString<CompactionId>(randomUUID())
  const lifecycle = {
    compactionId,
    ...options.sourceCommandId === undefined ? {} : { sourceCommandId: options.sourceCommandId },
    turn: owner,
  }
  const startEvent = session.append('compaction/start', lifecycle)
  const assertStable: StabilityCheck = options.stability === 'whole-surface'
    ? assertWholeSurfaceUnchanged
    : assertSelectedSpanStable
  let failure: TransactionFailure | undefined
  let flushFailure: unknown
  let result: CompactionResult | undefined
  let closed = false
  let closing = false
  let stage: TransactionFailure['stage'] = 'summary'
```

### 5.3 summarize、稳定性与 shrink 检查

`prepareCompaction()` 用 token-meter 的当前 measurement 取出 selected nodes，要求它们与 `selection.shadowedSeqs` 一一对应；`shadowedTokenCount` 使用每个节点的 `heuristicTokens` 之和（shadow price），`shadowedRouteTokenCount` 使用 `tokens` 之和（route-priced，用于 shrink 比较）。summarization input 是 system head + 被选节点按 surface 顺序 derive 出的 messages，并复用 latest request header 的 tools。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:366-390`

```ts
function prepareCompaction(
  dependencies: RegionDependencies,
  session: Session,
  selection: SurfaceSelection,
): PreparedCompaction {
  const measurement = dependencies.meter.measure(session)
  const selectedNodes = measurement.nodes.slice(selection.startIdx, selection.endIdx + 1)
  if (selectedNodes.length !== selection.shadowedSeqs.length
    || selectedNodes.some((node, index) => node.seq !== selection.shadowedSeqs[index])) {
    throw new SurfaceChangedError('compaction: selected surface changed before summarization began')
  }
  return {
    ...selection,
    measurement,
    selectedNodes,
    // The shadow-price protocol prices replacements with the fixed heuristic
    // so the O(1) projection fold stays in agreement with its own appends;
    // retention, range selection, and the shrink comparison read the
    // route-priced `tokens` instead.
    shadowedTokenCount: selectedNodes.reduce((total, node) => total + node.heuristicTokens, 0),
    shadowedRouteTokenCount: selectedNodes.reduce((total, node) => total + node.tokens, 0),
    input: buildSummarizationInput(session, selection.shadowedSeqs),
  }
}
```

summarizer 失败时，`summarizeCompaction()` 先检查 signal；如果未被取消，重新 `assertStable()`，然后调用 `compaction/summary-error` waterfall 的 `recover()`。只有 recovery 返回 true 才重新 prepare 并重试；否则抛出原错误。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:403-415`

```ts
  let summaryResult: SummaryResult
  for (;;) {
    signal?.throwIfAborted()
    try {
      summaryResult = await dependencies.summarize(prepared.input, agent, signal)
      break
    } catch (error: unknown) {
      if (signal?.aborted === true) throw error
      assertStable(dependencies, agent.session, prepared)
      if (!dependencies.recover(error, agent, prepared.shadowedSeqs, signal)) throw error
      prepared = prepareCompaction(dependencies, agent.session,
        validateSurfaceRegion(agent.session, prepared.start, prepared.end))
    }
  }
```

摘要生成后，它被 `frameSummary()` 包成 checkpoint message；token-meter 用 `estimateMessage(checkpointMessage)` 计算 framed summary tokens。如果这个值大于等于被替换 span 的 `shadowedRouteTokenCount`，事务抛“summary is not smaller...”，不提交替换。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:416-428`

```ts
  const checkpointMessage = createUserMessage({
    content: frameSummary(summaryResult.summary),
    source: compactCheckpointSource(compactionId, sourceCommandId),
  })
  // The checkpoint is text-only, so its fixed-heuristic price IS its route
  // price; comparing it against the span's route price asks the real
  // question — does the replacement lower the next request's pressure.
  const framedSummaryTokenCount = dependencies.meter.estimateMessage(checkpointMessage)
  if (framedSummaryTokenCount >= prepared.shadowedRouteTokenCount) {
    throw new Error(
      `summary is not smaller than the shadowed content (${framedSummaryTokenCount} estimated framed tokens >= ${prepared.shadowedRouteTokenCount})`,
    )
  }
```

稳定性有两种：

- `whole-surface`：重新 `measure(session)`，要求整个 `nodes` 数组与 prepared 时的 measurement 深度相等；任何 surface 变化都失败。
- `selected-span`：只要求 selected span 仍是同一个 present、连续、同价的 balanced 替换目标；span 外新增的节点不影响。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:437-446`

```ts
function assertWholeSurfaceUnchanged(
  dependencies: RegionDependencies,
  session: Session,
  prepared: PreparedCompaction,
): void {
  const current = dependencies.meter.measure(session)
  if (!isDeepStrictEqual(current.nodes, prepared.measurement.nodes)) {
    throw new SurfaceChangedError('compaction: session surface changed during summarization')
  }
}
```

**Evidence** `packages/compaction/compaction-basic/src/region.ts:458-474`

```ts
  let current: SurfaceSelection
  try {
    current = validateSurfaceRegion(session, prepared.start, prepared.end)
  } catch (error: unknown) {
    throw new SurfaceChangedError(
      'compaction: the selected span is no longer a valid replacement target',
      { cause: error },
    )
  }
  if (!isDeepStrictEqual([...current.shadowedSeqs], [...prepared.shadowedSeqs])) {
    throw new SurfaceChangedError('compaction: the selected span changed during summarization')
  }
  const measured = dependencies.meter.measure(session).nodes.slice(current.startIdx, current.endIdx + 1)
  if (!isDeepStrictEqual(measured, prepared.selectedNodes)) {
    throw new SurfaceChangedError('compaction: selected span was rewritten during summarization')
  }
```

### 5.4 commit：summary + replacement + end

`commitCompactionBody()` 同步写两个事件：

1. `compaction/summary`，包含 summary、raw output / `llmStreamCall`、shadowed range/seqs、token count、provider/model/maxTokens/usage。
2. `user/message`，content 是 framed checkpoint，`source` 是 `compactCheckpointSource`，`surfaceOp` 是 `{ op: 'replace', startSeq: start, endSeq: end }`，`sourceEventSeqs` 包含 start、summary 以及所有 shadowed seqs。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:476-515`

```ts
function commitCompactionBody(
  session: Session,
  startEvent: SessionEvent<'compaction/start'>,
  summarized: SummarizedCompaction,
): Omit<CompactionResult, 'endSeq'> {
  const {
    start,
    end,
    shadowedSeqs,
    shadowedTokenCount,
    summary,
    provider,
    model,
    maxTokens,
    usage,
    checkpointMessage,
  } = summarized
  const callRecord = summarized.llmStreamCall === true
    ? { rawOutput: summarized.rawOutput, llmStreamCall: true as const }
    : summarized.rawOutput === undefined ? {} : { rawOutput: summarized.rawOutput }
  const summaryEvent = session.append('compaction/summary', {
    compactionId: startEvent.data.compactionId,
    ...startEvent.data.sourceCommandId === undefined
      ? {}
      : { sourceCommandId: startEvent.data.sourceCommandId },
    summary,
    ...callRecord,
    shadowedRange: { start, end },
    shadowedSeqs: [...shadowedSeqs],
    shadowedTokenCount,
    provider,
    model,
    ...maxTokens === undefined ? {} : { maxTokens },
    ...usage === undefined ? {} : { usage },
  })
  session.append('user/message', checkpointMessage, {
    surfaceOp: { op: 'replace', startSeq: start, endSeq: end },
    sourceEventSeqs: [startEvent.seq, summaryEvent.seq, ...shadowedSeqs],
  })
```

事务主体成功后，紧接着 append `compaction/end`；`completeCompaction()` 只是把 end seq 附到 pending result。若 `compactSurfaceRegion` 在 summary 或 commit 阶段抛错，它只尝试一次 `compaction/end`，带 `error: errorChain(error)`；如果这次 close 也失败，则把 failure stage 改为 `commit`，并保留这个 unmatched start 供后续检测。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:222-252`

```ts
  try {
    const prepared = prepareCompaction(dependencies, session, selection)
    const summarized = await summarizeCompaction(
      dependencies,
      prepared,
      agent,
      compactionId,
      options.sourceCommandId,
      assertStable,
      signal,
    )
    if (options.owner === null) signal?.throwIfAborted()
    assertStable(dependencies, session, summarized)
    stage = 'commit'
    const pending = commitCompactionBody(session, startEvent, summarized)
    closing = true
    const endEvent = session.append('compaction/end', lifecycle)
    closed = true
    result = completeCompaction(pending, endEvent)
  } catch (error: unknown) {
    failure = { error, stage: closing ? 'commit' : stage }
    if (!closing) {
      closing = true
      try {
        session.append('compaction/end', { ...lifecycle, error: errorChain(error) })
        closed = true
      } catch (closeError: unknown) {
        failure = { error: closeError, stage: 'commit' }
      }
    }
  }
```

manual 事务在 bracket 关闭后还会执行 `options.flush()`；flush 失败不改变已经提交的 summary/replacement，但会以 `ManualCompactionError('persistence')` 报告。automatic 事务没有 flush，因此不等待 durability checkpoint。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:254-276`

```ts
  if (closed && options.flush !== undefined) {
    try {
      await options.flush()
    } catch (error: unknown) {
      flushFailure = error
    }
  }

  if (options.owner === null) signal?.throwIfAborted()
  if (failure !== undefined) {
    if (options.owner === null) throwManualFailure(failure)
    throw failure.error
  }
  if (flushFailure !== undefined) {
    throw new ManualCompactionError(
      'persistence',
      'manual compaction durability checkpoint failed',
      { cause: flushFailure },
    )
  }
  /* v8 ignore next -- every path without a result records and throws a failure above. */
  if (result === undefined) throw new Error('compaction committed without a result')
  return result
```

### 5.5 取消

事务在关键节点调用 `signal?.throwIfAborted()`：manual 在入口、summary 前后、commit 前；automatic 在 summarize 内部转发给 LLM。manual 的 abort 在 `compactNow()` 中先被识别为 `cancelled`；如果 caller signal 与 agent signal 不同，则 `operationSignal.throwIfAborted()` 抛出精确的 abort reason。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:470-481`

```ts
        } catch (error: unknown) {
          if (agentSignal.aborted && operationSignal.reason === agentSignal.reason) {
            throw new ManualCompactionError(
              'cancelled',
              'manual compaction was cancelled',
              { cause: error },
            )
          }
          operationSignal.throwIfAborted()
          throw error
        }
```

## 6. 摘要如何替换历史，以及 system prompt 如何重建

### 6.1 checkpoint message 的 framing

默认 summarizer 把模型输出包在 `<compacted-summary>` 中，并在前面加一段 preamble，说明“这是自动生成的 checkpoint，把捕获的上下文当作 established background，不要复述，也不要确认这个 checkpoint，直接从后面的消息继续任务”。摘要只保留 text blocks；如果模型输出 image，直接拒绝。

**Evidence** `packages/compaction/compaction-basic/src/summarizer.ts:51-53`

```ts
/** Framing that makes the replacement user message established context. */
const CHECKPOINT_PREAMBLE =
  'This is an automatically generated checkpoint condensing an earlier span of the conversation to free up context. Treat the captured context as established background and build on it without restating it. Continue the task directly from the messages that follow, without acknowledging this checkpoint.'
```

**Evidence** `packages/compaction/compaction-basic/src/summarizer.ts:165-170`

```ts
export function frameSummary(summary: readonly ContentBlock[]): ContentBlock[] {
  return [
    { type: 'text', text: `${CHECKPOINT_PREAMBLE}\n\n${SUMMARY_OPEN_TAG}` },
    ...summary,
    { type: 'text', text: SUMMARY_CLOSE_TAG },
  ]
}
```

**Evidence** `packages/compaction/compaction-basic/src/summarizer.ts:190-198`

```ts
function summaryText(
  blocks: readonly ContentBlock[],
): Array<Extract<ContentBlock, { type: 'text' }>> {
  if (contentHasImage(blocks)) {
    throw new LlmError('compaction summary cannot contain image output', 'UNSUPPORTED_CONTENT')
  }
  return blocks.filter((block): block is Extract<ContentBlock, { type: 'text' }> => block.type === 'text')
}
```

### 6.2 summary call 复用对话 prefix

默认 `summarizeWithLlm()` 把 compaction instruction 作为**最后一条 user message**，前面是对话自己的 system head、tools 和 selected messages。这样 auxiliary call 是最后一次 routed request 的真实 prefix，provider 的 KV cache 可以复用；`purpose: 'compaction'` 标记请求用途。

**Evidence** `packages/compaction/compaction-basic/src/summarizer.ts:121-139`

```ts
  const assembler = new BlockAssembler()
  const messages: RequestMessage[] = [
    ...input.messages,
    deepFreeze({
      role: 'user',
      content: [{ type: 'text', text: COMPACTION_INSTRUCTION }],
    }),
  ]
  const options: GenerateOptions = {
    provider: target.provider,
    model: target.model,
    messages,
    toolHistory: agent.session.toolHistory(),
    ...input.tools === undefined ? {} : { tools: [...input.tools] },
    maxTokens: config.maxTokens,
    sessionId: agent.session.id,
    purpose: 'compaction',
    ...signal === undefined ? {} : { signal },
  }
  for await (const chunk of ctx.llm.stream(options)) assembler.push(chunk)
```

summary route 的选择顺序是：显式 `summarizationProvider/Model`；否则 latest assistant message 的 source route（answered route）；否则 latest request header；否则 agent options。注释说明“latest header 可能只 overflow 过，不能用来总结自己”。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:90-103`

```ts
/**
 * Resolve the route that summarizes the conversation and selects its policy
 * override. The route that last answered already accepted this history; the
 * latest header may name a route whose only request overflowed.
 * @param agent - supplies the latest header and the live fallback options.
 * @param answered - route recorded on the latest assistant message; `null` before the first one.
 * @returns the first complete route among `answered`, the latest header, and the agent options.
 */
function conversationTarget(
  agent: Agent,
  answered: AnsweredRoute,
): SummaryRoute | undefined {
  return completeRoute(answered ?? undefined) ?? routedTarget(agent.session) ?? completeRoute(agent.options)
}
```

### 6.3 `compaction/summary` 触发 system prompt rebuild

system-prompt 的 `sectionAdmissions` 投影在收到 `compaction/summary` 时把 `needsRebuild` 置 true。下一次 assembly 的 `systemUpdates()` 会走 `assembleSystemAdmission()` 的 rebuild 分支：为旧的非空 system additions 写空 replacement，最后写 head reset。这保证摘要替换后，旧的 system prompt 指令不会继续在 surface 上以多条历史节点存在。

**Evidence** `packages/core/system-prompt/src/projection.ts:41-43`

```ts
  if (eventType === 'compaction/summary') {
    return state.needsRebuild ? state : { ...state, needsRebuild: true }
  }
```

**Evidence** `packages/core/system-prompt/src/admission.ts:95-97`

```ts
  const complete = sections.some(section => section.complete)
  if (state.needsRebuild) {
    return { kind: 'rebuild', message: rebuildSystemPrompt(previous, eligibleSections, complete) }
  }
```

【判断】因此 compaction 不只是“删掉对话消息”，它还触发下一次 prompt admission 的 reset。这个 reset 是 append-only 的：旧的 system node 仍在 log 中，但被 surface replacement 清掉；模型下一 request 只看到 rebuild 后的 system head。

## 7. Tool-result pruning：model-free 的前置削减

### 7.1 算法：保留 head 与 tail，切掉 middle

`ToolResultPruner.pruneContent(blocks)` 先按 Unicode code point 统计 text 总长度；如果不超过 `thresholdChars`，返回 `null`（不替换）。否则保留前 `headChars` 个 code point 和后 `tailChars` 个 code point，中间插入固定 marker `\n\n[... tool result middle pruned ...]\n\n`。非 text block 原样保留，且保持顺序。

**Evidence** `packages/compaction/compaction-tool-result-pruner/src/index.ts:83-110`

```ts
  pruneContent(blocks: readonly ContentBlock[]): ContentBlock[] | null {
    const totalChars = this.measureContent(blocks)
    if (totalChars <= this.config.thresholdChars) return null

    const removedStart = this.config.headChars
    const removedEnd = totalChars - this.config.tailChars
    const pruned: ContentBlock[] = []
    let consumed = 0
    let markerInserted = false

    for (const block of blocks) {
      if (block.type !== 'text') {
        pruned.push(block)
        continue
      }

      const points = Array.from(block.text)
      const blockStart = consumed
      const blockEnd = blockStart + points.length
      const headEnd = Math.min(points.length, Math.max(0, removedStart - blockStart))
      const tailStart = Math.min(points.length, Math.max(0, removedEnd - blockStart))
      const intersectsRemoved = blockStart < removedEnd && blockEnd > removedStart
      const marker = intersectsRemoved && !markerInserted ? PRUNE_MARKER : ''
      if (marker.length > 0) markerInserted = true
      const text = points.slice(0, headEnd).join('')
        + marker
        + points.slice(tailStart).join('')
      if (text.length > 0) pruned.push({ ...block, text })
      consumed = blockEnd
    }
```

默认预算：`thresholdChars: 8192`，`headChars: 4096`，`tailChars: 1024`。配置校验还要求 `headChars + marker + tailChars <= thresholdChars`，否则加载失败。

**Evidence** `packages/compaction/compaction-tool-result-pruner/src/config.ts:7-14`

```ts
/** Fixed marker substituted for every removed middle span. */
export const PRUNE_MARKER = '\n\n[... tool result middle pruned ...]\n\n'

/** Low-friction defaults for coding-agent tool output. */
export const DEFAULTS: ResolvedConfig = deepFreeze({
  thresholdChars: 8192,
  headChars: 4096,
  tailChars: 1024,
})
```

**Evidence** `packages/compaction/compaction-tool-result-pruner/src/config.ts:55-63`

```ts
  const emittedChars = resolved.headChars
    + codePointLength(PRUNE_MARKER)
    + resolved.tailChars
  if (emittedChars > resolved.thresholdChars) {
    throw new Error(
      `ToolResultPruneConfig: headChars + marker + tailChars (${emittedChars}) `
      + `must be at most thresholdChars (${resolved.thresholdChars})`,
    )
  }
```

### 7.2 shadow price 与 surface replace

`pruneSession(session)` 先 snapshot 当前 surface 的 `tool/result` 节点；对每个超预算 result：

1. `deriveEventMessage(event)` 得到原 ToolResultMessage。
2. `pruneContent()` 得到新 content。
3. append `compaction/prune`，`shadowedTokenCount` 用 `tokenMeter.estimateMessage(original)`。
4. append 新的 `tool/result`，保留完整 `event.data` / source（含 callId），只替换 `message`；surfaceOp 是单节点 replace，`sourceEventSeqs: [seq]`。

**Evidence** `packages/compaction/compaction-tool-result-pruner/src/index.ts:147-171`

```ts
    for (const { seq, event } of candidates) {
      const original = session.deriveEventMessage(event) as ToolResultMessage
      const content = this.pruneContent(original.content)
      if (content === null) continue
      const charsBefore = this.measureContent(original.content)
      const charsAfter = this.measureContent(content)
      const message = freezeMessage<ToolResultMessage>({
        ...original,
        content,
      })
      // Shadow-price protocol: the metering event and its replacement are
      // appended synchronously adjacent, so pure consumers subtract the
      // shadowed node's heuristic price without retaining per-node state.
      session.append('compaction/prune', {
        shadowedRange: { start: seq, end: seq },
        shadowedSeqs: [seq],
        shadowedTokenCount: this.ctx.tokenMeter.estimateMessage(original),
      })
      const replacement = session.append('tool/result', {
        ...event.data,
        message,
      }, {
        surfaceOp: { op: 'replace', startSeq: seq, endSeq: seq },
        sourceEventSeqs: [seq],
      })
      pruned.push({
        originalSeq: seq,
        replacementSeq: replacement.seq,
        callId: event.data.message.source.callId,
        charsBefore,
        charsAfter,
      })
      charsRemoved += charsBefore - charsAfter
    }
```

【判断】这解释了为什么不直接删除整条 tool result：`tool/call` 与 `tool/result` 的配对必须保持；prune 只替换 result 的 content，callId 和 source 不变，因此模型仍能看到“有结果”，只是中间内容被截断。

### 7.3 调用时机

`compaction-basic` 在 pressure 路径中，只有 `measurement.totalTokens >= spec.thresholdTokens` 后才调用 `pruneSession()`，然后重新 measure；如果 prune 已经把压力降到 threshold 以下，直接返回 `null`，不需要 summary。在 overflow 路径中，`compactIfNeeded(agent, 'context-overflow', signal)` 第一步就是 prune，然后用 `retainTokens = 0` 选择 range。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:374-380`

```ts
    // Once pressure qualifies, land the model-free pass before choosing a
    // summary range, then remeasure through the singleton replay fold.
    if (prune !== undefined) {
      prune.pruneSession(agent.session)
      measurement = meter.measure(agent.session, header)
    }
    if (measurement.totalTokens < spec.thresholdTokens) return null
```

**Evidence** `packages/compaction/compaction-basic/src/index.ts:329-338`

```ts
    switch (trigger) {
      case 'pressure':
        return this.compactPressure(agent, header, signal, false)
      case 'context-overflow': {
        this.ctx.get('toolResultPruner')?.pruneSession(agent.session)
        const measurement = this.ctx.tokenMeter.measure(agent.session)
        const range = selectCompactableRange(agent.session, measurement, 0)
        if (range === null) return null
        return this.compactRegion(range.start, range.end, agent, signal)
      }
```

## 8. 失败与取消语义

### 8.1 Manual 错误分类

`ManualCompactionErrorCode` 覆盖 `busy`、`cancelled`、`changed`、`summary`、`commit`、`persistence`。manual 事务在 summary 阶段失败时：

- `SurfaceChangedError` → `changed`；
- 其它 summary 失败 → `summary`；
- commit 阶段失败 → `commit`；
- bracket 已关闭但 flush 失败 → `persistence`；
- 入口或 idle 冲突 → `busy`；
- 取消 → `cancelled` 或精确 abort reason。

**Evidence** `packages/compaction/compaction/src/index.ts:34-64`

```ts
/** Expected failure classes for an explicit idle-session compaction request. */
export type ManualCompactionErrorCode =
  | 'busy'
  | 'cancelled'
  | 'changed'
  | 'summary'
  | 'commit'
  | 'persistence'

/**
 * Expected manual-compaction failure suitable for a direct human-command result.
 * Shared durable-lock entry assertions may also throw the `busy` subtype from
 * automatic compaction paths.
 */
export class ManualCompactionError extends Error {
  override readonly name = 'ManualCompactionError'

  /**
   * Create one classified compaction failure.
   * @param code - stable failure class; `busy` may originate from any compaction entry path.
   * @param message - backend diagnostic retained as the Error message.
   * @param options - optional original failure.
   */
  constructor(
    readonly code: ManualCompactionErrorCode,
    message: string,
    options?: ErrorOptions,
  ) {
    super(message, options)
  }
}
```

**Evidence** `packages/compaction/compaction-basic/src/region.ts:280-300`

```ts
function throwManualFailure(failure: TransactionFailure): never {
  if (failure.stage === 'commit') {
    throw new ManualCompactionError(
      'commit',
      'manual compaction did not commit cleanly',
      { cause: failure.error },
    )
  }
  if (failure.error instanceof SurfaceChangedError) {
    throw new ManualCompactionError(
      'changed',
      'the compacted history changed during manual compaction',
      { cause: failure.error },
    )
  }
  throw new ManualCompactionError(
    'summary',
    'manual compaction could not produce a smaller summary',
    { cause: failure.error },
  )
}
```

### 8.2 Summarizer 的 fail-closed

默认 summarizer 对 terminal finish 做 fail-closed 映射：`error` / `aborted` → `LlmError.fromFailure()`；`max-tokens` → `Error` 且 code `MAX_TOKENS`（因为 checkpoint 被截断）；其它 finish 视为成功。输出没有非空 text → error；输出包含 image → `UNSUPPORTED_CONTENT`。

**Evidence** `packages/compaction/compaction-basic/src/summarizer.ts:173-188`

```ts
/** Map a terminal summarization finish to its fail-closed error. */
function finishError(finish: FinishReason): Error | undefined {
  switch (finish.kind) {
    case 'error':
    case 'aborted': {
      return LlmError.fromFailure(finish.failure)
    }
    case 'max-tokens': {
      const error = new Error('summarization truncated at the token cap (incomplete checkpoint)') as Error & { code?: string }
      error.code = 'MAX_TOKENS'
      return error
    }
    default:
      return undefined
  }
}
```

### 8.3 自动失败不总是 fatal

- pressure 失败：`agent/pre-step` 只 `warn` 并继续 turn；这避免因为压缩失败而让当前 turn 不可用。
- 模型切换失败：抛 `MODEL_SWITCH_COMPACTION_FAILED`，因为不压缩就切换会立即超过新 route 的上下文。
- overflow recovery 失败：如果没有 surface progress，保留原始 `CONTEXT_WINDOW_EXCEEDED`；如果有 progress（例如 prune 已落地），返回 retry。
- 取消：任何阶段的 signal aborted 都优先，manual 抛精确 reason 或 `cancelled`。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:270-276`

```ts
        ctx.logger.warn(
          // oxlint-disable-next-line typescript/no-unnecessary-condition -- the signal can abort while recovery is awaited.
          `context-overflow compaction failed: ${message}; ${signal.aborted
            ? 'cancellation prevents retry'
            : 'preserving the original request error'}`,
        )
        return next()
```

### 8.4 lock 的失败状态

如果 `compaction/end` 写入失败，事务 catch 会把 `failure` 替换为 closeError，stage 设为 `commit`。由于 `compaction/start` 已经 durable 且没有匹配的 end，后续 `assertCompactionInactive()` 会把它视为 active lock；这正是“crash 留下可检测 orphan”而不是“悄悄释放锁”的设计。只有更新的 `session/end-seed` 证明它属于上一 lifecycle 时才会忽略。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:241-251`

```ts
  } catch (error: unknown) {
    failure = { error, stage: closing ? 'commit' : stage }
    if (!closing) {
      closing = true
      try {
        session.append('compaction/end', { ...lifecycle, error: errorChain(error) })
        closed = true
      } catch (closeError: unknown) {
        failure = { error: closeError, stage: 'commit' }
      }
    }
  }
```

## 9. 与其他子系统的连接

| 方向 | 机制 | 证据 |
|---|---|---|
| AgentLoop → Compaction | `agent/pre-step` pressure / model switch；`agent/request-error` overflow | `packages/compaction/compaction-basic/src/index.ts:191-215`、`240-255` |
| TokenMeter → Compaction | `compactPressure()` 用 `measure()` 的 `totalTokens` 与 `resolveCompactSpec()` 比较；prune 后用 singleton meter 重新测量 | `packages/compaction/compaction-basic/src/index.ts:354-380` |
| Compaction → Session | `compaction/start`，`compaction/summary`，`user/message` replace，`compaction/end` | `packages/compaction/compaction-basic/src/region.ts:211-240` |
| Compaction → SystemPrompt | `compaction/summary` 使 `sectionAdmissions.needsRebuild`，下一次 assembly 写 reset | `packages/core/system-prompt/src/projection.ts:41-43` |
| Session → ToolResultPruner | prune 读取当前 surface 的 `tool/result` 节点，追加 shadow price + replacement | `packages/compaction/compaction-tool-result-pruner/src/index.ts:136-181` |
| Compaction → LLM | summarizer 走 `ctx.llm.stream()`，prefix 复用 system/tools/messages，`purpose: 'compaction'` | `packages/compaction/compaction-basic/src/summarizer.ts:121-140` |

`compaction-basic` 的依赖声明是 `llm`、`tokenMeter`、`sessions`、`sessionProjections`；它不直接依赖 agent-loop，而是通过 `agent/*` 事件和 `agent.session` 接入。这说明 compaction 确实是可替换 backend，而不是 loop 的硬编码分支。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:137-139`

```ts
export class BasicCompactionEngine extends CompactionEngine {
  static inject = ['llm', 'tokenMeter', 'sessions', 'sessionProjections']
```

## 10. 边界与未决问题

### 10.1 `shadowedTokenCount` 与 shrink 比较使用不同价格

`CompactionResult.shadowedTokenCount`、`compaction/summary.shadowedTokenCount` 和 `compaction/prune.shadowedTokenCount` 都是固定启发式价格（`heuristicTokens` / `estimateMessage`），用于 O(1) shadow price fold；而“summary 是否变小”的比较使用 route-priced `shadowedRouteTokenCount`。两者不能混用。

**Evidence** `packages/compaction/compaction-basic/src/region.ts:380-389`

```ts
    // The shadow-price protocol prices replacements with the fixed heuristic
    // so the O(1) projection fold stays in agreement with its own appends;
    // retention, range selection, and the shrink comparison read the
    // route-priced `tokens` instead.
    shadowedTokenCount: selectedNodes.reduce((total, node) => total + node.heuristicTokens, 0),
    shadowedRouteTokenCount: selectedNodes.reduce((total, node) => total + node.tokens, 0),
    input: buildSummarizationInput(session, selection.shadowedSeqs),
  }
```

### 10.2 一个过大的 retained unit 无法靠 surface compaction 修复

`CompactionEngine.compactIfNeeded` 的注释说明：如果单个“保留单元”（一个超大 message 或 request envelope）自身就超过限制，surface compaction 无法修复，`selectCompactableRange()` 可能返回 `null`。此时 pressure 路径会在 `result === null && !requireBelowThreshold` 时返回 `null`；否则抛“no safe compaction range”错误。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:382-400`

```ts
    let result: CompactionResult | null = null
    for (let attempt = 0; attempt <= spec.compactionRetries; attempt += 1) {
      const range = selectCompactableRange(agent.session, measurement, spec.retainTokens)
      if (range === null) {
        if (result === null && !requireBelowThreshold) return null
        throw new Error(
          'no safe compaction range can reduce context below threshold '
          + `(${measurement.totalTokens} estimated tokens >= threshold ${spec.thresholdTokens})`,
        )
      }
      result = await this.compactRegion(range.start, range.end, agent, signal)
      measurement = meter.measure(agent.session, header)
      if (measurement.totalTokens < spec.thresholdTokens) return result
    }
```

### 10.3 manual 的稳定性只保证 selected span

manual 使用 `stability: 'selected-span'`，所以 summarization 期间注入到 span 之外的 context 不会被丢弃，也不影响事务；但 selected span 自身必须保持 present、连续、同价、balanced。自动 pressure 使用 `whole-surface`，任何 surface 变化都会失败，因为 automatic 事务严格嵌套在 open turn 中，预期没有并发 surface 变更。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:418-426`

```ts
    return compactSurfaceRegion(
      this.regionDependencies(),
      agent.session,
      start,
      end,
      agent,
      { owner: 'current-turn', stability: 'whole-surface' },
      signal,
    )
```

### 10.4 自动 pressure 只在 `agent/pre-step`，没有 `agent/request` 监听

在 commit `da0d984` 的 `compaction-basic` 源码中，自动注册的监听器只有 `agent/pre-step`、`agent/status`、`session/event` 和 `agent/request-error`；模型切换在 `agent/pre-step` 内通过 `switchedHeader()` 处理，而不是单独的 `agent/request` listener。本页结论以这段源码为准；如果后续加入 `agent/request` 逻辑，需要重新核对。

**Evidence** `packages/compaction/compaction-basic/src/index.ts:229-240`

```ts
    ctx.on('agent/status', ({ agent, status }) => {
      if (status === 'idle') this.overflowRetries.delete(agent)
    })
    // A successful response starts a fresh overflow-recovery sequence even
    // when tool calls continue the same turn into another request.
    ctx.on('session/event', (session, event) => {
      if (event.type !== 'assistant/message') return
      const agent = this.overflowAgents.get(session)
      if (agent !== undefined) this.overflowRetries.delete(agent)
    })

    ctx.on('agent/request-error', async (
      { agent, failure, signal },
      next,
    ) => {
```

## Files read

- `packages/compaction/compaction/src/index.ts`
- `packages/compaction/compaction/src/types.ts`
- `packages/compaction/compaction/src/tool-pairing.ts`
- `packages/compaction/compaction/src/checkpoint.ts`
- `packages/compaction/compaction/src/brand.ts`
- `packages/compaction/compaction-basic/src/index.ts`
- `packages/compaction/compaction-basic/src/region.ts`
- `packages/compaction/compaction-basic/src/config.ts`
- `packages/compaction/compaction-basic/src/summarizer.ts`
- `packages/compaction/compaction-basic/src/types.ts`
- `packages/compaction/compaction-basic/src/answered-route.ts`
- `packages/compaction/compaction-tool-result-pruner/src/index.ts`
- `packages/compaction/compaction-tool-result-pruner/src/config.ts`
- `packages/compaction/compaction-tool-result-pruner/src/types.ts`
- `packages/llm/token-meter/src/index.ts`
- `packages/llm/token-meter/src/types.ts`
- `packages/llm/token-meter/src/estimate.ts`
- `packages/llm/token-meter/src/usage-projection.ts`
- `packages/core/session/src/types.ts`
- `packages/core/session/src/session.ts`
- `packages/core/session/src/surface.ts`
- `packages/core/system-prompt/src/admission.ts`
- `packages/core/system-prompt/src/projection.ts`
- `packages/core/agent-loop/src/agent.ts`
- `packages/core/agent/src/runtime-types.ts`
- `packages/llm/llm/src/types.ts`
- `packages/llm/llm/src/error.ts`
- `docs/subsystems/compaction.md`
- `docs/subsystems/core.md`
