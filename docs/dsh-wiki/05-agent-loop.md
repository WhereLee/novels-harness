# 05 · Agent Loop：turn/step 生命周期、inbox 与请求组装

> 本页回答：一个 live `Agent` 如何被唤醒、如何把 queued input 变成 turn/step、每一步的 request 从哪里来、取消和失败如何收尾。范围以 `packages/core/agent` 与 `packages/core/agent-loop` 的 .ts 源码为准；Session 事件模型见 [03-session](03-session.md)，工具执行见 [06-tools](06-tools.md)，prompt/context 见 [07-context](07-context.md)，压缩见 [08-compaction](08-compaction.md)。

## 1. 结论摘要

| # | 结论 | 正文证据 |
|---|---|---|
| 1 | `Agent` 是 live face，`AgentHandle` 是创建者持有的生命周期 capability；公开 `AgentStatus` 只有 `idle` / `running`，maintenance 期间仍显示 `idle`。 | §2 |
| 2 | Inbox 有 `next-turn` 与 `next-step` 两个队列；`followup` / `steer` / `inject` 是 `send` 的固定组合；活动已被 abort 后的 waking input 会被改投 `next-turn`。 | §3 |
| 3 | `turn/start` 在第一次 claim 之前写入；第一步从 `next-turn` 取一条，后续 step 只消费 `next-step`；reject 产生无 step 的 `blocked` turn，空的第一步产生无模型调用的 `completed` turn。 | §4.1 |
| 4 | 一个 step 是一次模型请求加它请求的工具批次；工具返回的 `additionalContexts` 进入 `next-step`，`max-tokens` 对 turn 结果是 sticky，`agent/turn-stopping` 只在 turn 即将关闭且 `next-step` 为空时串行触发。 | §4.2 |
| 5 | 请求不是增量拼接的：每一步从 Session surface 重新 `deriveMessages()`；system prompt、runtime context、tool schemas 与 request header 分别由 `systemPrompt`、`ToolStep` 和 `request/header` 事件记录。 | §5 |
| 6 | 流式失败在 abort 时把可见前缀写成带 `interrupted: true` 的 `assistant/message`；没有可保留内容或非 abort 错误写 `assistant/attempt`，再由 `agent/request-error` 决定重试还是失败。 | §6 |
| 7 | turn 失败最终落到结构化的 `turn/end`：`LlmError` 保留 failure facts，其它错误压平成 `UNKNOWN`；abort 使用 `aborted + cause`；`kick()` 在 driver 边界吞掉已报告的异常。 | §6 |
| 8 | 这些组件形成闭环：AgentLoop → Session → SystemPrompt → LLM → Tools → Session；compaction/token-meter 作为旁路观察同一份 Session log。 | §7 |

## 2. Agent handle 与 status

### 2.1 live `Agent` 与 owner `AgentHandle`

`@deepseek-ai/dsh-agent` 把“可被外部调用的 live agent”与“创建者持有的 disposer”分开。`ctx.agents.get(id)` 只返回 `Agent`；`create()` / `resume()` 返回 `AgentHandle`，只有持有者能调用 `dispose()`。注释明确说明：dispose 会停止 loop、等待退出、注销 agent、移除 session、最后 unwind scoped world。

**Evidence** `packages/core/agent/src/index.ts:180-197`

```ts
/**
 * An owned agent plus its disposer, returned by {@link AgentRegistry.create} /
 * {@link AgentRegistry.resume}. The disposer is a CAPABILITY: among consumers,
 * only the holder can tear this agent down. The registered factory provider is
 * also a structural owner because the scoped agent depends on that provider's
 * service API; provider unload stops and drains every live handle it made.
 * `dispose()` stops the loop, awaits its exit, unregisters the agent, removes
 * its session from the store, and finally unwinds its scoped world.
 *
 * `ctx.agents.get(id)` still returns a bare {@link Agent} — the handle is
 * exposed only to the consumer owner that created it; the structural provider
 * reaches the same teardown internally. Config-created agents (the loop's own
 * startup) are owned by the loop fiber and never need a handle.
 */
export interface AgentHandle {
  agent: Agent
  dispose(): Promise<void>
}
```

`Agent` 的 runtime face 提供 `options`、`session`、`model`、`inbox`、`status`、`ctx`，以及 `cancel` / `whenIdle` / `runMaintenance` / `send` / `followup` / `steer` / `inject`。这说明 driver 不是通过一个单独的“run loop”句柄暴露，而是把控制面直接挂在 live Agent 上。

**Evidence** `packages/core/agent/src/runtime-types.ts:190-203`

```ts
declare module './types.ts' {
  interface Agent {
    /** Route fallback and output controls; live accessors apply until the Session records a selection or request. */
    readonly options: AgentOptions
    /** The live session this agent drives; its log is the durable source of truth. */
    readonly session: Session
    /** Agent-owned access to durable model selection for future steps. */
    readonly model: Model
    /** Agent-owned access to durable pending work. */
    readonly inbox: Inbox
    /** The current lifecycle state, mirrored on every `agent/status` transition. */
    readonly status: AgentStatus
    /** Agent-scoped context; its contributions are agent-local, unwind on disposal, and reject registration afterward. */
    readonly ctx: Context
```

### 2.2 只有两个公开状态

`AgentStatus` 只有 `idle` 和 `running`。`idle` 表示没有 driver 在跑；`running` 从 waking input 开始抢占可取消的 pre-step 处理，一直持续到 driver 排空、关闭或 checkpoint turn。dispose 不产生第三个状态，它只是把 agent 从注册表移除。

**Evidence** `packages/core/agent/src/runtime-types.ts:129-136`

```ts
/**
 * An agent's lifecycle state, emitted on every transition as `agent/status`:
 * `idle` means no driver is active; `running` begins when waking input starts
 * cancellable pre-step processing and lasts while the driver drains, closes,
 * or checkpoints turns. Disposal removes the agent from its registry;
 * it is not a third observable status.
 */
export type AgentStatus = 'idle' | 'running'
```

具体 driver 的 `status` getter 把 `maintenance` 也视为 `idle`，只有 `running` phase 才是 `running`。`setPhase()` 只在状态真正变化时 emit `agent/status`。

**Evidence** `packages/core/agent-loop/src/agent.ts:154-166`

```ts
  get status(): AgentStatus {
    return this.phase.kind === 'idle' || this.phase.kind === 'maintenance' ? 'idle' : 'running'
  }

  /** Commit a phase and publish its externally visible status transition. */
  private setPhase(next: Phase): void {
    const previousStatus = this.status
    this.phase = next
    const status = this.status
    if (status !== previousStatus) {
      this.dispatch.emit('agent/status', { status })
    }
  }
```

### 2.3 `runMaintenance()` 与 `whenIdle()`

`runMaintenance()` 只能从真正的 idle phase 进入；它同步抢占 phase，把 `activityDone` 指向 maintenance 的完成 promise。maintenance 期间 status 仍是 `idle`，后来的 waking input 留在 inbox，等 maintenance 结束后再决定是否唤醒。manual compaction 就依赖这个入口。

**Evidence** `packages/core/agent-loop/src/agent.ts:200-219`

```ts
  runMaintenance<T>(job: (signal: AbortSignal) => Promise<T>): Promise<T> {
    if (this.phase.kind !== 'idle') throw new Error(`agent "${this.id}" already has active work`)
    const done = Promise.withResolvers<void>()
    const maintenance: Phase = {
      kind: 'maintenance',
      abort: new AbortController(),
      lastTurn: this.phase.lastTurn,
      wakeRequested: false,
    }
    this.setPhase(maintenance)
    this.activityDone = done.promise
    return (async () => {
      try {
        return await job(maintenance.abort.signal)
      } finally {
        this.setPhase({ kind: 'idle', lastTurn: maintenance.lastTurn })
        const cause = abortedCancelCause(maintenance.abort.signal)
        if (cause?.kind !== 'disposed' && maintenance.wakeRequested && this.inbox.hasPending) this.wakeDriver()
        done.resolve()
      }
```

