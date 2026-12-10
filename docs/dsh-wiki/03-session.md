# 03 Session 事件模型与 durability 边界

> 源码基线：DSH `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`（`dsh-v0.2.3-alpha.4`）。本文只描述该 commit 的实现；引用路径均相对 DSH 仓库根目录。`> 解读：` 开头的内容是对实现的推断，不是源码的直接陈述。

## 1. 一句话结论

DSH 的 Session 是一个 **event-sourced、append-only 的 JSON 事件日志**：`SessionEventMap` 定义可追加的事实，`seq` 从 0 连续递增，`time` 在追加时写入；模型可见的消息历史不是另存一份，而是由 `surfaceOp` 维护的 surface 经 `deriveMessages()` 从日志派生。fork 复制一个精确前缀并写入 `inheritedEventCount` 边界；崩溃留下的 open turn 由确定性 synthetic closers 修复；持久化只是订阅 `session/event` 的一个插件，durability 由 `flush` 明确建立。

**Evidence** — `packages/core/session/src/types.ts:268-273`
```ts
/**
 * The merge-extensible, append-only source of truth for an agent interaction.
 * Message history is derived from this log. Every event is lossless JSON and
 * sequence numbers stay contiguous. Assistant attempt events embed their exact
 * compact raw streams so persistence stores one durable settlement per attempt.
 */
```

**Evidence** — `packages/core/session/src/session.ts:24-41`
```ts
/**
 * An event-sourced session: an append-only log of {@link SessionEvent}s with
 * its storage header, and the request state and message history derived from
 * that log. The Session Store package declares the implementing class over
 * Session data, and plugins reach live instances through `ctx.sessions`.
 * @typert object
 */
export interface Session {
  /** The ordered surface over this session's event log. */
  readonly surface: SessionSurface

  /**
   * Detached, deep-frozen creation metadata (format version, cwd, lineage,
   * and whether fork history exists). Supplied by the Session data the
   * implementation is constructed over. Kept out of the event log — it is a
   * storage concern, not replayable conversation state.
   */
  readonly header: SessionHeader
```

## 2. SessionEventMap：事实词汇表

`SessionEventMap` 是 merge-extensible 的接口：核心只定义基础事件，插件通过 `declare module` 合并自己的事件。`SessionEventType = keyof SessionEventMap`，因此类型层和运行时层共享同一张表。每条 committed event 的 envelope 由 `type`、`seq`、`time`、`data` 组成；message-producing event 额外要求 `surfaceOp` 与可选的 `sourceEventSeqs`；非 surface event 在类型上禁止这两个字段。`ignorable?: true` 是前向兼容开关：未知且未标记 `ignorable` 的事件必须 fail-closed，不能静默跳过。

**Evidence** — `packages/core/session/src/types.ts:422-439`
```ts
/** The appendable event-type keys of {@link SessionEventMap}, plugin-merged extensions included. */
export type SessionEventType = keyof SessionEventMap

/**
 * The subset of {@link SessionEventType} values whose events produce LLM
 * messages and are eligible to appear on the ordered surface. Only these
 * event types may carry {@link SurfaceOp}; system, user, and tool events may also cite
 * earlier sources through {@link SessionEvent.sourceEventSeqs}.
 */
export type SurfaceEventType =
  | 'system/message'
  | 'developer/message'
  | 'user/message'
  | 'assistant/message'
  | 'tool/result'

/** A message-producing event carrying its required surface operation. */
export type SurfaceEvent = SessionEvent<SurfaceEventType>
```

**Evidence** — `packages/core/session/src/types.ts:490-508`
```ts
export type SessionEvent<T extends SessionEventType = SessionEventType> = {
  [K in SessionEventType]: {
    type: K
    /** Monotonic sequence number within the session. */
    seq: SessionSeq
    /** Unix epoch milliseconds. */
    time: number
    data: SessionEventMap[K]
    /**
     * Marks an event a reader may safely skip when it does not recognize
     * `type`. Absent means required: a reader meeting an unrecognized type
     * without this marker MUST refuse to reconstruct the session instead of
     * silently dropping the event, because an unrecognized required event may
     * change how the rest of the log is interpreted. A writer sets `true` only
     * on purely informational records whose loss cannot affect reconstruction;
     * defaulting to required means a forgotten marker over-refuses (an
     * inconvenience) rather than silently resuming a gutted session.
     */
    ignorable?: true
```

### 2.1 事件族

| 事件族 | 事件 | 语义 |
|---|---|---|
| turn/step 边界 | `turn/start`、`turn/end`、`step/start`、`step/end` | 标记一次用户 turn 与其中一次模型调用 + 工具执行的边界；`turn/end.reason` 解释结束原因。 |
| 模型可见消息 | `user/message`、`developer/message`、`system/message`、`assistant/message`、`tool/result` | 唯一能进入 surface、进而进入模型历史的五类事件。 |
| 模型尝试 | `assistant/attempt` | 已结算但没有产生 surface message 的尝试；保留失败/重试/取消/流错误的 compact stream。 |
| 工具 | `tool/call`、`tool/result` | `tool/call` 保存模型原始 arguments 字符串；`tool/result` 保存模型面向结果及可选 error/meta。 |
| 请求 envelope | `request/header`、`request/context` | 前者保存完整 header snapshot（log-only），后者保存路由元数据；都不进入模型消息历史。 |
| fork/resume 边界 | `session/end-seed` | 区分继承历史与后续 live 工作；带 `{ inherited: true }` 的是 fork cut。 |
| 插件记录 | `plugin:*` + `ignorable: true` | 不进入 `SessionEventMap`，只由 owner 校验 payload；不属于模型 surface。 |

`turn/end` 的原因集合本身也是 merge-extensible 的；其中 `interrupted` 与 `forked` 明确由恢复/fork 构造写入，而不是 agent loop 在 live 路径发出。

**Evidence** — `packages/core/session/src/types.ts:208-221`
```ts
  /**
   * A crash-orphaned turn was closed after the fact: agent-loop resume appends
   * this closer for a stored log whose last turn never ended, and session-query
   * synthesizes it on cold reads. The loop never emits this marker live, and
   * the events recorded before the crash remain intact.
   */
  interrupted: { kind: 'interrupted' }
  /**
   * Fork-seed construction closed a turn that was still open at the fork
   * boundary in the source session. Only fork seeds carry this marker — the
   * loop never emits it — and the source events before the boundary remain
   * intact in the child.
   */
  forked: { kind: 'forked' }
```

**Evidence** — `packages/core/session/src/types.ts:323-341`
```ts
  /**
   * Assembled assistant message for one step (derived history uses this).
   * Carries the step's `usage` when the adapter reported token accounting, so
   * the model output and its accounting travel together (there is no separate
   * usage record). `usage` is absent when the adapter reported none. A turn
   * cancelled mid-stream finalizes its delivered text/reasoning prefix as this
   * event with `interrupted: true`; undispatched tool calls are absent. The
   * marker distinguishes that prefix without re-deriving interruption from turn
   * boundaries. An aborted turn with no such event streamed no visible content.
   */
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

### 2.2 format version 与 header

`SESSION_FORMAT_VERSION = 4`。`SessionHeader` 是不进入事件日志的不可变存储元数据：`version`、`id`、`createdAt`、可选 `cwd`、`parentSession`、`isSeeded`、`origin`、`delegationDepth`、`agentPreset`。其中 `delegationDepth` 与 `agentPreset` 被持久化，是为了让 resume 后的递归预算与 agent 组合不丢失。

**Evidence** — `packages/core/session/src/types.ts:92-110`
```ts
export const SESSION_FORMAT_VERSION = 4

/**
 * Immutable validated storage metadata, kept outside the conversation event log.
 */
export interface SessionHeader {
  /**
   * Current logical format version, stamped from {@link SESSION_FORMAT_VERSION}.
   * Historical physical headers are translated before entering this interface.
   */
  readonly version: typeof SESSION_FORMAT_VERSION
  /** The session's id (mirrors the {@link Session}'s id). */
  readonly id: SessionId
  /** Non-negative safe-integer Unix epoch milliseconds when the session was created. */
  readonly createdAt: number
  /**
   * Canonical absolute working directory the session was created in (if any). Producers resolve the
   * requested directory through the execution-world filesystem before recording it, so the later
   * canonical directory records of the working-directory service compare with it lexically.
```

**Evidence** — `packages/core/session/src/types.ts:113-123`
```ts
  /**
   * Direct creator of a subagent Session, or the source of a side conversation. Ordinary forks omit this field;
   * historical ordinary forks may retain their source id here. Presence alone
   * does not classify a Session as a subagent; use `origin` for that distinction.
   */
  readonly parentSession?: SessionId
  /**
   * Whether this Session contains a fork-inherited event prefix. The exact prefix
   * length is Session state rather than ordinary header metadata.
   */
  readonly isSeeded: boolean
```

**Evidence** — `packages/core/session/src/types.ts:124-143`
```ts
  /**
   * Coarse product classification: `subagent` for a subagent child, `side` for
   * a side conversation forked from another Session. Absence means an ordinary
   * Session. This is presentation metadata, not proof that the Session is continuable.
   */
  readonly origin?: SessionOrigin
  /**
   * Delegation depth: absent (zero) for a top-level session, parent depth + 1
   * for a subagent child. Persisted so a recursion budget survives restart and
   * resume — a runtime-only depth would reset a resumed child to top-level.
   */
  readonly delegationDepth?: number
  /**
   * Id of the agent preset this session's agent was composed from, when the
   * deployment composes per session. Durable because the preset decides the
   * session's tools and prompt: a resume that restored a different composition
   * would replay history the model can no longer act on.
   */
  readonly agentPreset?: string
}
```

## 3. seq 与 time：位置和时间的两个坐标

`SessionSeq` 是“已存在事件”的位置，必须是非负 safe integer，且拒绝 `-0`；`SessionLogOffset` 是 gap、prefix length 或 read boundary，可以等于事件总数；`SessionSeqCursor` 用 `-1` 表示空日志。`Session.seq` 的定义就是当前日志长度，也就是下一个事件的 seq——这使“seq = log.length”成为整个系统的连续性契约。

**Evidence** — `packages/core/session/src/types.ts:34-47`
```ts
/** Sequence number of one existing event in a Session log. */
export type SessionSeq = BrandedNumber<'SessionSeq'>

/**
 * Admit a numeric value as an existing Session event position.
 * @param value - non-negative safe integer admitted by the owning log operation.
 * @returns the same number with the Session-sequence brand.
 */
export function SessionSeq(value: number): SessionSeq {
  if (!Number.isSafeInteger(value) || value < 0 || Object.is(value, -0)) {
    throw new TypeError(`SessionSeq must be a non-negative safe integer, got ${String(value)}`)
  }
  return brandNumber<SessionSeq>(value)
}
```

**Evidence** — `packages/core/session/src/types.ts:49-68`
```ts
/** A Session log gap, prefix length, or read offset, which may equal the event count. */
export type SessionLogOffset = BrandedNumber<'SessionLogOffset'>

/**
 * Admit a numeric value as a Session log offset.
 * @param value - non-negative safe integer used as a gap or prefix length.
 * @returns the same number with the Session-log-offset brand.
 */
export function SessionLogOffset(value: number): SessionLogOffset {
  if (!Number.isSafeInteger(value) || value < 0 || Object.is(value, -0)) {
    throw new TypeError(`SessionLogOffset must be a non-negative safe integer, got ${String(value)}`)
  }
  return brandNumber<SessionLogOffset>(value)
}

/** Inclusive Session event watermark, or `-1` before any event exists. */
export type SessionSeqCursor = SessionSeq | -1

/** One existing Session event position, or explicit absence. */
export type OptionalSessionSeq = SessionSeq | null
```

**Evidence** — `packages/core/session/src/session.ts:116-117`
```ts
  /** The next event's sequence number — always the log length (the `seq = log.length` contiguity contract). */
  readonly seq: SessionLogOffset
```

`time` 在 append 时由 `Date.now()` 写入。恢复用的 synthetic closers 不发明“未来时间”，而是复用日志最后一条真实事件的 `time`；fork 复制的前缀保留原事件的 `time`。

**Evidence** — `packages/core/session-store/src/index.ts:194-200`
```ts
/** Construct and validate one live event from detached inputs. */
function createAppendEvent(snapshot: ReturnType<typeof snapshotAppend>, seq: SessionSeq): SessionEvent {
  const { type, data, surface } = snapshot
  const event = deepFreeze({ type, seq, time: Date.now(), data, ...surface } as SessionEvent)
  validateSessionEventData(event, `session event "${type}" at seq ${seq}`)
  return event
}
```

**Evidence** — `packages/core/session/src/repair.ts:80-98`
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
}
```

> 解读：`seq` 是“日志位置”，不是“turn 内编号”；`turn`/`step` 只是 payload 字段。因此即使工具结果、compaction replacement、崩溃 closer 在逻辑上属于旧 turn，它们的 seq 仍然连续递增。`time` 是 wall-clock，允许相同（synthetic closers 全部复用最后时间），不能当作排序依据；排序依据永远是 `seq`。

## 4. append-only 不变量与 append 提交路径

### 4.1 不变量

1. **从 0 连续**：seed 的每个事件必须满足 `snapshot.seq === index`；live append 用当前 `log.length` 作为 seq；存储层再次用 `assertContiguous` 检查 batch 的第一条 seq 等于 stored next-seq。
2. **不可变**：事件被 deep-freeze；payload 在进入日志前做一次 lossless JSON snapshot；调用方之后修改自己的输入不会改变日志。
3. **不重写**：没有 update/delete 路径；SQLite schema 甚至用 trigger 拒绝 `UPDATE`/`DELETE`。compaction 的“替换”是追加一条新事件并让 surface 遮蔽旧节点，不是改旧字节。
4. **校验先于提交**：事件 envelope、payload、surface metadata、source 引用、replacement 范围全部在日志改变前验证。
5. **提交后通知**：`session/event` observer 在事件进入 log 且 data append 之后才被调用；listener 抛错只记录，不回滚提交。
6. **持久化不是提交的一部分**：hot path 不等待 I/O；持久化插件异步 buffer，durability 由 `session/flush` 建立。