`whenIdle()` 在一个循环里反复读取 `activityDone`，因此它跟随“观察到的 driver 退休前启动的替代工作”，而不是只等待某一个 message 的结算。

**Evidence** `packages/core/agent-loop/src/agent.ts:256-261`

```ts
  async whenIdle(): Promise<void> {
    let activity: Promise<void>
    do {
      await (activity = this.activityDone)
    } while (activity !== this.activityDone)
  }
```

## 3. Inbox：followup / steer / inject

### 3.1 两个队列

`InboxTarget` 只有 `next-turn` 和 `next-step`。`nextTurn` 的注释是“等待各自 turn 的 prompt”，`nextStep` 的注释是“等待下一个 step 边界的 input”。

**Evidence** `packages/core/agent/src/types.ts:39-46`

```ts
/** One of the two ordered pending-message lists owned by an agent. */
export type InboxTarget = 'next-turn' | 'next-step'

/** Complete pending Inbox value reconstructed from durable splices. */
export interface InboxState {
  readonly 'next-turn': readonly UserMessage[]
  readonly 'next-step': readonly UserMessage[]
}
```

`ReactLoopInbox` 从 projection 读取队列；`nextTurn` / `nextStep` 只是只读视图，真正的插入、替换、删除都通过 durable splice 记录。

**Evidence** `packages/core/agent-loop/src/inbox.ts:148-156`

```ts
  /** Prompts awaiting individual turns. */
  get nextTurn(): readonly UserMessage[] {
    return this.readState().queues['next-turn']
  }

  /** Input awaiting the next step boundary. */
  get nextStep(): readonly UserMessage[] {
    return this.readState().queues['next-step']
  }
```

### 3.2 `send()` 与三个固定组合

`send(message, target, wakeup)` 先判断：如果这次投递会唤醒、当前 phase 不是 idle、且当前 abort signal 已经 aborted，那么 waking input 不能加入已经中止的活动，target 被改成 `next-turn`。这个分类在插入 inbox 之前捕获，避免插入触发的 reentrant cancel 改判。之后它执行 splice；若 `wakeup` 为真则 `wakeDriver()`。

**Evidence** `packages/core/agent-loop/src/agent.ts:168-187`

```ts
  send(message: UserMessage, target: InboxTarget, wakeup: boolean): void {
    // Waking input cannot join an aborted activity, so it starts the next turn.
    // Captured before the insertion so a reentrant cancel from a splice observer cannot reclassify it.
    const wakingAfterAbort = wakeup && this.phase.kind !== 'idle' && this.phase.abort.signal.aborted
    const resolvedTarget = wakingAfterAbort ? 'next-turn' : target
    this.inbox.splice(resolvedTarget, Infinity, 0, [message])
    if (wakeup) this.wakeDriver(wakingAfterAbort)
  }

  followup(input: UserMessage): void {
    this.send(input, 'next-turn', true)
  }

  steer(input: UserMessage): void {
    this.send(input, 'next-step', true)
  }

  inject(input: UserMessage): void {
    this.send(input, 'next-step', false)
  }
```

因此三者的语义分别是：

- `followup`：投 `next-turn` 并唤醒；它成为自己 turn 的普通 prompt。
- `steer`：投 `next-step` 并唤醒；idle 时开启一个 turn，running 时在当前 turn 的下一个 step 边界消费。
- `inject`：投 `next-step` 但不唤醒；idle 时一直挂在队列里，直到后续 `followup` 或 `steer` 唤醒。

### 3.3 claim：一个 step 消费哪些消息

`claim(target, turn)` 先取走整个 `next-step` 队列，再在 `target === 'next-turn'` 时追加 `next-turn` 队首的一条。也就是说：`next-step` 每步全部消费，`next-turn` 每次只消费一条（一个 turn 的首个 step）。

**Evidence** `packages/core/agent-loop/src/inbox.ts:201-207`

```ts
  claim(target: InboxTarget, turn: number): UserMessage[] {
    this.claimDiscarded = false
    const claimed = this.mutate('next-step', 0, this.nextStep.length, [], false)
    if (target === 'next-turn') claimed.push(...this.mutate('next-turn', 0, 1, [], false))
    for (const message of claimed) this.dispatch.emit('agent/inbox/claimed', { message, turn })
    return claimed
  }
```

claim 的 removal 没有 `outcome: 'canceled'`，所以 projection 会把被移除的消息记到 `claim.pending`。`step/start` 会把 `pending` 清空；`turn/end` 只有在 reason 是 `interrupted` 时才把 pending 保留为 `interrupted`，否则丢弃。这解释了为什么一个被 reject 的 step 所 claim 的消息不会重新入队。

**Evidence** `packages/core/agent-loop/src/inbox.ts:101-118`

```ts
  apply(state: InboxProjectionState, event): InboxProjectionState {
    switch (event.type) {
      case 'agent/inbox/spliced':
        return foldInboxSplice(state, event)
      case 'step/start':
        if (state.claim.pending.length === 0) return state
        return { ...state, claim: { ...state.claim, pending: [] } }
      case 'turn/end': {
        const { pending, interrupted } = state.claim
        if (pending.length === 0 && interrupted.length === 0) return state
        return { ...state, claim: { pending: [], interrupted: event.data.reason.kind === 'interrupted' ? pending : [] } }
      }
      case 'session/end-seed': {
        // A fork inherits its parent's queue, never a claim the parent's turn left unopened.
        const { pending, interrupted } = state.claim
        if (event.data.inherited !== true || (pending.length === 0 && interrupted.length === 0)) return state
        return { ...state, claim: { pending: [], interrupted: [] } }
      }
    }
  }
```

失败路径会调用 `returnClaims()`：在 `turn/end` 结算 claim 之前，把未开启 step 的 `pending` 批量放回 `next-turn` 队首；`restoreInterrupted()` 则在 resume 时恢复上一个中断 turn 留下的 claim。

**Evidence** `packages/core/agent-loop/src/inbox.ts:164-180`

```ts
  returnClaims(): void {
    if (!this.claimDiscarded) this.returnClaim('pending')
  }

  /** Return the claim an interrupted turn left for an unopened step; a no-op after a completed turn. */
  restoreInterrupted(): void {
    this.returnClaim('interrupted')
  }

  /** Prepend one claim list in order, skipping any occurrence already queued. */
  private returnClaim(source: keyof InboxProjectionState['claim']): void {
    const state = this.readState()
    const claims = state.claim[source]
    if (claims.length === 0) return
    const queued = new Set([...state.queues['next-turn'], ...state.queues['next-step']].map(message => message.id))
    this.splice('next-turn', 0, 0, claims.filter(message => !queued.has(message.id)))
  }
```

`clear()` 会设置 `claimDiscarded = true`，然后先清 `next-step` 再清 `next-turn`；这保证 cancelled splice 的 outcome 是 `canceled`，并让后续 `returnClaims()` 不再把已丢弃的批次放回。

**Evidence** `packages/core/agent-loop/src/inbox.ts:182-193`

```ts
  /** Whether either pending-message list contains work. */
  get hasPending(): boolean {
    const { queues } = this.readState()
    return queues['next-turn'].length > 0 || queues['next-step'].length > 0
  }

  /** Durably cancel all pending input, clearing next-step before next-turn. */
  clear(): void {
    this.claimDiscarded = true
    this.splice('next-step', 0, this.nextStep.length, [])
    this.splice('next-turn', 0, this.nextTurn.length, [])
  }
```

### 3.4 cancel 与 wake 的相互作用

`cancel(cause, options)` 先清 inbox（除非 `keepInbox`），然后在 `finally` 中 abort 当前 phase 的 controller；即使清队列写失败，abort 仍会执行。若 phase 不是 idle，`keepInbox` 为假时还会把 `wakeRequested` 清零。`abort(cause)` 的 cause 就是调用者传入的对象，后续从 signal 读取。

**Evidence** `packages/core/agent-loop/src/agent.ts:189-199`

```ts
  cancel(cause: AgentCancelCause, options: CancelOptions = {}): void {
    try {
      if (!options.keepInbox) this.inbox.clear()
    } finally {
      // Queue persistence must not prevent cancellation of admitted work.
      if (this.phase.kind !== 'idle') {
        if (!options.keepInbox) this.phase.wakeRequested = false
        this.phase.abort.abort(cause)
      }
    }
  }
```

`wakeDriver()` 的行为取决于当前 phase：

- 如果 lifetime 已 abort，直接返回。
- 如果 phase 不是 idle：maintenance 或 `wakeAfterAbort` 会把 `wakeRequested` 置为 latched；普通 live driver 不 latch，因为它会自己 claim 队列。
- 如果 phase 是 idle：同步把 phase 切到 `running`，创建新的 AbortController，设 `turn = lastTurn`、`step = 0`，然后通过 `ctx.agents.withInitiator(this, ...)` 启动 `kick()`。

**Evidence** `packages/core/agent-loop/src/agent.ts:232-243`

```ts
  private wakeDriver(wakeAfterAbort = false): void {
    if (this.lifetimeSignal.aborted) return
    if (this.phase.kind !== 'idle') {
      // Maintenance and aborted drivers cannot deliver the wake: latch it for
      // replay at convergence. Live drivers claim queued work themselves;
      // disposal never latches, so teardown waits on no model turn.
      const reason = abortedCancelCause(this.phase.abort.signal)
      if (reason?.kind !== 'disposed' && (this.phase.kind === 'maintenance' || wakeAfterAbort)) {
        this.phase.wakeRequested = true
      }
      return
    }
```

**Evidence** `packages/core/agent-loop/src/agent.ts:244-254`

```ts
    const driver = Promise.withResolvers<void>()
    this.activityDone = driver.promise
    this.setPhase({
      kind: 'running',
      abort: new AbortController(),
      turn: this.phase.lastTurn,
      step: 0,
      wakeRequested: false,
    })
    this.loopCtx.agents.withInitiator(this, () => this.kick()).then(driver.resolve, driver.reject)
  }
```

## 4. turn/step 状态机

### 4.1 phase 与 turn 的开启

driver 内部只有三个 phase：`idle`（记录 `lastTurn`）、`maintenance`（abort controller + lastTurn + wakeRequested）、`running`（abort controller + turn + step + wakeRequested）。

**Evidence** `packages/core/agent-loop/src/agent.ts:52-62`

```ts
type Phase =
  | { kind: 'idle'; lastTurn: number }
  | {
    kind: 'maintenance'
    abort: AbortController
    lastTurn: number
    wakeRequested: boolean
  }
  | { kind: 'running'; abort: AbortController; turn: number; step: number; wakeRequested: boolean }
```

`turn()` 首先要求 phase 是 `running`，检查 signal，然后 `session.append('turn/start', { turn })`，其中 `turn = phase.turn + 1`。turn 号在 claim 之前就写进日志，因此“打开 turn 但没有 step”的边界是可记录的。

**Evidence** `packages/core/agent-loop/src/agent.ts:314-328`

```ts
  /** Open one turn before claiming its first proposed step. */
  private async turn(): Promise<boolean> {
    if (this.phase.kind !== 'running') {
      this.throwError(new Error(`agent "${this.id}": turn without driver reservation`))
    }
    const phase = this.phase
    const { signal } = phase.abort
    signal.throwIfAborted()
    const turn = phase.turn + 1
    try {
      this.session.append('turn/start', { turn })
    } catch (error: unknown) {
      this.throwError(error)
    }
    phase.turn = turn
```

### 4.2 一个 turn 的 step 循环

turn 内的 `target` 从 `next-turn` 开始；循环每次先 `preStep(target, { turn, step })`：

- `decision.kind === 'reject'`：`turnEnds = { kind: 'blocked' }`，直接返回 false，不写 `step/start`。
- 如果前一步已经给出 `turnEnds`，而这次 claim 的 `decision.messages` 为空，直接 break，不再发一个空的模型请求。
- 如果这是 turn 的第一步（`phase.step === 0`）且消息为空，`turnEnds = { kind: 'completed' }`，返回 false。这对应“waking input 被清掉，但 turn 边界仍成立”的情况。

**Evidence** `packages/core/agent-loop/src/agent.ts:329-346`

```ts
    let turnEnds: TurnEndReason | null = null
    let target: InboxTarget = 'next-turn'
    try {
      while (true) {
        signal.throwIfAborted()
        const step = phase.step + 1
        const decision = await this.preStep(target, { turn, step })
        if (decision.kind === 'reject') {
          turnEnds = { kind: 'blocked' }
          return false
        }
        if (turnEnds && decision.messages.length === 0) break
        // A removed waking message or an enter decision rewritten to empty
        // still owns the initial turn boundary, but it spends no model call.
        if (phase.step === 0 && decision.messages.length === 0) {
          turnEnds = { kind: 'completed' }
          return false
        }
```

进入 step 时写 `step/start`，创建一个只观察本 step 的 `ToolCallRecovery`，然后调用 `step(decision)`。`step()` 返回 `StepEndReason | null`：`completed` / `max-tokens` 表示本 step 结束了 turn 的模型侧工作，`null` 表示工具调用继续 turn。`max-tokens` 是 sticky 的，后续正常完成的 step 不能把它降级为 `completed`。

**Evidence** `packages/core/agent-loop/src/agent.ts:347-360`

```ts
        signal.throwIfAborted()
        this.session.append('step/start', { turn, step })
        phase.step = step
        const toolRecovery = new ToolCallRecovery()
        const stopRecovery = this.ctx.on('session/event', (session, event) => {
          if (session === this.session) toolRecovery.observe(event)
        })
        try {
          // max-tokens is sticky: once any step hits the ceiling, later steps
          // that complete normally must not downgrade the turn outcome.
          const stepEnd = await this.step(decision)
          // max-tokens stays sticky: a later completed step must not
          // downgrade the turn outcome.
          if (turnEnds === null || turnEnds.kind !== 'max-tokens') turnEnds = stepEnd
```

如果 `step()` 抛错，turn 层会在 `step/end` 之前把 `ToolCallRecovery` 收集到的 synthetic `tool/result` 写入 Session；如果这些结果也写不进去，原始错误与恢复错误合并为 `AggregateError`。`step/end` 在 `finally` 中总是写入。

**Evidence** `packages/core/agent-loop/src/agent.ts:361-376`

```ts
        } catch (error: unknown) {
          try {
            for (const event of toolRecovery.results()) {
              this.session.append('tool/result', event.data, {
                surfaceOp: 'append',
                ...event.sourceEventSeqs === undefined ? {} : { sourceEventSeqs: event.sourceEventSeqs },
              })
            }
          } catch (recoveryError: unknown) {
            throw new AggregateError([error, recoveryError], 'Step failed and its pending tool results could not be recorded', { cause: error })
          }
          throw error
        } finally {
          stopRecovery()
          this.session.append('step/end', { turn, step })
        }
```

step 之后，只有“本 step 已经结束 turn 模型侧工作”且 `next-step` 为空时，才串行触发 `agent/turn-stopping`；监听者可以在这时 `steer()`，然后循环重新检查 `next-step`。如果 `next-step` 仍为空则 break；否则下一轮 target 变成 `next-step`。

**Evidence** `packages/core/agent-loop/src/agent.ts:377-384`

```ts
        signal.throwIfAborted()
        if (turnEnds && this.inbox.nextStep.length === 0) {
          await this.dispatch.serial('agent/turn-stopping', { turn, signal })
          signal.throwIfAborted()
        }
        if (turnEnds && this.inbox.nextStep.length === 0) break
        target = 'next-step'
```

### 4.3 turn 的失败、abort 与关闭

`turn()` 的 catch 先判断 signal 是否 abort：如果 `abortedCancelCause(signal)` 返回 cause，就把 turn 记为 `{ kind: 'aborted', reason }`；否则把错误转成 `{ kind: 'error', error }`。`LlmError` 保留 `failure`；其它错误用 `errorChain(error)` 压平并把 code 设为 `UNKNOWN`。