**Evidence** — `packages/core/session/src/validation.ts:359-370`
```ts
export function validateSeedEvent(source: SessionEvent, index: number, mode: SessionSeedMode): SessionEvent {
  // The seed is a persistence/replay boundary: validate and detach the
  // complete event in one lossless-JSON pass.
  const snapshot = mode === 'snapshot' ? snapshotJsonValue(source) : source
  if (snapshot === undefined) {
    throw new Error(`seed event at index ${index} is not losslessly JSON-serializable`)
  }
  assertSessionEventEnvelope(snapshot, index)
  if (snapshot.seq !== index) {
    throw new Error(`seed event at index ${index} has seq ${snapshot.seq} (expected ${index}); seed must be contiguous from 0`)
  }
  return snapshot
```

**Evidence** — `packages/core/session/src/validation.ts:503-518`
```ts
  const restoredHeader = mode === 'snapshot' ? undefined : validateRestoredSessionHeader(id, header)
  // Validate the seed to the SAME invariants `append` enforces, so a
  // Session construction cannot create a live log that no persistence backend
  // could store: each event's `data`
  // must be JSON-serializable, and `seq` must be contiguous from 0 (the
  // `seq = log.length` contract the whole system relies on). Without this,
  // a bad seed would surface only later as a backend rejection or a silent
  // divergence between the live log and disk.
  const events: SessionEvent[] = []
  if (seed !== undefined) acceptSeedEvents(seed, mode, events)
  const checkedHeader = restoredHeader ?? snapshotSessionHeader(id, header)
  return {
    header: checkedHeader,
    inheritedEventCount: validateInheritedCut(checkedHeader, seed !== undefined, inheritedEventCount, events, mode),
    events,
  }
```

**Evidence** — `packages/core/session-store/src/index.ts:469-488`
```ts
  /**
   * Accept one frozen candidate at the next sequence number, enter it into the
   * log, and notify `session/event` observers with per-listener containment.
   * @param event - the candidate built at the current log length.
   * @param entry - the attachment read before the candidate was built.
   */
  private commit(event: SessionEvent, entry: SessionEntry | undefined): void {
    this.surfaceManager.validateNext(event)

    if (entry !== undefined) entry.appending = true
    try {
      const callbackArgs: unknown[] = [this, event]
      const callbacks = entry === undefined
        ? undefined
        : collectSessionCallbacks(entry.emitCtx, [entry.carrier, 'session/event', ...callbackArgs])
      this.log.push(event)
      this.data.append([event])
      if (entry !== undefined && callbacks !== undefined) {
        invokeContainedSessionObservers(entry.emitCtx, 'session/event', entry.id, callbackArgs, callbacks)
      }
```

### 4.2 append 的输入快照与拒绝条件

`Session.append` 接受单事件或 batch。单事件路径先 `snapshotAppend`（payload + surface metadata 各做一次 JSON snapshot），再构造 event；batch 路径先对所有成员做 snapshot，再统一 `prepareBatch` 校验 surface，最后一次性推入 log 并通知。空 batch 是 no-op：`#appendEvents` 明确 `inputs.length === 0` 直接返回空数组。

**Evidence** — `packages/core/session-store/src/index.ts:176-191`
```ts
function snapshotAppend(
  type: SessionEventType,
  data: SessionEventMap[SessionEventType] | undefined,
  opts: SurfaceIntent | undefined,
  subject: string,
) {
  const surfaceOp = opts?.surfaceOp
  const sourceEventSeqs = opts?.sourceEventSeqs
  const dataSnapshot = snapshotJsonValue(data)
  if (dataSnapshot === undefined) throw new Error(`${subject} carries non-JSON-serializable data`)
  const surface = snapshotJsonValue({
    ...sourceEventSeqs === undefined ? {} : { sourceEventSeqs },
    ...surfaceOp === undefined ? {} : { surfaceOp },
  })
  if (surface === undefined) throw new Error(`${subject} carries non-JSON-serializable surface metadata`)
  return { type, data: dataSnapshot, surface }
```

**Evidence** — `packages/core/session-store/src/index.ts:382-397`
```ts
  #appendEvents(inputs: readonly SessionEventInput[]): readonly SessionEvent[] {
    this.publicationEntry()
    if (inputs.length === 0) return []
    const snapshots = Array.from({ length: inputs.length }, (_, index) => {
      const input = inputs.at(index)
      if (input === undefined) throw new Error(`session batch has an empty member at index ${index}`)
      const [type, data, surfaceOpts] = input
      return snapshotAppend(type, data, surfaceOpts, `session batch member ${index} ("${type}")`)
    })
    // Payload getters may append to or detach the Session.
    const entry = this.publicationEntry()
    const startSeq = this.log.length
    const events = snapshots.map((snapshot, index) => createAppendEvent(snapshot, SessionSeq(startSeq + index)))
    const acceptSurface = this.surfaceManager.prepareBatch(events)
    if (entry !== undefined) entry.appending = true
    try {
```

`publicationEntry()` 还维护生命周期约束：store-owned Session 在 `session/created` 完成前不能 append；另一个 append 正在发布时不能重入；detach 在发布边界结束后才真正生效。

**Evidence** — `packages/core/session-store/src/index.ts:451-467`
```ts
  /**
   * Require announced membership for store-owned Sessions and refuse reentrant publication.
   * @returns the current store attachment, or undefined for an independent Session.
   */
  private publicationEntry(): SessionEntry | undefined {
    const entry = attachments.get(this)
    if (entry === null) {
      throw new Error(`session "${this.id}" cannot append outside a SessionStore`)
    }
    if (entry !== undefined && entry.announcement !== 'complete') {
      throw new Error(`session "${this.id}" cannot append before session/created completes`)
    }
    if (entry?.appending) {
      throw new Error('session append cannot reenter while another append is being published')
    }
    return entry
  }
```

> 解读：`Session.append` 的“提交”是内存语义：事件进入 `log` 并同步通知 observer。即使持久化插件在同一个 `session/event` 回调里同步失败，也已经无法撤回内存提交；因此调用方要让“崩溃后仍存在”成立，必须在语义边界调用 `flush`，而不是依赖 append 返回。

## 5. surface 与 surfaceOp：模型可见历史是日志的派生视图

`surface` 不是第二份日志，而是对 log 中 message-producing 事件的**有序节点视图**。`nodes` 保存当前 surface 上的事件 seq，顺序即模型消息顺序。`deriveMessages()` 只遍历 `nodes`，因此：
- 没有 `surfaceOp` 的事件（turn/step 边界、`assistant/attempt`、`request/*`）不会进入模型历史；
- 被 compaction `replace` 遮蔽的节点会从 `nodes` 中移除；
- 原始事件仍留在 log 中，审计/回放仍可读取。

**Evidence** — `packages/core/session/src/surface.ts:1-3`
```ts
/**
 * Surface layer on top of the session event log: an ordered view of events
 * that produce LLM messages. The append-only log remains the source of truth.
```