**Evidence** `packages/core/agent-loop/src/agent.ts:385-397`

```ts
    } catch (error: unknown) {
      // A cause is present exactly while the signal is aborted.
      const cause = abortedCancelCause(signal)
      // Every failure is structured: an `LlmError` keeps its facts, and
      // anything else flattens to `errorChain` text under the `UNKNOWN` code.
      turnEnds = cause === undefined
        ? {
          kind: 'error',
          error: error instanceof LlmError
            ? error.failure
            : { message: errorChain(error), code: 'UNKNOWN' },
        }
        : { kind: 'aborted', reason: cause }
```

在 `turn/end` 结算 claim 之前，driver 调用 `inbox.returnClaims()`，把未开启 step 的 claim 放回 `next-turn`。如果放回失败，`throwError(returnError)` 会覆盖原错误（原错误已经写进 `turn/end`）。如果是 abort，则重新抛出原错误；否则通过 `throwError` 报告并抛出。`turn/end` 在 `finally` 中必定尝试写入。

**Evidence** `packages/core/agent-loop/src/agent.ts:398-414`

```ts
      // Before `turn/end` settles the claim, the inbox returns it unless the queue was cleared.
      try {
        this.inbox.returnClaims()
      } catch (returnError: unknown) {
        // kick() contains only reported failures; the original error is in `turn/end`.
        this.throwError(returnError)
      }
      if (cause !== undefined) throw error
      this.throwError(error)
    } finally {
      try {
        // oxlint-disable-next-line typescript/no-non-null-assertion -- every exit assigns a turn ending
        this.session.append('turn/end', { turn, reason: turnEnds! })
      } catch (error: unknown) {
        this.throwError(error)
      }
    }
```

turn 关闭后，如果 inbox 仍有 pending，driver 不退出：它换一个新的 AbortController、清掉旧 latch、把 `step` 归零，然后返回 true，让 `kick()` 的 `while (await this.turn()) {}` 继续下一 turn。没有 pending 才返回 false。

**Evidence** `packages/core/agent-loop/src/agent.ts:415-420`

```ts
    if (!this.inbox.hasPending) return false
    phase.abort = new AbortController()
    // A fresh controller makes a latch set on the old one stale: the live driver claims the queue itself.
    phase.wakeRequested = false
    phase.step = 0
    return true
```

`kick()` 负责 driver 边界：循环调用 `turn()`，catch 只做 containment，finally 在 phase 仍是 `running` 时切回 `idle`，如果期间有 `wakeRequested` 且 inbox 有 pending，再启动下一轮 driver。因此上层看到的错误已经被 `agent/error` 报告过，driver 本身不会把异常泄漏到 unhandled promise。

**Evidence** `packages/core/agent-loop/src/agent.ts:271-284`

```ts
  private async kick(): Promise<void> {
    try {
      while (await this.turn()) {}
    } catch (_error) {
      // Reported failures and cancellation are contained at the driver boundary.
    } finally {
      /* v8 ignore next -- kick owns a running phase until this driver boundary */
      if (this.phase.kind === 'running') {
        const { turn, wakeRequested } = this.phase
        this.setPhase({ kind: 'idle', lastTurn: turn })
        if (wakeRequested && this.inbox.hasPending) this.wakeDriver()
      }
    }
  }
```

### 4.4 `preStep()`：先组装，再交给插件决定

`preStep()` 的顺序是：claim inbox → 读取当前 model selection → `ToolStep.capture()` 固定本 step 的工具声明 → `systemPrompt.assemble()` 组装 sections/contexts/tools → 检查 signal → 执行 `agent/pre-step` waterfall。默认的 `next()` 渲染 context sections，调用 `runtimeContext.project()`，把 runtime-context message 追加到 claimed 后面。

**Evidence** `packages/core/agent-loop/src/agent.ts:286-297`

```ts
  private async preStep(target: InboxTarget, position: { turn: number; step: number }): Promise<PreparedStep> {
    /* v8 ignore next -- private callers establish the running phase before proposing a step */
    if (this.phase.kind !== 'running') throw new Error(`agent "${this.id}": pre-step outside running phase`)
    const signal = this.phase.abort.signal
    const claimed = this.inbox.claim(target, position.turn)
    const selection = this.model.current()
    if (selection === undefined) {
      throw new Error(`agent "${this.id}" has no provider/model: set AgentOptions.provider and AgentOptions.model or record a model selection`)
    }
    const toolStep = ToolStep.capture(this.loopCtx.tools, this)
    const assembly = await this.loopCtx.systemPrompt.assemble({ ...assembleContextFor(this, signal), modelSelection: selection, toolStep })
    signal.throwIfAborted()
```

**Evidence** `packages/core/agent-loop/src/agent.ts:298-311`

```ts
    const decision = await this.dispatch.waterfall(
      'agent/pre-step', { messages: claimed, ...position, signal, modelSelection: selection },
      (): Promise<PreStepDecision> => {
        const sections = renderContextSections(assembly)
        const context = this.runtimeContext.project(sections)
        return Promise.resolve<PreStepDecision>({
          kind: 'enter',
          messages: context === undefined ? claimed : [...claimed, context],
        })
      },
    )
    signal.throwIfAborted()
    if (decision.kind === 'reject') return decision
    return { ...decision, assembly, selection, toolStep }
  }
```

`assembleContextFor(agent, signal)` 把 `agent`、`session`、`scope` 三者同时设置，防止 agent-scoped prompt/tool contribution 被漏掉；`modelSelection` 和 `toolStep` 是额外的装配字段。

**Evidence** `packages/core/agent/src/dispatch.ts:174-176`

```ts
export function assembleContextFor(agent: Agent, signal?: AbortSignal): AssembleContext {
  return { agent, session: agent.session, scope: agent, ...signal === undefined ? {} : { signal } }
}
```

## 5. step：一次模型请求与工具批次

### 5.1 step 的请求前刷新

`step()` 在每次 attempt（包括 `agent/request-error` 触发的 retry）都重新 `prepareRequest()`；然后用同一个已接受的 `assembly` 调用 `systemPrompt.refreshContext()`，只刷新 runtime context providers，再重新渲染 sections、project runtime context。**sections、tools、variables 保留已接受的 assembly，不会在 retry 时重新跑 provider 或 waterfall。**

**Evidence** `packages/core/agent-loop/src/agent.ts:423-438`

```ts
  private async step(decision: Extract<PreparedStep, { kind: 'enter' }>): Promise<StepEndReason | null> {
    /* v8 ignore next -- private callers establish the running phase before executing a step */
    if (this.phase.kind !== 'running') throw new Error(`agent "${this.id}": step outside running phase`)
    const { turn, step, abort: { signal } } = this.phase
    signal.throwIfAborted()

    const { assembly } = decision
    let firstAttempt = true
    while (true) {
      const { config, preparedCall } = await this.prepareRequest(turn, step, decision.selection, signal)
      const currentContext = this.loopCtx.systemPrompt.refreshContext(assembly, {
        ...assembleContextFor(this, signal), modelSelection: decision.selection,
      })
      const sections = renderContextSections(currentContext)
      const context = this.runtimeContext.project(sections)
      signal.throwIfAborted()
```

`systemUpdates(!firstAttempt)` 决定写哪些 `system/message`：第一次 attempt 写全部 admission delta；retry 只写 compaction 造成的 rebuild。随后如果是第一次 attempt，就按 `decision.messages` 顺序写 user messages；遇到 `source.kind === 'runtime-context'` 的占位消息时，改为写入刚刷新出来的 `context`，确保同一 step 只有一个最新的 runtime snapshot。

**Evidence** `packages/core/agent-loop/src/agent.ts:440-459`