**Evidence** — `packages/core/session/src/types.ts:441-456`
```ts
/**
 * How a session event entered the ordered surface. Only valid on
 * {@link SurfaceEventType} events.
 *
 * - `'append'`: added to the tail — normal path for user/assistant/tool
 *   messages.
 * - `{ op: 'replace', startSeq, endSeq }`: replaces surface nodes from `startSeq`
 *   (inclusive) through `endSeq` (inclusive) with this node. Both must exist as
 *   surface nodes in the current surface. `startSeq === endSeq` replaces a single
 *   node. The node's {@link SessionEvent.sourceEventSeqs} must include every
 *   shadowed surface node. Used by compaction; any surface-replacing producer
 *   may use it.
 */
export type SurfaceOp =
  | 'append'
  | { op: 'replace'; startSeq: SessionSeq; endSeq: SessionSeq }
```

### 5.1 谁必须带 surfaceOp

`isSurfaceEligibleType` 只认五类 message-producing 事件；`isSurfaceEvent` 进一步要求 `surfaceOp !== undefined`。运行时 `surfaceOpOf` 对 eligible 类型强制要求 marker，对非 eligible 类型强制禁止 marker 和 `sourceEventSeqs`（未知但 `ignorable` 的记录例外，保留 opaque metadata 但不影响 surface）。

**Evidence** — `packages/core/session/src/surface.ts:58-76`
```ts
/**
 * Whether an event type can join the model-visible surface.
 * @param type - event type to test.
 * @returns true for one of the message-producing event types.
 */
export function isSurfaceEligibleType(type: string): boolean {
  return SURFACE_EVENT_TYPES.has(type)
}

/**
 * Narrow an event to a surface-eligible event carrying its required marker.
 * @param event - event to test.
 * @returns true when both the type and marker identify a surface event.
 */
export function isSurfaceEvent(event: SessionEvent): event is SurfaceEvent {
  if (!SURFACE_EVENT_TYPES.has(event.type)) return false
  const candidate: { surfaceOp?: unknown } = event
  return candidate.surfaceOp !== undefined
}
```

**Evidence** — `packages/core/session/src/surface.ts:284-300`
```ts
function surfaceOpOf(event: SessionEvent): SurfaceOp | undefined {
  const raw: { surfaceOp?: unknown; sourceEventSeqs?: unknown } = event
  if (!isSurfaceEligibleType(event.type)) {
    // Unknown ignorable records retain opaque metadata without affecting history.
    if (!KNOWN_SESSION_EVENT_TYPES.has(event.type) && event.ignorable === true) return
    if (raw.surfaceOp !== undefined) {
      throw new Error(`session event "${event.type}" is not surface-eligible and cannot carry surfaceOp`)
    }
    if (raw.sourceEventSeqs !== undefined) {
      throw new Error(`session event "${event.type}" is not surface-eligible and cannot carry sourceEventSeqs`)
    }
    return
  }
  const op = raw.surfaceOp
  if (op === undefined) {
    throw new Error(`session event "${event.type}" is surface-eligible and requires a surfaceOp marker`)
  }
```

### 5.2 replacement 的约束

`replace` 不是任意改写，而是一个有严格引用证明的“遮蔽”操作：
- `startSeq`/`endSeq` 必须是当前 surface 上已存在的节点，且必须早于当前事件 seq；
- `sourceEventSeqs` 必须非空、无重复、全部引用更早的事件，并且**包含所有被遮蔽的 surface 节点**；
- `assistant/message` 嵌入自己的 provider stream，禁止 `sourceEventSeqs`；
- 替换 surface node 0 的 system prompt 时，只能由一条恰好覆盖该节点的 `system/message` 完成；
- `tool/result` 的 replacement 只能改 `content`，其他字段必须与原子事件深相等。

**Evidence** — `packages/core/session/src/surface.ts:322-341`
```ts
  if (event.type === 'assistant/message' && raw !== undefined) {
    throw new Error('assistant/message embeds its source stream and cannot carry sourceEventSeqs')
  }
  const sources = new Set<SessionSeq>()
  if (raw !== undefined) {
    if (!Array.isArray(raw)) {
      throw new Error(`sourceEventSeqs on event at seq ${event.seq} must be an array when present`)
    }
    if (raw.length === 0) {
      throw new Error('sourceEventSeqs must not be empty')
    }
    let nonEarlierSource: SessionSeq | undefined
    for (const source of raw) {
      if (!isEventSeq(source)) {
        throw new Error(`session event "${event.type}" sourceEventSeqs must densely contain non-negative safe integers`)
      }
      sources.add(source)
      if (nonEarlierSource === undefined && source >= event.seq) nonEarlierSource = source
    }
    if (sources.size !== raw.length) {
```

**Evidence** — `packages/core/session/src/surface.ts:348-351`
```ts
  const missing = shadowedSeqs.filter(seq => !sources.has(seq))
  if (missing.length > 0) {
    throw new Error(`surface replace: sourceEventSeqs must include every shadowed surface node; missing ${missing.join(', ')}`)
  }
```

**Evidence** — `packages/core/session-store/src/surface.ts:163-182`
```ts
/**
 * Protect the system prompt at surface node 0. A replacement covering node 0
 * while that node is a `system/message` must itself be a `system/message` over
 * exactly that node; later system nodes carry no protection and a compaction
 * range may shadow them.
 */
function assertSystemHeadRewrite(
  event: SessionEvent,
  state: SurfaceFoldState,
  startIdx: number,
  shadowedSeqs: readonly SessionSeq[],
  read: (seq: number) => SessionEvent | undefined,
): void {
  if (startIdx !== 0) return
  const head = read(state.nodes[0] as number)
  if (head?.type !== 'system/message') return
  if (event.type !== 'system/message' || shadowedSeqs.length !== 1) {
    throw new Error('surface replace: node 0 holds the system prompt and may be rewritten only by a system/message over exactly that node')
  }
}
```

**Evidence** — `packages/core/session-store/src/surface.ts:132-146`
```ts
/** Restrict a tool-result replacement to one current result's content. */
function assertToolResultRewrite(
  event: SessionEvent,
  shadowedSeqs: readonly SessionSeq[],
  read: (seq: number) => SessionEvent | undefined,
): void {
  if (event.type !== 'tool/result') return
  if (shadowedSeqs.length !== 1) {
    throw new Error('tool/result surface replacement must rewrite exactly one current node')
  }
  for (const originalSeq of shadowedSeqs) {
    const original = read(originalSeq)
    if (original?.type !== 'tool/result') {
      throw new Error('tool/result surface replacement must target a current tool/result')
    }
```

**Evidence** — `packages/core/session-store/src/surface.ts:147-160`
```ts
    const originalRest = { ...original.data } as Record<string, unknown>
    const replacementRest = { ...event.data } as Record<string, unknown>
    originalRest['message'] = {
      ...original.data.message,
      content: null,
    }
    replacementRest['message'] = {
      ...event.data.message,
      content: null,
    }
    if (!isDeepEqualJson(originalRest, replacementRest)) {
      throw new Error('tool/result surface replacement may change only content')
    }
  }
```

### 5.3 fold 的状态与 generation