```ts
      let contextAdmitted = false
      // A retry writes only the rebuild that an intervening compaction requires.
      for (const { message, intent } of assembly.systemUpdates(!firstAttempt)) {
        this.session.append('system/message', { turn, step, message }, intent)
      }
      if (firstAttempt) {
        for (const message of decision.messages) {
          if (message.source.kind === 'runtime-context') {
            if (context !== undefined && !contextAdmitted) {
              this.session.append('user/message', context, { surfaceOp: 'append' })
              contextAdmitted = true
            }
          } else {
            this.session.append('user/message', message, { surfaceOp: 'append' })
          }
        }
      }
      if (context !== undefined && !contextAdmitted) {
        this.session.append('user/message', context, { surfaceOp: 'append' })
      }
```

### 5.2 请求的建立与流式

`buildRequest()` 先用 `canonicalHeader({ config, adapterDefaults?, tools? })` 生成 header，然后按情况写 `request/header`：

- 第一次：reason 是 `initial`（之前没有 header）或 `resume`（已有历史）；`startsSeries` 可附带。
- 后续 header 变化：reason 是 `change`；`startsSeries` 可附带。
- header 不变但 `startsSeries`：reason 是 `series`。

如果 baseline header 存在且本次 header 发生变化，还会比较工具名集合：新增/移除的工具写成一条 `developer/message`，其中 additions 带 `headerSeq`。

**Evidence** `packages/core/agent-loop/src/agent.ts:648-664`

```ts
    const header = canonicalHeader({
      config,
      ...preparedCall === undefined ? {} : { adapterDefaults: preparedCall.adapterDefaults },
      ...tools.length > 0 ? { tools } : {},
    })
    const baseline = this.session.requestHeader()
    const startsSeries = startsRequestSeries
      || this.requestSurfaceGeneration !== surfaceGeneration
    let headerSeq: SessionSeq | undefined
    if (!this.requestHeaderLogged) {
      // Compaction during the first resumed pre-step must still mark a new series.
      headerSeq = this.session.append('request/header', {
        header,
        reason: baseline === undefined ? 'initial' : 'resume',
        ...startsSeries ? { startsSeries: true } : {},
      }).seq
      this.requestHeaderLogged = true
```

**Evidence** `packages/core/agent-loop/src/agent.ts:665-673`

```ts
    } else if (baseline === undefined || !headerEquals(baseline, header)) {
      headerSeq = this.session.append('request/header', {
        header,
        reason: 'change',
        ...startsSeries ? { startsSeries: true } : {},
      }).seq
    } else if (startsSeries) {
      this.session.append('request/header', { header, reason: 'series' })
    }
```

随后比较 baseline 与当前 tool names，写 `developer/message`：

**Evidence** `packages/core/agent-loop/src/agent.ts:674-688`

```ts
    if (baseline !== undefined && headerSeq !== undefined) {
      const previousNames = new Set(baseline.tools?.map(tool => tool.name))
      const currentNames = new Set(tools.map(tool => tool.name))
      const additions = tools.filter(tool => !previousNames.has(tool.name))
        .map(tool => ({ type: 'tool-addition' as const, toolName: tool.name }))
      const removals = (baseline.tools ?? []).filter(tool => !currentNames.has(tool.name))
        .map(tool => ({ type: 'tool-removal' as const, toolName: tool.name }))
      if (additions.length > 0 || removals.length > 0) {
        session.append('developer/message', {
          ...position,
          message: createDeveloperMessage({ source: { kind: 'tool-registry' }, content: [...additions, ...removals] }),
          ...additions.length > 0 ? { headerSeq } : {},
        }, { surfaceOp: 'append' })
      }
    }
```

`request/context` 只在 provider、model、contextWindow 或 systemPromptUpdate 变化时写。它不参与请求重建，也不参与 header equality；它是 route metadata。

**Evidence** `packages/core/agent-loop/src/agent.ts:690-705`

```ts
    const contextWindow = preparedCall?.context?.contextWindow
    const systemPromptUpdate = preparedCall?.systemPromptUpdate
    const requestContext: RequestContext = {
      provider: config.provider,
      model: config.model,
      ...contextWindow === undefined ? {} : { contextWindow },
      ...systemPromptUpdate === undefined ? {} : { systemPromptUpdate },
    }
    const previousContext = session.requestContext()
    if (previousContext?.provider !== requestContext.provider
      || previousContext.model !== requestContext.model
      || previousContext.contextWindow !== requestContext.contextWindow
      || previousContext.systemPromptUpdate !== requestContext.systemPromptUpdate) {
      session.append('request/context', requestContext)
    }
```

真正的 messages 来自 `session.deriveMessages()`：它按 surface 顺序投影所有 message-producing 事件（system、developer、user、assistant、tool/result），compaction 的 `replace` 已经在这个 surface 里生效。loop 在请求边界把消息 deep-freeze，避免下游修改历史；请求对象本身也冻结，并携带 `toolHistory`、tools、sessionId、signal。

**Evidence** `packages/core/agent-loop/src/agent.ts:708-725`

```ts
    // canonicalHeader is shallow; append logs a detached snapshot, not these local values.
    deepFreeze(header)
    const boundaryMessages = session.deriveMessages()
    for (const message of boundaryMessages) {
      if (this.frozenMessages.has(message)) continue
      deepFreeze(message)
      this.frozenMessages.add(message)
    }
    Object.freeze(boundaryMessages)
    const request = markAgentLoopRequest(Object.freeze({
      ...header.config,
      messages: boundaryMessages,
      toolHistory: session.toolHistory(),
      ...header.tools !== undefined ? { tools: header.tools } : {},
      sessionId: this.session.id,
      signal,
    }))
    return request
```

`Session.deriveMessages()` 的契约是把 surface 当作唯一历史来源：后续 append 不会改变调用者已拿到的数组，消息对象是共享且 deep-frozen 的。

**Evidence** `packages/core/session/src/session.ts:205-223`

```ts
  /**
   * Derive the LLM message history by walking the ordered sequences of
   * message-producing events maintained by `surfaceOp` markers. The
   * surface is the single source of derived history: every message-producing
   * append records its `surfaceOp`, so a raw event with no marker (a chunk,
   * a turn boundary) is correctly absent, and a compaction `replace` deletes
   * the shadowed nodes from the derivation. The projection rules are
   * {@link deriveEventMessage}, with logged message projections applied
   * without changing node membership or message identity.
   *
   * CACHED: pure tail growth costs O(new nodes); a replacement or message projection
   * ({@link SessionSurface.contentGeneration}) rebuilds. The returned array is
   * a fresh snapshot per call (later appends never grow an array a caller
   * already holds); the `Message` objects in it are SHARED and **deep-frozen**.
   * Unchanged content reuses frozen event data; projected blocks are frozen
   * derived copies. Consumers cannot mutate the log through either form.
   * @returns a fresh array of the shared, frozen derived history.
   */
  deriveMessages(): Message[]
```

### 5.3 request config：selection 固定，插件只能改 controls

`prepareRequest()` 从 `session.requestHeader()` 折叠出上一次的 controls，剔除 provider/model/reasoningEffort，再把当前 `selection` 合进去，形成 deep-frozen 的 `seedConfig`。`agent/request` waterfall 可以替换 controls，但**不能改 provider、model、reasoningEffort**；改了会直接抛错。之后 `llm.prepareCall()` 解析 adapter registration，物化 adapter defaults；若中间件提供未注册 route，`NO_ADAPTER` 会回退到 proposed config。

**Evidence** `packages/core/agent-loop/src/agent.ts:603-622`

```ts
    // A loop instance seeds output controls from its options until it logs its
    // own header; later steps re-resolve marked defaults.
    const maxTokens = this.options.maxTokens
    const persisted: Partial<LlmCallConfig> = this.requestHeaderLogged
      // oxlint-disable-next-line typescript/no-non-null-assertion -- the instance logged the header it now folds
      ? requestProposal(session.requestHeader()!)
      : maxTokens === undefined ? {} : { maxTokens }
    const { provider: _provider, model: _model, reasoningEffort: _effort, ...controls } = persisted
    const seedConfig = deepFreeze(structuredClone({ ...controls, ...selection }))
    const proposedConfig = await this.dispatch.waterfall(
      'agent/request', { turn, step, signal },
      () => Promise.resolve(seedConfig),
    )
    signal.throwIfAborted()
    if (proposedConfig.provider !== selection.provider || proposedConfig.model !== selection.model) {
      throw new Error(`agent "${this.id}": agent/request proposed "${proposedConfig.provider}/${proposedConfig.model}" after step preparation fixed "${selection.provider}/${selection.model}"; use agent.model.select() before step preparation`)
    }
    if (proposedConfig.reasoningEffort !== selection.reasoningEffort) {
      throw new Error(`agent "${this.id}": agent/request proposed reasoning effort "${proposedConfig.reasoningEffort ?? 'adapter default'}" after step preparation fixed "${selection.reasoningEffort ?? 'adapter default'}"; use agent.model.select() before step preparation`)
    }
```

**Evidence** `packages/core/agent-loop/src/agent.ts:623-635`

```ts
    let config: LlmCallConfig
    let preparedCall: PreparedLlmCall | undefined
    try {
      preparedCall = await this.loopCtx.llm.prepareCall(proposedConfig, signal)
      config = preparedCall.config
    } catch (error: unknown) {
      // Middleware may serve an unregistered route; terminal dispatch still requires an adapter.
      if (!(error instanceof LlmError) || error.code !== 'NO_ADAPTER') throw error
      config = proposedConfig
    }
    signal.throwIfAborted()
    return { config, ...preparedCall === undefined ? {} : { preparedCall } }
  }
```

`agent/request` 本身在事件文档里已标记 deprecated：新的 model/effort 选择应通过 `agent.model.select()` 在 step preparation 之前完成。

**Evidence** `packages/core/agent/src/runtime-types.ts:352-374`

```ts
    /**
     * Replace the frozen call configuration. `await next()` yields the config
     * the machine would use (the step's model selection with agent options on
     * the first request, the logged header's controls afterwards); a
     * replacement may adjust controls but must keep the provider, model, and
     * reasoning effort selection. On step admission,
     * this runs after assembly and `step/start`, before the system prompt and
     * accepted user batch are committed. Cancellation here or during subsequent
     * `prepareCall()` resolution commits neither. The prepared call capability
     * governs prompt admission. Model-visible content must use logged channels;
     * this waterfall cannot mutate messages.
     * @deprecated Retained for existing listeners; do not add new listeners.
     * Use agent.model.select() before step preparation for model and reasoning
     * choices, and AgentOptions.maxTokens for the output cap. Other per-request
     * control overrides have no replacement API.
```

### 5.4 tool schemas：step 声明集合

`ToolStep.capture()` 在 pre-step 一开始就固定本 step 的 root entries。`systemPrompt.tools()` provider 读取 `toolStep.declarations`，生成 `ToolSchema[]` 和 `knownNames`；`systemPrompt.assemble()` 再按 `toolOrder` 或字典序排序。因此模型在 step 中看到的工具集合，不会因为模型响应期间 registry 变化而漂移；变化从下一个 step 生效。

**Evidence** `packages/core/tools/src/step.ts:30-37`

```ts
  static capture(tools: Pick<ToolRegistry, 'getAll'>, agent: Agent): ToolStep {
    return new ToolStep(agent, resolveToolList(tools.getAll(agent)))
  }

  /** Declared root entries in declaration order. */
  get declarations(): readonly ToolDefinition[] {
    return [...this.entries.values()]
  }
```

**Evidence** `packages/core/tools/src/index.ts:143-153`

```ts
  constructor(ctx: Context) {
    super(ctx, 'tools')
    ctx.systemPrompt.tools(({ scope, toolStep }) => {
      const declared = toolStep !== undefined && toolStep.agent === scope
        ? toolStep.declarations
        : this.getAll(scope)
      return {
        schemas: declared.map(definition => projectToolSchema(definition, false)),
        knownNames: [...new Set([...declared.map(definition => definition.name), ...this.names(scope).known])],
      }
    })
  }
```

## 6. 失败、取消与中断流

### 6.1 abort cause 的规范化

`abortedCancelCause(signal)` 只在 signal 已 abort 时读取 `signal.reason`，并且只复制 `turn/end` 需要的字段：`user`、`parent`、`disposed` 原样保留 kind；`hook` 保留 reason；未知 kind 用 `assertNever`。这样避免把 Node fetch 后来附加的 `stack` 等不可序列化字段写进 Session。

**Evidence** `packages/core/agent-loop/src/agent.ts:93-108`

```ts
function abortedCancelCause(signal: AbortSignal): AgentCancelCause | undefined {
  if (!signal.aborted) return undefined
  // `cancel()` is the only aborter of the signals this loop owns.
  const cause = signal.reason as AgentCancelCause
  switch (cause.kind) {
    case 'user':
    case 'parent':
    case 'disposed':
      return { kind: cause.kind }
    case 'hook':
      return { kind: 'hook', reason: cause.reason }
    /* v8 ignore next -- cancel accepts the closed AgentCancelCause union */
    default:
      return assertNever(cause)
  }
}
```

`AgentCancelCause` 本身是 closed union；`turn/end` 还可以出现 `legacy`，用于导入的旧记录。

**Evidence** `packages/core/session/src/types.ts:180-188`

```ts
/** Why an active agent driver was cancelled. */
export type AgentCancelCause =
  | { readonly kind: 'user' }
  | { readonly kind: 'parent' }
  | { readonly kind: 'hook'; readonly reason: string }
  | { readonly kind: 'disposed' }

/** Durable cancellation cause, including imports whose original coarse record carried no cause. */
export type TurnEndCancelCause = AgentCancelCause | { readonly kind: 'legacy' }
```

### 6.2 流式失败与 interrupted prefix

`AssistantStreamAttempt` 同时维护两份结果：`stream` 是紧凑的 durable `AssistantStreamRecord[]`，`blocks()` 是 canonical content blocks，`interruptedBlocks()` 是取消时安全的可见前缀。`settle()` 先同步 append durable event，拿到 seq 后才发布 end frame；append 失败则 `abandon()` 并 rethrow。

**Evidence** `packages/core/agent-loop/src/assistant-stream.ts:80-100`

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

**Evidence** `packages/core/agent-loop/src/assistant-stream.ts:101-110`

```ts
  /** Publish abandonment when no durable attempt event can be committed. */
  abandon(): void {
    this.terminal = true
    this.emit({
      type: 'end',
      attemptId: this.attemptId,
      revision: this.nextRevision(),
      index: this.index,
      outcome: { kind: 'abandoned' },
    })
  }
```

当 stream 已经 `start()` 之后抛错：

- 如果 signal 已 abort 且 `interruptedBlocks()` 非空：写 `assistant/message`，带 `interrupted: true`、`usage`（若已产生）、`stream`，只保留已交付的文本/推理前缀。
- 否则写 `assistant/attempt`，不伪造模型可见历史。
- 如果 settlement 本身失败，原始错误与 settlement 错误合并为 `AggregateError`。

**Evidence** `packages/core/agent-loop/src/agent.ts:482-501`

```ts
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
```

**Evidence** `packages/core/agent-loop/src/agent.ts:502-521`

```ts
            } else {
              live.settle(
                'assistant/attempt',
                () => this.session.append('assistant/attempt', { turn, step, stream: live.stream }).seq,
              )
            }
          } else {
            live.settle(
              'assistant/attempt',
              () => this.session.append('assistant/attempt', { turn, step, stream: live.stream }).seq,
            )
          }
        } catch (settlementError: unknown) {
          throw new AggregateError(
            [error, settlementError],
            'Assistant stream failed and its durable settlement was rejected',
            { cause: error },
          )
        }
        throw error
```

如果 stream 正常结束但 `finish.kind` 是 `error` 或 `aborted`，driver 先写 `assistant/attempt`，然后走 `agent/request-error` waterfall。监听者返回 `{ kind: 'retry' }` 时 `continue` 重试；否则用 `LlmError.fromFailure()` 抛出。