完整 fold 的结果是 `nodes`、`replacements`、`projectedMessages`。增量 `SurfaceManager` 在 append 时 push 节点；replace 时 splice 被遮蔽的区间并写入新 seq；message projection 时更新 projectedMessages。`replaceGeneration` 只统计 positional replacement，`contentGeneration` 统计 replacement + plugin message change。`deriveMessages` 用 `contentGeneration` 判断缓存是否失效。

**Evidence** — `packages/core/session-store/src/surface.ts:250-261`
```ts
): SurfaceFoldReplacement | undefined {
  if (plan?.kind === 'append') {
    state.nodes.push(plan.seq)
  } else if (plan?.kind === 'replace') {
    state.nodes.splice(plan.startIdx, plan.endIdx - plan.startIdx + 1, plan.seq)
    state.replaceGeneration += 1
    state.contentGeneration += 1
  } else if (plan?.kind === 'project') {
    for (const [seq, message] of plan.messages) state.projectedMessages.set(seq, message)
    state.projections.add(plan.projection)
    state.contentGeneration += 1
  }
```

**Evidence** — `packages/core/session/src/surface.ts:234-242`
```ts
/** Complete result of replaying the surface operations in a session log. */
export interface SurfaceFoldResult {
  /** Current surface event sequences in model-visible order. */
  nodes: SessionSeq[]
  /** Replacement operations in event order. */
  replacements: SurfaceFoldReplacement[]
  /** Immutable projected messages, keyed by their original event sequences. */
  projectedMessages: ReadonlyMap<SessionSeq, Message>
}
```

**Evidence** — `packages/core/session/src/surface.ts:251-261`
```ts
/** Readonly live projection of the message-producing session events. */
export interface SessionSurface {
  /** Current surface event sequences in model-visible order. */
  readonly nodes: readonly SessionSeq[]
  /** Current system nodes in surface order, scanned from the surface on each read; citations do not affect membership. */
  readonly systemNodes: readonly SystemSurfaceNode[]
  /** Monotonic count of committed positional replacements. */
  readonly replaceGeneration: number
  /** Monotonic count of committed replacements and plugin-owned message changes. */
  readonly contentGeneration: number
}
```

> 解读：`surface` 是“当前模型上下文”的权威视图，但不是“人类对话记录”的权威视图。DSH 明确提供 `isAppendSurfaceEvent` 让 transcript 只读 append-origin 事件，因为 replacement 会遮蔽用户已经看过的对话；原始日志仍然保留全部内容。这一点是审计与 compaction 能共存的关键。

**Evidence** — `packages/core/session/src/surface.ts:78-93`
```ts
/**
 * Narrow an event to an append-origin surface event: one that entered the
 * surface at its own log position and was never itself a replacement copy.
 *
 * The model-visible surface deliberately shadows replaced ranges, so it is the
 * wrong source for a human transcript — a landed replacement would erase
 * conversation the user already saw. Append-origin events are that transcript's
 * durable source material; replacement copies stay model-only.
 * @param event - event to test.
 * @returns true when the event appended to the surface tail.
 */
export function isAppendSurfaceEvent(
  event: SessionEvent,
): event is SurfaceEvent & { surfaceOp: 'append' } {
  return isSurfaceEvent(event) && event.surfaceOp === 'append'
}
```

## 6. deriveMessages：从 surface 到 LLM 消息

`deriveEventMessage` 的规则很小：
- `user/message` 直接返回 `event.data`；
- `system/message`、`developer/message`、`assistant/message` 若 content 为空则返回 `null`（空 assistant 只承载 usage / max-tokens，不能注入空 turn）；
- `tool/result` 返回 `event.data.message`；
- 其他类型返回 `null`；
- 如果存在 plugin message projection，并且 `projectedMessages` 命中该 seq，则优先返回投影后的消息。

**Evidence** — `packages/core/session/src/surface.ts:124-143`
```ts
  const projected = projectedMessages?.get(event.seq)
  if (projected !== undefined) return projected
  // Intentionally non-exhaustive: only message-producing events derive
  // history; turn/step boundaries, failed attempts, and errors are trace/replay
  // data.
  switch (event.type) {
    // Ordinary prompts and injected context retain producer-owned framing.
    // See Derived history in packages/core/session/README.md.
    case 'user/message': {
      return event.data
    }
    // Empty system and developer nodes retain their surface positions without
    // adding wire messages. An empty assistant event hosts a max-tokens step's
    // usage and must not inject a content-less turn into the provider transcript.
    case 'system/message':
    case 'developer/message':
    case 'assistant/message': {
      if (event.data.message.content.length === 0) return null
      return event.data.message
    }
```

**Evidence** — `packages/core/session/src/surface.ts:144-151`
```ts
    case 'tool/result': {
      return event.data.message
    }
    default:
      // A non-surface event (boundary, attempt, log-only record) projects to
      // no message. Merge-extensible union: no assertNever here.
      return null
  }
```

`Session.deriveMessages()` 维护一个按 surface 尾部增长的缓存：`derivedNodes` 记录已投影的节点数，`derivedGeneration` 记录构建时的 `contentGeneration`。generation 变化（replacement 或 message projection）时清空重建；否则只处理 `nodes.slice(derivedNodes)`。返回的是新数组，但数组里的 `Message` 对象是共享且 deep-frozen 的。

**Evidence** — `packages/core/session-store/src/index.ts:558-576`
```ts
  deriveMessages(): Message[] {
    const surface = this.surface
    const nodes = surface.nodes
    const generation = surface.contentGeneration
    if (generation !== this.derivedGeneration) {
      this.derived = []
      this.derivedNodes = 0
      this.derivedGeneration = generation
    }
    for (const seq of nodes.slice(this.derivedNodes)) {
      // Surface sequences are built from this.log — seq is always a valid
      // index by construction. The non-null assertion expresses that invariant.
      // oxlint-disable-next-line typescript/no-non-null-assertion
      const msg = this.deriveEventMessage(this.log[seq]!)
      // A surface node is one of the five message-producing types, but an
      // empty-content assistant/message (a max-tokens step that hosts only
      // usage) derives to null and must not enter the transcript.
      if (msg) this.derived.push(msg)
    }
```

**Evidence** — `packages/core/session/src/session.ts:205-222`
```ts
  /**
   * Derive the LLM message history by walking the ordered sequences of
   * message-producing events maintained by `surfaceOp` markers. The
   * surface is the single source of derived history: every message-producing
   * append records its `surfaceOp`, so a raw event with no marker (a chunk, a
   * turn boundary) is correctly absent, and a compaction `replace` deletes the
   * shadowed nodes from the derivation. The projection rules are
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
```

> 解读：`deriveMessages` 的 O(tail) 只对“纯 append”成立。compaction 的一次 replace 会让 `contentGeneration` 变化，下一次 derive 全量重建 `derived` 数组；这仍然是 CPU 内存操作，不触发磁盘重读，因为被遮蔽的事件仍在 `log` 数组中。

## 7. fork：前缀、inheritedEventCount、seed marker

fork 的语义是“复制源日志的一个 inclusive 前缀，并在 cut 处写入 inherited marker，然后用 forked 原因关闭源端仍然 open 的 turn/step”。`buildForkSeed(events, boundary)`：
1. `events.slice(0, boundary + 1)` 复制前缀；
2. 在 `boundary + 1` 追加 `session/end-seed { inherited: true }`，时间复用 boundary 事件的 time；
3. `prefix.concat(openTurnClosers(prefix, { kind: 'forked' }))` 追加合成 closer。