**Evidence** `packages/core/agent-loop/src/agent.ts:525-544`

```ts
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

正常完成时写 `assistant/message`。`finish.kind === 'max-tokens'` 返回 `{ kind: 'max-tokens' }`；没有 tool-call 返回 `completed`；有 tool-call 则调用 `ctx.tools.execute()`，把 `additionalContexts` splice 到 `next-step`，并根据 `result.concluded` 返回 `completed` 或 `null`（继续 turn）。

**Evidence** `packages/core/agent-loop/src/agent.ts:548-567`

```ts
        const message = createAssistantMessage({
          content: live.blocks(),
          source: {
            provider: request.provider,
            model: request.model,
            ...live.replayState !== undefined ? { replayState: live.replayState } : {},
          },
        })
        live.settle(
          'assistant/message',
          () => this.session.append('assistant/message', {
            turn,
            step,
            message,
            ...live.usage === undefined ? {} : { usage: live.usage },
            stream: live.stream,
          }, { surfaceOp: 'append' }).seq,
        )
        if (finish.kind === 'max-tokens') return { kind: 'max-tokens' }
```

**Evidence** `packages/core/agent-loop/src/agent.ts:568-586`

```ts
        const toolCalls = message.content.filter(block => block.type === 'tool-call')
        if (toolCalls.length === 0) return { kind: 'completed' }
        const maxParallelToolCalls = this.loopCtx.agentLoop.config.maxParallelToolCalls.get()
        try {
          const result = await this.loopCtx.tools.execute({
            calls: toolCalls, signal, agent: this, log: { turn, step },
            maxParallelToolCalls, toolStep: decision.toolStep,
          })
          for (const context of result.additionalContexts) {
            this.inbox.splice('next-step', this.inbox.nextStep.length, 0, [context])
          }
          return result.concluded ? { kind: 'completed' } : null
        } catch (error: unknown) {
          if (!(error instanceof ToolBatchExecutionError)) throw error
          for (const context of error.partial.additionalContexts) {
            this.inbox.splice('next-step', this.inbox.nextStep.length, 0, [context])
          }
          throw error.cause
        }
```

### 6.3 工具执行的 append 位置

工具批次自己负责写 `tool/call` 与 `tool/result`：`ToolCallBatch.start()` append `tool/call` 并返回 seq，`commit()` append `tool/result` 并用 `sourceEventSeqs: [callSeq]` 引用它。这样即使模型流失败，Session 仍能通过 `ToolCallRecovery` 找到未完成的 call，并补写 synthetic error result。

**Evidence** `packages/core/tools/src/batch.ts:243-250`

```ts
  start(block: ToolCallBlock): SessionSeq | undefined {
    if (this.input.log === undefined) return undefined
    const { agent, log: { turn, step } } = this.input
    // oxlint-disable-next-line typescript/no-non-null-assertion -- ToolBatchInput requires agent whenever log is provided
    return agent!.session.append('tool/call', {
      turn, step, callId: block.id, name: block.name, arguments: block.arguments,
    }).seq
  }