**Evidence** — `packages/core/session/src/fork.ts:11-30`
```ts
 * Copy an inclusive event prefix, mark its inherited cut, and close its open tail with forked results
 * and step/turn endings. Closed steps and turns are preserved unchanged.
 * The caller validates that the boundary is an existing contiguous event seq;
 * Session construction snapshots the borrowed events before publication.
 *
 * @param events - source log with contiguous seqs from zero.
 * @param boundary - inclusive source event seq the child inherits through.
 * @returns a new array retaining the source event objects, followed by synthetic
 *   closers outside the inherited prefix counted by `inheritedEventCount`.
 */
export function buildForkSeed(events: readonly SessionEvent[], boundary: SessionSeqType): SessionEvent[] {
  const prefix = events.slice(0, boundary + 1)
  prefix.push({
    type: 'session/end-seed', seq: SessionSeq(boundary + 1),
    // oxlint-disable-next-line typescript/no-non-null-assertion -- the caller validated this exact source event.
    time: events[boundary]!.time,
    data: { inherited: true },
  })
  return prefix.concat(openTurnClosers(prefix, { kind: 'forked' }))
}
```

`buildForkCreation` 负责 header 与 creation options：child header `isSeeded: true`，`cwd` 默认继承 source，其他字段只来自 `meta`；`inheritedEventCount = at + 1`；`parentSource.endSeq = min(at + 1, source.persistedEventCount)`。这意味着如果 fork 点落在“内存里已有、但存储尚未 durable”的尾部，共享前缀只到 `persistedEventCount`，其余部分由 child 自己持有。

**Evidence** — `packages/core/session-data/src/data.ts:204-216`
```ts
  if (at >= events.length) {
    throw new SessionForkError(
      `fork boundary ${at} does not exist in session "${source.header.id}" (last seq: ${events.at(-1)?.seq ?? 'none'})`,
      'INVALID_BOUNDARY',
    )
  }
  if (events[at]?.seq !== at) {
    throw new SessionForkError(
      `fork boundary ${at} does not match a contiguous event seq in session "${source.header.id}"`,
      'INVALID_BOUNDARY',
    )
  }
  const endSeq = SessionLogOffset(Math.min(at + 1, source.persistedEventCount ?? at + 1))
```

**Evidence** — `packages/core/session-data/src/data.ts:217-228`
```ts
  return {
    header: buildSessionHeader(childId, {
      ...(source.header.cwd === undefined ? {} : { cwd: source.header.cwd }),
      ...meta,
      isSeeded: true,
    }),
    options: {
      seed: buildForkSeed(events, at),
      inheritedEventCount: SessionLogOffset(at + 1),
      parentSource: { sessionId: source.header.id, endSeq },
    },
  }
```

### 7.1 inherited cut 的校验

`validateInheritedCut` 强制：
- `header.isSeeded` 为 true 时必须有显式 seed 和 `inheritedEventCount`；
- unseeded 时 count 必须为 0；
- count 不得超过 log 长度；
- `snapshot` 模式下，fresh fork 的 seed 必须恰好等于 inherited prefix，或者在 cut 处带 `session/end-seed { inherited: true }`；
- 如果 cut 处是 inherited marker，则 log 在 cut 之后不能再出现第二个 inherited marker（最后一个 tagged marker 才是当前 Session 的 cut）。

**Evidence** — `packages/core/session/src/validation.ts:430-446`
```ts
  if (header.isSeeded && !hasSeed) {
    throw new Error('seeded session requires an explicit constructor seed')
  }
  if (header.isSeeded && supplied === undefined) {
    throw new Error('seeded session requires an inherited event count')
  }
  const inheritedEventCount = SessionLogOffset(supplied ?? 0)
  if (!header.isSeeded && inheritedEventCount !== 0) {
    throw new Error('unseeded session inherited event count must be 0')
  }
  if (inheritedEventCount > log.length) {
    throw new Error('session inherited event count exceeds its event log')
  }
  const markedSeed = isInheritedSeedMarker(log[inheritedEventCount])
  if (mode === 'snapshot' && header.isSeeded && inheritedEventCount !== log.length && !markedSeed) {
    throw new Error('seeded session constructor seed must equal its inherited prefix or mark its inherited cut')
  }
```

**Evidence** — `packages/core/session/src/validation.ts:447-451`
```ts
  if (markedSeed && log.slice(inheritedEventCount + 1).some(isInheritedSeedMarker)) {
    throw new Error('session inherited event count must identify the final inherited marker')
  }
  return inheritedEventCount
}
```

**Evidence** — `packages/core/session/src/validation.ts:453-470`
```ts
/**
 * Whether a fresh fork child must append its tagged inherited marker: the
 * header is seeded and the event at the inherited cut is not
 * `session/end-seed { inherited: true }`. A copied ancestor marker earlier in
 * the prefix does not count. Session construction applies this rule to a
 * borrowed seed; a restored log keeps its durable marker.
 * @param header - header of the new Session.
 * @param events - seed events, contiguous from seq 0.
 * @param inheritedEventCount - inherited cut.
 * @returns true when the marker must be appended at seq `events.length`.
 */
export function needsInheritedSeedMarker(
  header: SessionHeader,
  events: readonly SessionEvent[],
  inheritedEventCount: SessionLogOffset,
): boolean {
  return header.isSeeded && !isInheritedSeedMarker(events[inheritedEventCount])
}
```

### 7.2 Session 构造时的 marker 行为

`Session` 构造函数先 replay seed 到 surface，再确定 `firstLiveSeq = log.length` 和 `firstLifecycleSeq`。随后：
- `mode === 'create'` 且 `needsInheritedSeedMarker` 为 true：追加 `session/end-seed { inherited: true }`；
- `mode === 'restore'`，或 unseeded 但 data 非空：如果最后一条不是 `session/end-seed`，追加普通 `session/end-seed {}`；
- 其他情况不追加。

这解释了为什么 restore 会保留 durable marker，而 fresh fork 即使复制的前缀已经以祖先 marker 结尾，也仍然拥有自己的 tagged marker。

**Evidence** — `packages/core/session-store/src/index.ts:261-278`
```ts
    replaySurfaceEvents(data.snapshotEvents(), this.log, this.surfaceManager)
    this.firstLiveSeq = SessionLogOffset(this.log.length)
    this.header = data.header
    const inheritedEventCount = data.inheritedEventCount
    this.inheritedEventCount = inheritedEventCount
    this.firstLifecycleSeq = mode === 'create' && this.header.isSeeded ? inheritedEventCount : this.firstLiveSeq
    // A fresh seeded child always owns one tagged marker at its inherited cut,
    // even when the copied prefix already ends in an ancestor marker. Restore
    // retains that durable marker and appends only the ordinary resume marker,
    // also to an empty stored log. A creation without fork lineage marks the
    // end of non-empty data; empty data, from an empty seed or from none,
    // stays empty.
    if (mode === 'create' && needsInheritedSeedMarker(this.header, this.log, inheritedEventCount)) {
      this.append('session/end-seed', { inherited: true })
    } else if ((mode === 'restore' || (!this.header.isSeeded && !data.isEmpty)) && this.log.at(-1)?.type !== 'session/end-seed') {
      this.append('session/end-seed', {})
    }
  }
```

`inheritedEventCount` 是“child 继承的源前缀长度”，`firstLiveSeq` 是“当前对象构造 seed 的长度（在构造期 marker 之前）”，`firstLifecycleSeq` 是“当前对象生命周期产生的第一个事件”。后两者是进程内偏移，不持久化；durable fork cut 只由 `inheritedEventCount` 表达。

**Evidence** — `packages/core/session/src/session.ts:43-62`
```ts
  /** Number of leading events inherited from this Session's fork parent. */
  readonly inheritedEventCount: SessionLogOffset

  /** The session identity, derived from its durable header's single copy. */
  readonly id: SessionId

  /**
   * The constructor seed length (0 without one), before any marker appended
   * during construction. Seed events never publish on `session/event`. A
   * marker appended before the store attaches occupies this seq without
   * publishing either; otherwise this seq is available for the next append.
   *
   * This in-process offset is not persisted. A fork seed can already contain
   * the child's inherited marker and synthetic closers, so its child-owned
   * history starts at {@link inheritedEventCount}, before this offset. A
   * resumed Session's seed contains its full stored log, while its inherited
   * count keeps the durable fork cut. Consumers needing complete canonical
   * history start at seq 0.
   */
  readonly firstLiveSeq: SessionLogOffset
```

**Evidence** — `packages/core/session/src/session.ts:64-69`
```ts
  /**
   * First event produced for this object lifecycle. A new fork includes its
   * child-owned seed marker and closers; a restored Session starts after its
   * complete stored prefix. This in-process capture offset is not persisted.
   */
  readonly firstLifecycleSeq: SessionLogOffset
```

## 8. 中断尾部的修复：semantic repair 与 physical repair

DSH 有两层“修复”，不要混淆：

1. **semantic repair**：日志物理上完整，但最后一个 turn 没有 `turn/end`（进程崩溃时 loop 正在跑）。`interruptedTurnClosers` / `openTurnClosers` 追加 synthetic `tool/result`、`step/end`、`turn/end`。
2. **physical repair**：JSONL 文件尾部有 torn frame / 不完整 JSON 行。读取只返回 committed prefix；写路径在第一次新 append 前 truncate 到安全 offset。

### 8.1 semantic repair

`openTurnClosers` 扫描整个日志，维护 `openTurn`/`openStep`，并用 `ToolCallRecovery` 跟踪未答复的 tool call。若最后仍有 open turn：
- 先为每个 pending call 生成 error `tool/result`；
- 然后 `step/end`（若 step 仍 open）；
- 最后 `turn/end`，reason 由 cause 决定（`interrupted` 或 `forked`）。

**Evidence** — `packages/core/session/src/repair.ts:53-72`
```ts
export function openTurnClosers(events: readonly SessionEvent[], cause: OpenTurnCloseCause): SessionEvent[] {
  let openTurn: number | null = null
  let openStep: number | null = null
  const recovery = new ToolCallRecovery(cause)
  for (const event of events) {
    recovery.observe(event)
    switch (event.type) {
      case 'turn/start':
        openTurn = event.data.turn
        openStep = null
        break
      case 'turn/end':
        openTurn = null
        openStep = null
        break
      case 'step/start':
        openStep = event.data.step
        break
      case 'step/end':
        openStep = null
```

`ToolCallRecovery` 只保留 pending identity，不保留事件历史。`assistant/message` 中的 `tool-call` block 进入 pending；`tool/call` 记录 `callSeq`；只有 `surfaceOp === 'append'` 且 turn/step 匹配的 `tool/result` 才清除 pending。`turn/start`、`turn/end`、`step/end` 都会清空 pending（closed step 不再修复）。

**Evidence** — `packages/core/session/src/repair.ts:118-135`
```ts
    switch (event.type) {
      case 'turn/start':
      case 'turn/end':
      case 'step/end':
        this.pendingCalls.clear()
        break
      case 'assistant/message':
        for (const block of event.data.message.content) {
          if (block.type === 'tool-call') {
            this.pendingCalls.set(block.id, { turn: event.data.turn, step: event.data.step })
          }
        }
        break
      case 'tool/call': {
        const entry = this.pendingCalls.get(event.data.callId)
        if (entry) entry.callSeq = event.seq
        break
      }
```

**Evidence** — `packages/core/session/src/repair.ts:136-144`
```ts
      case 'tool/result': {
        const callId = event.data.message.source.callId
        const entry = this.pendingCalls.get(callId)
        if (event.surfaceOp === 'append' && entry !== undefined
          && entry.turn === event.data.turn && entry.step === event.data.step) {
          this.pendingCalls.delete(callId)
        }
        break
      }
```

合成结果区分两种事实：
- 有 `tool/call` 记录但没有 result：`TOOL_OUTCOME_UNKNOWN`，提示“可能已产生副作用，只在只读/幂等时重试”；
- 只有 assistant 的 tool request、没有 `tool/call`：`TOOL_NOT_STARTED`，提示“仍需要就重试”。

fork 场景的措辞不同：它只描述“继承历史里有/没有 start 记录”，并明确 parent 可能在 fork 点之后执行过。