```

**Evidence** `packages/core/tools/src/batch.ts:252-265`

```ts
  commit(block: ToolCallBlock, result: ToolExecutionResult, callSeq: SessionSeq | undefined): void {
    if (this.input.log !== undefined) {
      const { agent, log: { turn, step } } = this.input
      // oxlint-disable-next-line typescript/no-non-null-assertion -- ToolBatchInput requires agent whenever log is provided
      agent!.session.append('tool/result', {
        turn, step,
        message: createToolResultMessage({ callId: block.id, content: result.content, isError: result.isError }),
        ...result.error?.info ? { error: result.error.info } : {},
        ...result.meta !== undefined ? { meta: result.meta } : {},
      }, {
        surfaceOp: 'append',
        // oxlint-disable-next-line typescript/no-non-null-assertion -- start records a call seq whenever this batch logs results
        sourceEventSeqs: [callSeq!],
      })
    }
```

### 6.4 crash/resume 的 interrupted 收尾

如果进程在 turn 中途崩溃，恢复路径不会把旧 turn 当成仍在运行。`openTurnClosers()` 扫描完整 durable log，找出未关闭的 turn/step；它用最后一个真实事件的时间和继续的 seq 生成 synthetic closers：先补未回答的 tool results，再补 `step/end`（如有），最后写 `turn/end`，reason 由 cause 决定（`interrupted` 或 `forked`）。

**Evidence** `packages/core/session/src/repair.ts:80-97`

```ts
  // Balanced log (no open tail turn): nothing to close. An open turn implies
  // `events` is non-empty (its turn/start was logged), so `last` exists.
  const last = events.at(-1)
  if (openTurn === null || last === undefined) return []

  // The last real event supplies the seq base and the timestamp for the
  // synthetic closers (reusing the last timestamp keeps them deterministic and
  // never invents a "future" time).
  const closers: SessionEvent[] = recovery.results()
  let seq = last.seq + closers.length + 1
  const time = last.time

  // Close an open step before its turn.
  if (openStep !== null) {
    closers.push({ type: 'step/end', seq: SessionSeq(seq++), time, data: { turn: openTurn, step: openStep } })
  }
  closers.push({ type: 'turn/end', seq: SessionSeq(seq++), time, data: { turn: openTurn, reason: { kind: cause.kind } } })
  return closers
```

`ToolCallRecovery` 为未回答的 call 生成 conservative error result：如果 call 已经记录为 started，提示 outcome unknown；如果连 started 都没记录，提示 not started。文本明确要求模型不要盲目重试有副作用的操作。

**Evidence** `packages/core/session/src/repair.ts:163-182`

```ts
    const text = CLOSER_TEXT[this.cause.kind]
    // Close calls before their step: providers reject dangling assistant calls,
    // and Map insertion order preserves their transcript order.
    for (const [callId, { turn, step, callSeq }] of this.pendingCalls) {
      const started = callSeq !== undefined
      const message: ToolResultMessage = deepFreeze({
        id: brandString<MessageId>(`${this.cause.kind}-tool-result-${callId}-${seq}`),
        role: 'tool',
        toolCallId: callId,
        isError: true,
        source: { kind: 'tool', callId },
        content: [{
          type: 'text',
          text: started ? text.started : text.notStarted,
        }],
      })
      results.push({
        type: 'tool/result',
        seq: SessionSeq(seq++),
        time,
```

**Evidence** `packages/core/session/src/repair.ts:183-193`

```ts
        data: {
          turn,
          step,
          message,
          error: started
            ? { name: 'ToolOutcomeUnknownError', code: TOOL_OUTCOME_UNKNOWN }
            : { name: 'ToolNotStartedError', code: TOOL_NOT_STARTED },
        },
        surfaceOp: 'append',
        ...started ? { sourceEventSeqs: [callSeq] } : {},
      })
    }
```

resume 时由 `SessionDataService.open()` 负责读取 stored log、关闭 interrupted final turn、把 closers 存回去；`AgentLoop.resumeWith()` 的注释把这个职责明确放在 open 阶段。

**Evidence** `packages/core/agent-loop/src/index.ts:821-835`

```ts
        try {
          // Taking write ownership FIRST excludes a concurrent resume of the
          // same id (in this process, a live agent's handle holds the claim).
          data = await raceAbortCall(
            () => this.runtime.ctx.sessionData.open(id, { mode: 'write', signal: fused }),
            fused,
            id,
            (abandoned) => { void abandoned.close() },
          )
          // Reading the stored log, closing an interrupted final turn, and
          // storing the closers happen in SessionDataService.open (persisted
          // implementation: @deepseek-ai/dsh-session-data-persisted).
          preparation = SessionPreparation.create(this.runtime.ctx.sessions.prepare(data, { mode: 'restore' }))
          await this.appendUnstoredSuffix(data)
```

## 7. 这些组件如何连成一条闭环

`AgentLoop` 的依赖注入声明直接给出了服务图：`agents`、`sessions`、`llm`、`tools`、`systemPrompt`、`sessionProjections`、`sessionData`。

**Evidence** `packages/core/agent-loop/src/index.ts:284-285`

```ts
export class AgentLoop extends Service implements AgentFactory {
  static inject = ['agents', 'sessions', 'llm', 'tools', 'systemPrompt', 'sessionProjections', 'sessionData']
```

一次 step 的实际路径可以概括为：

```text
ReactLoopAgent.turn()
  -> inbox.claim(target)
  -> Session.append('turn/start'), 首次 step 前
  -> SystemPrompt.assemble() + agent/pre-step waterfall
     -> runtime-context / time-context / agent-instructions / session-reference 等 message
  -> Session.append('step/start')
  -> Session.append('system/message')  (admission delta)
  -> Session.append('user/message')    (claimed batch + context)
  -> Session.deriveMessages() -> request/header -> LLM stream
  -> Tools.execute() -> Session.append('tool/call'), ('tool/result')
  -> Session.append('assistant/message' 或 'assistant/attempt')
  -> Session.append('step/end')
  -> 需要时 agent/turn-stopping -> 再跑一个 step，或 Session.append('turn/end')
```

其中“AgentLoop → Session → SystemPrompt”负责把 surface 变成 prompt；“Session → LLM”负责请求；“LLM → Tools → Session”负责把工具结果写回；“Session → 下一 step”通过 `deriveMessages()` 重新读取整条 surface，而不是在内存里拼接消息。

**Evidence** `packages/core/agent-loop/src/agent.ts:294-297`

```ts
    const toolStep = ToolStep.capture(this.loopCtx.tools, this)
    const assembly = await this.loopCtx.systemPrompt.assemble({ ...assembleContextFor(this, signal), modelSelection: selection, toolStep })
    signal.throwIfAborted()
```

【判断】这个闭环的关键不是“消息数组的增量维护”，而是“每一步都从 Session log 的当前 surface 重建 request”。因此 compaction 只需通过 surface replace 改变节点集合，下一次 `deriveMessages()` 就自然看到新历史；token-meter 也只需 fold 同一份 log，不需要 loop 额外上报状态。这一点与 `deriveMessages()` 的 surface 契约以及 compaction 的 `surfaceOp: replace` 设计一致（见 [08-compaction](08-compaction.md)）。

## 8. 边界与未决问题

### 8.1 reject 的 claim 会被消费

`agent/pre-step` 返回 `{ kind: 'reject' }` 时，turn 以 `blocked` 结束，step 不会开启。被 claim 的消息已经离开队列，而 `turn/end` 的 `blocked` reason 不会把它们保留为 `interrupted`；事件文档也明确说“claimed message ends here”。

**Evidence** `packages/core/agent/src/runtime-types.ts:319-329`

```ts
    /**
     * One message left the inbox inside its open turn. If the proposed step
     * is rejected, the claimed message ends here: it is neither discarded nor
     * re-emitted as a user/message, and the turn closes without a step.
     * @param payload.agent - the agent whose inbox changed.
     * @param payload.message - the claimed message.
     * @param payload.turn - the owning turn.
     * Scope-filtered dispatch (`@deepseek-ai/dsh-scope`): agent-scoped listeners receive only that agent.
     * @mode emit
     */
    'agent/inbox/claimed'(this: Scoped<Agent>, payload: { agent: Agent; message: UserMessage; turn: number }): void
```

【判断】如果业务需要“reject 后仍可重试”，不能只依赖 inbox claim；应在 reject 前自己保存消息，或者用 `inject`/`steer` 在后续 turn 重新投递。

### 8.2 `agent/request` 不能改 model/effort，且已 deprecated

`prepareRequest()` 在调用 `agent/request` 后强制比较 provider/model/reasoningEffort；任何替换都会抛错，提示使用 `agent.model.select()`。事件自身的文档也标记了 deprecated。

**Evidence** `packages/core/agent-loop/src/agent.ts:616-622`

```ts
    signal.throwIfAborted()
    if (proposedConfig.provider !== selection.provider || proposedConfig.model !== selection.model) {
      throw new Error(`agent "${this.id}": agent/request proposed "${proposedConfig.provider}/${proposedConfig.model}" after step preparation fixed "${selection.provider}/${selection.model}"; use agent.model.select() before step preparation`)
    }
    if (proposedConfig.reasoningEffort !== selection.reasoningEffort) {
      throw new Error(`agent "${this.id}": agent/request proposed reasoning effort "${proposedConfig.reasoningEffort ?? 'adapter default'}" after step preparation fixed "${selection.reasoningEffort ?? 'adapter default'}"; use agent.model.select() before step preparation`)
    }
```

### 8.3 turn 边界不等待 persistence flush

`turn/end` 的文档明确说 loop 不在 turn 边界 await flush；per-request durability checkpoint 由 `dsh-session-checkpoint-policy` 负责，读存储的消费者若在 `whenIdle()` 之后读取，需要自己 flush。`whenIdle()` 只保证活动 quiescence，不保证某个 message 的持久化结算。

**Evidence** `packages/core/session/src/types.ts:282-290`

```ts
  /**
   * Closes turn `turn` with the {@link TurnEndReason} that ended it. A turn
   * with no entered step has no `step/start` or `step/end`. The loop does not await a
   * flush at turn boundaries: `dsh-session-checkpoint-policy` owns the
   * per-request durability checkpoint, and consumers that read storage after
   * `whenIdle()` flush themselves. Success commits the turn; rejection is
   * reported live and does not prevent later work.
   */
  'turn/end': { turn: number; reason: TurnEndReason }
```

**Evidence** `packages/core/agent/src/runtime-types.ts:216-221`

```ts
    /**
   * Resolve after the current whole-agent activity reaches quiescence. This
   * follows replacement work started before the observed driver retires,
   * but does not identify the settlement of any particular message.
   * @returns fulfillment after no active driver or maintenance task remains.
   */
    whenIdle(): Promise<void>
```

### 8.4 maintenance 对公开 status 不可见

`runMaintenance()` 期间 phase 是 `maintenance`，但公开 `status` 返回 `idle`。如果 UI 需要显示“正在压缩/正在做后台任务”，不能只看 `AgentStatus`；它需要额外的 maintenance 通知或 projection。

**Evidence** `packages/core/agent-loop/src/agent.ts:154-156`

```ts
  get status(): AgentStatus {
    return this.phase.kind === 'idle' || this.phase.kind === 'maintenance' ? 'idle' : 'running'
  }
```

## 9. 本页结论的边界

本页只覆盖 `packages/core/agent` 与 `packages/core/agent-loop` 的当前 commit。`agent/pre-step` 的优先级、各 context 插件的注册顺序，以及 UI 如何消费 `agent/status`，不在本页范围内；它们分别属于 [07-context](07-context.md) 和 client 投影文档。

## Files read

- `packages/core/agent/src/types.ts`
- `packages/core/agent/src/runtime-types.ts`
- `packages/core/agent/src/index.ts`
- `packages/core/agent/src/dispatch.ts`
- `packages/core/agent/src/projection.ts`
- `packages/core/agent/src/model-selection.ts`
- `packages/core/agent-loop/src/agent.ts`
- `packages/core/agent-loop/src/inbox.ts`
- `packages/core/agent-loop/src/runtime-context.ts`
- `packages/core/agent-loop/src/assistant-stream.ts`
- `packages/core/agent-loop/src/index.ts`
- `packages/core/agent-loop/src/constants.ts`
- `packages/core/session/src/session.ts`
- `packages/core/session/src/types.ts`
- `packages/core/session/src/surface.ts`
- `packages/core/session/src/repair.ts`
- `packages/core/tools/src/index.ts`
- `packages/core/tools/src/step.ts`
- `packages/core/tools/src/batch.ts`
- `packages/llm/llm/src/types.ts`
- `packages/llm/llm/src/index.ts`
- `packages/llm/llm/src/error.ts`
- `docs/subsystems/core.md`