**Evidence** — `packages/core/session/src/repair.ts:163-178`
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
```

**Evidence** — `packages/core/session/src/repair.ts:179-193`
```ts
      results.push({
        type: 'tool/result',
        seq: SessionSeq(seq++),
        time,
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
```

**Evidence** — `packages/core/session/src/repair.ts:31-41`
```ts
/** Model-visible wording of the synthetic error tool results, keyed by cause. */
const CLOSER_TEXT = {
  interrupted: {
    started: 'The tool call was interrupted after it was recorded, but no result was durably recorded. Its outcome is unknown. Decide whether to retry from the tool semantics: retry only if the operation is read-only or idempotent; if it may have side effects, first verify external state or ask the user. Do not retry blindly.',
    notStarted: 'The tool call was interrupted before the Harness recorded it as started. Retry it if it is still needed.',
  },
  forked: {
    started: 'The history inherited by this branch records this tool call starting but does not include its result. The parent session may have completed it after the fork point. Decide whether to retry from the tool semantics: retry only if the operation is read-only or idempotent; if it may have side effects, first verify external state or ask the user. Do not retry blindly.',
    notStarted: 'The history inherited by this branch has no record of this tool call starting. The parent session may have executed it after the fork point. Decide whether to retry from the tool semantics: retry only if the operation is read-only or idempotent; if it may have side effects, first verify external state or ask the user. Do not retry blindly.',
  },
} as const
```

### 8.2 恢复路径：write open 持久化 closers，read open 只在内存补

`PersistedSessionDataService.openWrite`（resume 路径）：
1. `persistence.open(id, 'write')` 取得写句柄；
2. `handle.read(0)` 读取物理合法日志；
3. `interruptedTurnClosers(read.events)` 计算合成 closer；
4. `checkSessionLog(..., [...read.events, ...closers], ..., read.eventState)` 把 closers 与日志一起验证；
5. 如果有 closers，`await handle.append(closers)` 先写入存储；
6. 返回 `PersistedSessionData`，`storedCount = log.events.length`。

`openRead` 则不同：读取、关闭 read handle，把 closers 只拼到内存 `events`，`persistedEventCount` 记录真实存储长度；它绝不写回存储。

**Evidence** — `packages/session/session-data-persisted/src/index.ts:54-68`
```ts
  private async openWrite(id: SessionId, signal: AbortSignal | undefined): Promise<SessionData> {
    const handle = await this.openHandle(id, 'write', signal)
    try {
      // The read, crash repair, and closer write of the agent loop's resume
      // path. Semantic crash repair belongs above storage: persistence returns
      // the physically valid log; an interrupted final turn receives synthetic
      // closers that are validated with the log and stored before the Session exists.
      const read = await handle.read(0, undefined, signal === undefined ? {} : { signal })
      signal?.throwIfAborted()
      const closers = interruptedTurnClosers(read.events)
      const log = checkSessionLog(
        id, structuredClone(handle.header), [...read.events, ...closers], handle.inheritedEventCount, read.eventState,
      )
      if (closers.length > 0) await handle.append(closers)
      return new PersistedSessionData(log, this.ctx, { handle, storedCount: log.events.length })
```

**Evidence** — `packages/session/session-data-persisted/src/index.ts:69-75`
```ts
    } catch (error: unknown) {
      await handle.close().catch((_closeError: unknown) => {
        // The open failure remains primary when releasing the write handle fails.
      })
      throw error
    }
  }
```

**Evidence** — `packages/session/session-data-persisted/src/index.ts:91-101`
```ts
    const stored = read.events
    // Closers stay in memory: a reader must not write to the stored log.
    const events = [...stored, ...interruptedTurnClosers(stored)]
    let log: CheckSessionLogResult
    try {
      log = checkSessionLog(id, structuredClone(handle.header), events, handle.inheritedEventCount, read.eventState)
      validateSessionLog(log.header, log.events, log.inheritedEventCount, read.eventState, this.ctx.get('sessions')?.messageProjections)
    } catch (error: unknown) {
      throw new HarnessError(error instanceof Error ? error.message : 'unknown error', SESSION_DATA_CORRUPT, { cause: error })
    }
    return new ReadonlyPersistedSessionData(log, this.ctx, { persistedEventCount: SessionLogOffset(stored.length) })
```

> 解读：write open 的 closers 是“durable repair”——它们成为日志的一部分，之后 fork 也会继承。read open 的 closers 是“view repair”——只保证本次只读折叠看到 balanced transcript，不会改变存储，也不会让一个只读查询获得写权限。

## 9. 为什么它是单一事实源，以及它启用了什么

### 9.1 单一事实源

`SessionEventMap` 的文档直接声明它是 “append-only source of truth”；`deriveMessages` 的文档声明 “surface is the single source of derived history”；Session Store 的包注释声明 “Persistence is a plugin concern (subscribe to `session/event`, drain on `session/flush`)”。三者合起来说明：

- **内存中的 Session 不是事实源**：它只是对一个 validated log 的 live 视图；
- **surface 不是事实源**：它是从 log 折叠出来的有序节点；
- **持久化后端不是事实源**：它是 log 的存储介质，读写都必须遵守同一个 storage contract；
- **projection cache / query index 不是事实源**：它们是 derived data，允许 stale，允许重建。

**Evidence** — `packages/core/session-store/src/index.ts:1-7`
```ts
/**
 * Event-sourced session service: append-only session log, in-memory store, and
 * the derived LLM message history. Persistence is a plugin concern (subscribe
 * to `session/event`, drain on `session/flush`).
 *
 * @module @deepseek-ai/dsh-session-store
 */
```

**Evidence** — `packages/core/session/src/session.ts:133-143`
```ts
  /**
   * Append one typed event to the log and synchronously notify observers via
   * the store-owned, module-private publication hooks. The hot path never blocks
   * on I/O — persistence plugins buffer asynchronously. Once the event enters
   * the log, the append is committed: observer failures are logged and
   * contained per listener, so they do not change the return value or prevent
   * later listeners from observing the same accepted event.
   * Independent Sessions append without notifying store observers. Once a store
   * prepares or enters the instance, writes require a completed creation
   * announcement and remain disabled after removal.
   *
```

### 9.2 启用的能力

| 能力 | 机制 | 关键证据 |
|---|---|---|
| resume | write open 读取完整日志、补 semantic closers、先持久化再构造 Session | `session-data-persisted/src/index.ts:54-75` |
| fork | `buildForkSeed` 复制 inclusive prefix、写 inherited marker、补 forked closers；header `isSeeded` + `inheritedEventCount` | `core/session/src/fork.ts:21-29`；`core/session-data/src/data.ts:204-228` |
| 模型历史重建 | surface fold + `deriveEventMessage` + `deriveMessages` 缓存 | `core/session/src/surface.ts:120-152`；`core/session-store/src/index.ts:558-579` |
| 请求重建 | `request/header` 保存完整 header snapshot，`request/context` 保存路由元数据 | `core/session/src/types.ts:378-394` |
| 审计/回放 | 原始日志保留 shadowed 事件、failed attempt、完整 stream；trace 可查 replacement/source 关系 | `core/session/src/types.ts:323-347`；`core/session/src/surface.ts:78-93` |
| 冷读/查询 | 不构造 live Session，按 persisted log 读取、validate、fold surface | `session-query/session-query/src/cold-read.ts:34-60`；`session-query/session-query/src/index.ts:203-217` |
| 投影/摘要 | 在日志上增量 fold 出 title、list metadata 等派生状态，可持久化 checkpoint | `session/session-projection/src/index.ts:84-104`；`session/session-projection-cache/src/index.ts:249-274` |

## 10. 本文没有展开的边界

- **request header 的规范化与 `canonicalHeader`/`headerEquals`**：属于 request reconstruction，本文只把它当作 log-only 事件。
- **message projection 的插件注册与生命周期**：本文只说明 `deriveEventMessage` 会优先使用 projected message；具体的注册/释放规则见 `session-projection` 页面。
- **存储后端的格式迁移链**：本文只说明 v4 读取与 fail-closed 行为；JSONL 的历史 generation 与 SQLite 的 schema 迁移细节放在 `04-persistence.md`。

## Files read

- `packages/core/session/src/types.ts`
- `packages/core/session/src/session.ts`
- `packages/core/session/src/store.ts`
- `packages/core/session/src/surface.ts`
- `packages/core/session/src/fork.ts`
- `packages/core/session/src/repair.ts`
- `packages/core/session/src/validation.ts`
- `packages/core/session/src/seq-ranges.ts`
- `packages/core/session/src/known-event-types.ts`
- `packages/core/session/README.md`（仅用于 orientation）
- `packages/core/session-store/src/index.ts`
- `packages/core/session-store/src/surface.ts`
- `packages/core/session-store/src/validation.ts`
- `packages/core/session-data/src/data.ts`
- `packages/session/session-data-persisted/src/index.ts`
- `packages/session/session-data-persisted/src/data.ts`
