# 10 · 编排层（jobs / team / workflow / goal / todo）

> 研究对象：DSH `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`（`0.2.3-alpha.4`）。本页覆盖五个相邻但职责不同的编排设施：后台作业（jobs）、共享任务板（Agent Teams）、工作流引擎（workflow）、持久目标（goal）与待办清单（todo）。重点不是工具描述，而是它们各自的状态机、授权边界，以及对 Session / Agent / Tool 原语的依赖方式。

## 1. Jobs：通用后台执行层

### 1.1 所有权：owner 必须是 live Agent

`JobSpec.owner` 是可选 Session id。有 owner 的 job 只能由该 Session 读取和控制；owner 的 Agent 被销毁时，registry 会取消并等待该 job。省略 owner 则创建"无主 job"，任何调用者都可访问，直到服务销毁。

**Evidence** `packages/jobs/jobs/src/types.ts:185-196`
```ts
export interface JobSpec {
  /** Producer kind — also the id prefix (`bash`, …). */
  kind: JobKind
  /** One-line model-facing label (the command; the delegation description). */
  label: string
  /**
   * Owning session. Access is fenced by it, and the owner's live Agent must be
   * the one currently registered under that id: its disposal cancels and
   * awaits the job. Omitting the owner creates an unowned job, open to any
   * caller until service disposal.
   */
  owner?: SessionId
```

owner 在 `start()` 时被解析成"当前注册的精确 Agent 实例"，而不是只校验 Session id 存在；没有 live Agent 就直接拒绝启动。

**Evidence** `packages/jobs/jobs-local/src/index.ts:376-387`
```ts
  private resolveOwner(session: SessionId | undefined): Agent | undefined {
    if (session === undefined) return undefined
    const agents = this.selfCtx.get('agents')
    if (agents === undefined) {
      throw new JobError('background job ownership requires the agent registry (load @deepseek-ai/dsh-agent)', 'JOB_OWNER_REGISTRY_UNAVAILABLE')
    }
    const owner = agents.get(session)
    if (owner === undefined) {
      throw new JobError(`session "${session}" has no live agent (background job owner must be live)`, 'JOB_OWNER_NOT_LIVE')
    }
    return owner
  }
```

访问隔离用 Session id 做 fence：owner 不匹配就抛 `JOB_FOREIGN_SESSION`；无主 job 对所有 caller 开放。

**Evidence** `packages/jobs/jobs-local/src/index.ts:425-429`
```ts
  private assertAccess(job: TrackedJob, caller: SessionId | undefined): void {
    if (job.owner !== undefined && job.owner.id !== caller) {
      throw new JobError(`job ${job.id} belongs to another session`, 'JOB_FOREIGN_SESSION')
    }
  }
```

`start()` 还要求"至少有一个 attached controller 能服务该 owner"，否则拒绝注册，避免 producer 启动了无人能读、无人能杀的工作。controller 的可见性按 scope layer 计算：global controller 服务所有 owner，scoped controller 只服务其 composition 下的 Agent。

**Evidence** `packages/jobs/jobs-local/src/index.ts:217-231`
```ts
  start(spec: JobSpec): JobId {
    const owner = this.resolveOwner(spec.owner)
    if (!this.servesOwner(owner)) {
      throw new JobError(
        'background jobs unavailable: no job controller serves this agent (load @deepseek-ai/dsh-tool-jobs in its composition)',
        'JOB_CONTROLLER_UNAVAILABLE',
      )
    }
    if (spec.kind.length === 0) throw new Error('invalid job kind: expected a non-empty string')
    if (spec.label.length === 0) throw new Error('invalid job label: expected a non-empty string')
    if (spec.outputLimitBytes !== undefined
      && (!Number.isSafeInteger(spec.outputLimitBytes) || spec.outputLimitBytes <= 0)) {
      throw new Error(`invalid outputLimitBytes: expected a positive safe integer, got ${JSON.stringify(spec.outputLimitBytes)}`)
    }
    if (owner !== undefined) this.ensureOwnerCleanup(owner)
```

**Evidence** `packages/jobs/jobs-local/src/index.ts:397-401`
```ts
  private servesOwner(owner?: Agent): boolean {
    if (!this.layers.global.controllers.isEmpty()) return true
    return this.layers.chainLayers(owner === undefined ? undefined : scopeOf(owner.ctx))
      .some(layer => !layer.controllers.isEmpty())
  }
```

### 1.2 状态与结算：first-wins

job 状态是 `running` → 可选 `stopping` → 恰好一个终态（`completed` / `killed` / `failed`）。终态记录包含结算原因（producer / kill / teardown）、producer 是否真的报告了完成，以及可选的 detail。

**Evidence** `packages/jobs/jobs/src/view.ts:14-19`
```ts
/**
 * Job lifecycle: `running`, optionally `stopping`, then exactly one terminal
 * status. Producer-specific facts belong in {@link JobView.progress} and
 * {@link JobView.detail}.
 */
export type JobStatus = 'running' | 'stopping' | 'completed' | 'killed' | 'failed'
```

**Evidence** `packages/jobs/jobs/src/types.ts:40-51`
```ts
export interface JobSettledData extends JobRegisteredData {
  /** Unix epoch milliseconds when the registry committed the terminal record. */
  readonly finishedAt: number
  /** Recorded terminal outcome. */
  readonly status: JobOutcome['status']
  /** Source of the termination request, or producer completion. */
  readonly cause: JobSettleCause
  /** True when done fulfilled; false for rejection or forced failure. Does not certify resource release. */
  readonly producerReported: boolean
  /** Terminal reason, including a recorded kill reason when applicable. */
  readonly detail?: string
}
```

`settle()` 只接受第一次终态；之后即使 producer 迟到也不会覆盖。若是 `killed`，registry 把记录的 kill reason 合并进 `detail`（producer facts 在前）；若 job 在 kill 生效前已完成，则只保留 producer 的 detail，因为那条 kill 理由描述的是"没有落地的 kill"。

**Evidence** `packages/jobs/jobs-local/src/index.ts:619-633`
```ts
  private settle(job: TrackedJob, outcome: JobOutcome, cause: JobSettleCause, producerReported: boolean): void {
    if (isTerminal(job.status)) return
    job.status = outcome.status
    // A killed settlement carries the recorded kill reason in its detail:
    // producer facts first (`signal: SIGTERM; cancelled by the user`). A job
    // that outran its kill request (settled `completed`/`failed`) keeps the
    // producer detail alone — the reason describes a kill that never landed.
    if (outcome.status === 'killed' && job.killReason !== undefined) {
      job.detail = outcome.detail !== undefined
        ? `${outcome.detail}; ${job.killReason}`
        : job.killReason
    } else if (outcome.detail !== undefined) {
      job.detail = outcome.detail
    }
    job.state.progress = undefined
```

终态发布前先释放所有 live waiter，再发 `settled` 事件；`awaited` 告诉完成通知器"这个结算已经被某个 waiter 自己收走了"，避免重复通知。

**Evidence** `packages/jobs/jobs-local/src/index.ts:646-654`
```ts
    const waitResolvers = [...job.waitResolvers]
    job.waitResolvers.clear()
    for (const resolveWait of waitResolvers) resolveWait()
    job.markSettled()
    this.emit({ type: 'settled', job: this.view(job), cause, awaited: waitResolvers.length > 0 }, job.owner)
    // The ring's stream ends with settlement; the signal follows the committed
    // settlement so an observer that wakes on it reads the terminal state.
    this.emitOutput(job)
  }
```

### 1.3 输出环：绝对字节偏移 + 有界保留

每个 job 有一个输出环。chunk 的 `at` 是绝对 UTF-8 字节偏移，append 时按字节长度推进 `total`，并按 live cap 裁剪头部；裁剪只移动 `earliest`，不会重写已分配的 offset。

**Evidence** `packages/jobs/jobs-local/src/ring.ts:55-69`
```ts
  append(text: string, options: JobAppendOptions | undefined, cap: number): boolean {
    if (text.length === 0) return false
    const bytes = Buffer.byteLength(text, 'utf8')
    this.chunks.push({
      at: this.total,
      text,
      bytes,
      ...options?.channel !== undefined ? { channel: options.channel } : {},
      ...options?.gapBefore !== undefined ? { gapBefore: options.gapBefore } : {},
    })
    this.total += bytes
    this.retainedBytes += bytes
    this.trim(cap)
    return true
  }
```

裁剪会丢弃最老的整块；如果单个 chunk 本身超过 cap，则只保留 UTF-8 安全的尾部，并打上 `gapBefore`，让读者知道前面有字节丢失。

**Evidence** `packages/jobs/jobs-local/src/ring.ts:76-93`
```ts
  trim(cap: number): void {
    while (this.retainedBytes > cap && this.chunks.length > 1) {
      const dropped = this.chunks.shift()
      /* v8 ignore next -- the length guard proves shift() returns a chunk; the check only satisfies noUncheckedIndexedAccess. */
      if (dropped === undefined) break
      this.retainedBytes -= dropped.bytes
    }
    const single = this.chunks.length === 1 ? this.chunks[0] : undefined
    if (single !== undefined && single.bytes > cap) {
      const tail = utf8Tail(single.text, cap)
      single.at += single.bytes - tail.bytes
      single.text = tail.text
      single.bytes = tail.bytes
      single.gapBefore = true
      this.retainedBytes = tail.bytes
    }
    this.earliest = this.chunks[0]?.at ?? this.total
  }
```

`readFrom(from)` 返回与 `[from, total)` 相交的 retained chunks，`next` 永远是当前 `total`（chunk 边界）；`from` 低于 `earliest` 时 `lossy: true`。

**Evidence** `packages/jobs/jobs-local/src/ring.ts:100-112`
```ts
  readFrom(from: number): JobOutputRead {
    const chunks = []
    for (const chunk of this.chunks) {
      if (chunk.at + chunk.bytes <= from) continue
      chunks.push({
        at: chunk.at,
        text: chunk.text,
        ...chunk.channel !== undefined ? { channel: chunk.channel } : {},
        ...chunk.gapBefore !== undefined ? { gapBefore: chunk.gapBefore } : {},
      })
    }
    return { chunks, next: this.total, lossy: from < this.earliest }
  }
```

模型消费使用独立 cursor：`read()` 从 `modelCursor` 读并把它推进到 `total`；`readAt()` 不改 cursor。终态后的第一次 `read()` 会额外携带 producer 的 `result`，且只交付一次。

**Evidence** `packages/jobs/jobs-local/src/index.ts:486-498`
```ts
  private readJob(job: TrackedJob): JobRead {
    const read = job.ring.readFrom(job.modelCursor)
    job.modelCursor = job.ring.total
    const result = isTerminal(job.status) && !job.resultDelivered ? job.result : undefined
    if (result !== undefined) job.resultDelivered = true
    if (isTerminal(job.status)) job.ring.trim(this.settledRetainBytes)
    return {
      chunks: read.chunks,
      lossy: read.lossy,
      ...result !== undefined ? { result } : {},
      job: this.view(job),
    }
  }
```

默认保留策略：live 256 KiB、settled 16 KiB；settled 时还会保留模型 cursor 尚未消费的全部字节，直到第一次终态读取。

**Evidence** `packages/jobs/jobs-local/src/index.ts:641-645`
```ts
    // Settlement ends the stream: trim to the settled cap before any observer
    // reads the terminal projection, but never below the bytes the model
    // cursor has not consumed. A job that finishes before its first model
    // read keeps everything the live cap retained until that read.
    job.ring.trim(Math.max(this.settledRetainBytes, job.ring.total - job.modelCursor))
```

**Evidence** `packages/jobs/jobs-local/src/index.ts:34-44`
```ts
/** Default maximum number of active jobs in one exact-owner bucket. */
const DEFAULT_MAX_CONCURRENT_JOBS_PER_OWNER = 10

/** Default live ring retention per job, in UTF-8 bytes. */
const DEFAULT_RETAIN_BYTES = 256 * 1024

/** Default ring retention kept after settlement, in UTF-8 bytes. */
const DEFAULT_SETTLED_RETAIN_BYTES = 16 * 1024

/** Default poll interval for pull sources, in milliseconds. */
const DEFAULT_PUMP_POLL_MS = 150
```

pull source（子进程 `readFrom` 族）由 registry 按固定 cadence 泵入 ring，结算前再排空一次。不同 source 在同一 poll 窗口内按数组顺序写入，因此跨 source 的实时顺序只保证在 `pollMs` 界内。

**Evidence** `packages/jobs/jobs/src/types.ts:108-123`
```ts
/**
 * A pull source the registry pumps into the job's output ring — the subprocess
 * `readFrom` family. The registry owns the cadence and drains every source one
 * last time before settlement closes the ring, so a producer folds nothing
 * into its `done`.
 */
export interface JobOutputSource {
  /** Stream label attached to every chunk this source yields. */
  channel?: JobChannel
  /**
   * Read everything captured since `fromByte` without consuming it.
   * @param fromByte - whole-stream offset to resume from (a prior read's `nextOffset`; 0 first).
   * @returns the delta text, the next offset, the lossy flag, and the spill path the source currently keeps.
   */
  read(fromByte: number): JobSourceRead
}
```

**Evidence** `packages/jobs/jobs-local/src/pump.ts:36-52`
```ts
/**
 * Drain every source in array order, sleep `pollMs` or until `until`
 * settles, repeat, then drain one final time. A lossy source read appends
 * its surviving tail with `gapBefore`, so the discontinuity stays visible to
 * observers. Sources drain in array order each round, so bytes two sources
 * produced inside one poll window land in that order, not in the order they
 * were written: the ring is a best-effort live view whose cross-source
 * reordering is bounded by `pollMs`.
 *
 * The wait holds constant resources however long the job runs: one
 * subscription on `until` for the whole run and one pending timer at a time.
 * @param sources - producer streams, each pumped at its own offset.
 * @param sink - receives each copied chunk and each source's current spill file.
 * @param pollMs - poll interval in milliseconds; a positive finite number.
 * @param until - settles (or rejects, which counts as settlement) when the producer finished; only its `then` is used.
 * @returns the handle whose `done` resolves after the final drain.
 */
```

### 1.4 完成通知

`tool-jobs` 加载时 attach controller，这是 producer 能 `start()` 的前提。

**Evidence** `packages/jobs/tool-jobs/src/index.ts:313-314`
```ts
  // Producers may start work only while a controller is attached.
  ctx.jobs.attachController('tool-jobs')
```

通知器订阅 `{ owners: 'scope' }`，因此一个 preset 的 tool-jobs 不会收到另一个 preset 的 Agent 的 job。`teardown` 结算不通知（owner 已经不存在）；无 owner 的 job 也不通知。

**Evidence** `packages/jobs/tool-jobs/src/index.ts:372-384`
```ts
  const deliverSettlement = (event: SettledEvent): void => {
    if (event.cause === 'teardown' || event.job.owner === undefined) return
    // The destination is the agent registered for the owner session now. An
    // owned job needed the agent registry to start, so the registry is only
    // absent here when it left before settlement — and then no inbox is left.
    const owner = ctx.get('agents')?.get(event.job.owner)
    if (owner === undefined) return
    // A stream longer than the bound cannot fit, so the read stays in the
    // registry. A read whose result makes the notice too long is held for
    // `job_output`, whose result the tool pipeline bounds and spills.
    const held = inlineBytes > 0 && event.job.output.total <= inlineBytes
      ? readBody(ctx.jobs.read(event.job.id, event.job.owner)).text
      : undefined
```

投递策略：owner idle 时默认 `wakeup` 直接 `followup()` 开新 turn；owner running 时 `inject()` 到下一步。`maxConsecutiveWakes` 可以给"通知唤醒 → 又启动 job → 又通知"的自激链设上限，超过后退化为 inject，等下一次用户输入再处理。内联通知默认上限 2048 字节，且不能超过 producer 自己的 `outputLimitBytes`。

**Evidence** `packages/jobs/tool-jobs/src/index.ts:49-66`
```ts
  /** Whether a completion opens a turn on an idle owner (default `wakeup`). */
  completionDelivery?: CompletionDelivery
  /**
   * Turns one owner may have opened by completion wakes before the next
   * notice degrades to injection, reset by any user-authored input. Absent by
   * default: every idle completion wakes its owner. Set it to bound the
   * self-exciting chain where a woken turn starts the job whose completion
   * wakes it again, at the cost of notices past the cap waiting silently for
   * the next user input.
   */
  maxConsecutiveWakes?: number
  /**
   * Largest complete completion notice, in UTF-8 bytes, that carries the
   * job's output and final result inline (default 2048); a larger one, or one
   * over the producer's `outputLimitBytes`, leaves them for `job_output`. 0
   * never inlines.
   */
  inlineOutputBytes?: number
```

**Evidence** `packages/jobs/tool-jobs/src/index.ts:400-413`
```ts
    if (delivery === 'wakeup' && owner.status === 'idle') {
      if (wakeBudget === undefined) {
        owner.followup(message)
        return
      }
      const spent = spentWakes.get(owner) ?? 0
      if (spent < wakeBudget) {
        spentWakes.set(owner, spent + 1)
        owner.followup(message)
        return
      }
    }
    owner.inject(message)
  }
```

通知内容：若 job 输出总量不超过 `inlineOutputBytes`，通知会在 2048 字节（默认）内直接携带输出与最终 result；否则只发一行摘要，让模型用 `job_output` 读取。pending notice 会记录 message id 与 held read；`job_output` 一旦覆盖了它，会把尚未被消费的通知从 inbox 移除，避免重复。

**Evidence** `packages/jobs/tool-jobs/src/index.ts:527-536`
```ts
        const body = readBody(jobs.read(id, exec.agent?.id))
        // This result carries any settlement the released wait suppressed.
        if (releasedBy !== undefined) suppressedSettlements.delete(id)
        const notice = pending.get(id)
        if (notice !== undefined) {
          pending.delete(id)
          // This result covers everything the pending notice reports.
          ctx.get('agents')?.get(notice.owner)?.inbox.remove(notice.messageId)
          body.text = `${notice.held ?? ''}${body.text}`
        }
```

去重规则集中在订阅回调：模型自己用 `job_kill` 请求的结算不再通知（工具结果已经告知）；已经被 live wait 收走的结算（`awaited`）不再通知；如果某个 `job_output` 的 wait 刚被 next-step 输入打断、其读取尚未提交，则暂存结算，等读取提交后不再重复。

**Evidence** `packages/jobs/tool-jobs/src/index.ts:415-432`
```ts
  ctx.jobs.events.subscribe({ owners: 'scope' }, (event) => {
    if (event.type === 'removed') {
      killedByModel.delete(event.job.id)
      pending.delete(event.job.id)
      return
    }
    if (event.type !== 'settled') return
    // The model's own kill result and a live waiter's collection both deliver
    // this settlement; only a settlement no caller collected is held for a
    // released read that has not committed yet. Holding an already-delivered
    // settlement would repeat it when that read never commits.
    if (killedByModel.delete(event.job.id) || event.awaited) return
    if (releasedReads.has(event.job.id)) {
      suppressedSettlements.set(event.job.id, event)
      return
    }
    deliverSettlement(event)
  })
```

### 1.5 对 Session / Agent 的依赖

job 的 durable 生命周期记录直接 append 到 owner 的 Session：`job/registered` 在注册时写，`job/settled` 在结算时写。写失败只 warning，不会孤儿化已经启动的工作，也不会阻止 waiter 释放。

**Evidence** `packages/jobs/jobs-local/src/index.ts:460-471`
```ts
  private recordSessionEvent(
    job: TrackedJob,
    settlement?: Pick<JobSettledData, 'finishedAt' | 'status' | 'cause' | 'producerReported' | 'detail'>,
  ): void {
    const owner = job.owner
    if (owner === undefined) return
    const session = owner.session
    const data: JobRegisteredData = {
      jobId: job.id, owner: owner.id,
      kind: job.kind, label: job.label, startedAt: job.startedAt,
      ...job.toolCall !== undefined ? { toolCall: job.toolCall } : {},
    }
```

**解读**：jobs 层不依赖 subagent，也不依赖 workflow；它只依赖 Agent registry、Session append 和 Tool 侧 controller。因此 bash、workflow、subagent 等 producer 都能复用它，而 `tool-jobs` 是唯一的"人机接口"。

## 2. Team：共享任务板

### 2.1 模式与 root

Agent Teams 是 `ctx.agentTeams` 服务，注入了 `agents`、`sessions`、`sessionPersistence`、`sessionProjections`、`subagents`。一个 Team 隐含地以某个顶层 root Session 为身份；`isEnabled()` 总是读取 caller 的 subagent tree root 的 `agent/mode` 投影。

**Evidence** `packages/team/agent-team/src/index.ts:32-32`
```ts
const DEFAULT_MAX_TASKS = 256
```

**Evidence** `packages/team/agent-team/src/index.ts:46-52`
```ts
export class TeamService extends TypertRemoteService {
  static inject = ['agents', 'sessions', 'sessionPersistence', 'sessionProjections', 'subagents']

  static Config: z<Config> = z.object({
    maxTasks: z.number().step(1).min(1).default(DEFAULT_MAX_TASKS),
    defaultEnabled: z.boolean().default(false),
  })
```

**Evidence** `packages/team/agent-team/src/index.ts:94-97`
```ts
  isEnabled(caller: Agent): boolean {
    const root = this.ctx.subagents.rootOf(caller)
    return this.projection.stateOf(root.session).enabled === true
  }
```

只有 root 能改 Team 模式；`setEnabled()` 先检查 `rootOf(agent) === agent`，再 append `team/mode` 并 flush。子代理继承 root 的选择，不单独保存模式。

**Evidence** `packages/team/agent-team/src/index.ts:111-118`
```ts
  @Remote
  async setEnabled(agent: Agent, enabled: boolean, signal?: AbortSignal): Promise<void> {
    const root = this.ctx.subagents.rootOf(agent)
    if (root !== agent) throw new TeamError('change Team mode from the root Session', 'TEAM_LEAD_REQUIRED')
    signal?.throwIfAborted()
    if (this.isEnabled(root) !== enabled) root.session.append('team/mode', { enabled })
    await this.ctx.sessions.flush(root.session)
  }
```

`defaultEnabled: true` 会在顶层 Agent startup 创建时自动开启 Team；通过 `origin === 'subagent'` 排除子代理，通过已有 `enabled` 投影排除 resume 的旧 Session。

**Evidence** `packages/team/agent-team/src/index.ts:74-87`
```ts
  protected async [Service.init](): Promise<void> {
    const ctx = this.ctx
    this.projection = await ctx.sessionProjections.register(teamProjectionDefinition)
    this.journal = new TeamJournal(ctx, this.projection)
    this.tasks = new TeamTaskBoard(ctx, this.journal, this.maxTasks)
    if (this.defaultEnabled) {
      ctx.on('agent/created', async ({ agent, source, signal }) => {
        // Child activation ownership is registered after agent/created settles.
        if (source !== 'startup' || agent.session.header.origin === 'subagent') return
        if (this.projection.stateOf(agent.session).enabled !== undefined) return
        await this.setEnabled(agent, true, signal)
      })
    }
  }
```

### 2.2 任务创建与 CAS

任务 id 是递增的 `task-N`（从 1 开始），创建即 `revision: 1`、`status: pending`、无 owner。描述长度上限 16 KiB，subject 上限 200 字符；每个 Team 同时保留的非删除任务上限默认 256。

**Evidence** `packages/team/agent-team/src/projection.ts:69-76`
```ts
export function emptyTeamState(rootId: SessionId, inheritedEventCount = 0): TeamProjectionState {
  return {
    inheritedEventCount,
    id: brandString<TeamId>(rootId),
    tasks: [],
    nextTaskNumber: 1,
  }
}
```

**Evidence** `packages/team/agent-team/src/task-board.ts:64-77`
```ts
      const id = brandString<TeamTaskId>(`task-${state.nextTaskNumber}`)
      if (state.tasks.some(task => task.id === id)) {
        throw new TeamError('Team task id space exhausted', 'TEAM_TASK_LIMIT')
      }
      const task: TeamTaskSnapshot = {
        id,
        revision: 1,
        subject: requiredText(request.subject, 'subject', 200),
        description: requiredText(request.description, 'description', 16_384),
        status: 'pending',
        blockedBy: this.dependencies(request.blockedBy ?? [], state),
        writeScopes: this.writeScopes(request.writeScopes ?? []),
      }
      this.assertTaskGraph(state, task)
```

所有更新都是 compare-and-set：`expectedRevision` 不等于当前 revision 就抛 `TEAM_TASK_STALE_REVISION`；已删除任务抛 `TEAM_TASK_DELETED`。授权规则是"Team Lead 或当前 owner"； reassign 只有 Lead 能做。

**Evidence** `packages/team/agent-team/src/task-board.ts:129-140`
```ts
      if (current.revision !== request.expectedRevision) {
        throw new TeamError(
          `stale team task "${current.id}" revision ${request.expectedRevision}; current revision is ${current.revision}`,
          'TEAM_TASK_STALE_REVISION',
        )
      }
      if (current.status === 'deleted') throw new TeamError(`team task "${current.id}" is deleted`, 'TEAM_TASK_DELETED')
      const lead = caller === root
      const owner = current.ownerId === caller.id
      const authorizeOwner = (): void => {
        if (!lead && !owner) throw new TeamError('task mutation requires its owner or Team Lead', 'TEAM_TASK_UNAUTHORIZED')
      }
```

`claim` 要求任务未被他人占用、状态为 `pending`、且所有 blocker 都已完成；成功后写 `in_progress` 与 owner 名（名字取 `namesOf(caller).self`）。`delete` 在仍被其他任务依赖时拒绝，避免留下悬空 blocker。

**Evidence** `packages/team/agent-team/src/task-board.ts:143-157`
```ts
        case 'claim': {
          if (current.ownerId !== undefined && current.ownerId !== caller.id) {
            throw new TeamError(`team task "${current.id}" is owned by another member`, 'TEAM_TASK_ALREADY_CLAIMED')
          }
          if (current.status !== 'pending') {
            throw new TeamError(`team task "${current.id}" is ${current.status}; claim requires pending`, 'TEAM_TASK_BLOCKED')
          }
          if (!taskReady(state, current)) {
            throw new TeamError(`team task "${current.id}" has unfinished dependencies; complete them before claiming`, 'TEAM_TASK_BLOCKED')
          }
          const name = this.ctx.subagents.namesOf(caller).self
          next = { ...this.withoutOwner(current), status: 'in_progress', ownerId: caller.id,
            ...name === caller.id ? {} : { ownerName: name } }
          break
        }
```

**Evidence** `packages/team/agent-team/src/task-board.ts:208-217`
```ts
        case 'delete': {
          authorizeOwner()
          const dependent = state.tasks.find(task =>
            task.status !== 'deleted' && task.id !== current.id && task.blockedBy.includes(current.id))
          if (dependent !== undefined) {
            throw new TeamError(`team task "${current.id}" still blocks "${dependent.id}"`, 'TEAM_TASK_HAS_DEPENDENTS')
          }
          next = { ...current, status: 'deleted' }
          break
        }
```

`reassign` 是 Lead-only，且只允许 pending / in_progress 任务；省略 owner 等于 unassign（回到 pending），指定 owner 时还要求任务已经 ready。

**Evidence** `packages/team/agent-team/src/task-board.ts:192-207`
```ts
        case 'reassign': {
          if (!lead) throw new TeamError('only the Team Lead can reassign tasks', 'TEAM_LEAD_REQUIRED')
          if (current.status !== 'pending' && current.status !== 'in_progress') {
            throw new TeamError(
              'only a pending or in-progress task can be reassigned',
              'TEAM_TASK_INVALID_TRANSITION',
            )
          }
          if (request.owner === undefined) {
            next = this.withoutOwner({ ...current, status: 'pending' })
            break
          }
          if (!taskReady(state, current)) throw new TeamError(`team task "${current.id}" is blocked`, 'TEAM_TASK_BLOCKED')
          next = { ...this.withoutOwner(current), status: 'in_progress', ...await this.resolveAssignee(root, request.owner, signal) }
          break
        }
```

`reassign` 的 owner 必须通过同一套 subagent 发现解析：root 自身，或一个 continuable descendant；one-shot 与 external 成员不能被指派。

**Evidence** `packages/team/agent-team/src/task-board.ts:236-242`
```ts
  private async resolveAssignee(root: Agent, target: SessionId, signal?: AbortSignal): Promise<{ ownerId: SessionId; ownerName?: string }> {
    if (target === root.id) return { ownerId: target, ownerName: this.ctx.subagents.namesOf(root).self }
    const descendants = await this.ctx.subagents.listDescendants(root.id, signal)
    const member = descendants.find(entry => entry.kind !== 'diagnostic' && entry.mode === 'continuable' && entry.id === target)
    if (member !== undefined) return { ownerId: target, ...member.path === undefined ? {} : { ownerName: member.path } }
    throw new TeamError(`agent "${target}" is not a continuable descendant of this task board's root`, 'TEAM_MEMBER_NOT_FOUND')
  }
```

### 2.3 依赖图

每次创建或修改后都对"完整 active 任务图"做校验：blocker 不能是自己、不能重复、必须存在且未删除；随后用 DFS 三色标记检测环。任一违规都拒绝提交，而不是只校验被改的那条边。

**Evidence** `packages/team/agent-team/src/task-graph.ts:33-52`
```ts
  for (const task of tasks.values()) {
    if (task.status === 'deleted') continue
    const seen = new Set<TeamTaskId>()
    for (const blockerId of task.blockedBy) {
      if (blockerId === task.id) {
        throw new TeamTaskGraphError(`team task "${task.id}" cannot block itself`, 'cycle')
      }
      if (seen.has(blockerId)) {
        throw new TeamTaskGraphError(`team task "${task.id}" repeats blocker "${blockerId}"`, 'duplicate')
      }
      const blocker = tasks.get(blockerId)
      if (blocker === undefined || blocker.status === 'deleted') {
        throw new TeamTaskGraphError(
          `blocker task "${blockerId}" for "${task.id}" is missing or deleted`,
          'missing',
        )
      }
      seen.add(blockerId)
    }
  }
```

**Evidence** `packages/team/agent-team/src/task-graph.ts:54-68`
```ts
  const visiting = new Set<TeamTaskId>()
  const visited = new Set<TeamTaskId>()
  const visit = (id: TeamTaskId): void => {
    if (visiting.has(id)) {
      throw new TeamTaskGraphError(`task dependency cycle includes "${id}"`, 'cycle')
    }
    if (visited.has(id)) return
    const task = tasks.get(id)
    if (task === undefined || task.status === 'deleted') return
    visiting.add(id)
    for (const blockerId of task.blockedBy) visit(blockerId)
    visiting.delete(id)
    visited.add(id)
  }
  for (const task of tasks.values()) visit(task.id)
```

`ready` 的定义是"所有 blocker 的当前状态都是 completed"；readiness 只影响能否 claim，不会自动启动 owner。

**Evidence** `packages/team/agent-team/src/task-view.ts:22-24`
```ts
export function taskReady(state: TeamState, task: TeamTaskSnapshot): boolean {
  return task.blockedBy.every(id => state.tasks.find(candidate => candidate.id === id)?.status === 'completed')
}
```

### 2.4 写作用域：advisory，不是锁

`writeScopes` 是 workspace-relative 前缀，禁止绝对路径、盘符、`.` 与 `..` 段；反斜杠被统一成 `/`，末尾斜杠去掉。

**Evidence** `packages/team/agent-team/src/validation.ts:26-34`
```ts
export function writeScope(value: string): string {
  const normalized = value.replaceAll('\\', '/').replace(/^\.\//u, '').replace(/\/+$/u, '')
  const segments = normalized.split('/')
  if (normalized.length === 0 || normalized.startsWith('/') || /^[a-z]:/iu.test(normalized)
    || segments.some(segment => segment.length === 0 || segment === '.' || segment === '..')) {
    throw new TeamError(`invalid workspace-relative write scope ${JSON.stringify(value)}`, 'TEAM_INVALID_WRITE_SCOPE')
  }
  return normalized
}
```

重叠判定按路径组件包含：`a` 与 `a/b` 视为重叠，`a` 与 `ab` 不重叠。

**Evidence** `packages/team/agent-team/src/task-view.ts:12-14`
```ts
function scopesOverlap(left: string, right: string): boolean {
  return left === right || left.startsWith(`${right}/`) || right.startsWith(`${left}/`)
}
```

`projectTaskView()` 只在 pending / in_progress 任务上，与其他 in_progress 任务比较 write scopes，生成 `writeScopeWarnings`。它明确是 warning，不是 mutation 拦截；Team policy 也写明"Write-scope overlap is advisory, not a lock"。

**Evidence** `packages/team/agent-team/src/task-view.ts:38-45`
```ts
  if (task.status === 'pending' || task.status === 'in_progress') {
    for (const other of state.tasks) {
      if (other.id === task.id || other.status !== 'in_progress') continue
      if (task.writeScopes.some(left => other.writeScopes.some(right => scopesOverlap(left, right)))) {
        warnings.add(`write scopes overlap with ${other.id}`)
      }
    }
  }
```

**Evidence** `packages/team/tool-agent-team/src/index.ts:28-34`
```ts
const TEAM_POLICY = `Agent Teams is available in this session.

The Team Lead and all teammates share the same working directory and filesystem. Edits are immediately visible to every member. Split write work into disjoint scopes, record expected write scopes on shared tasks, and use task dependencies when work must be ordered. Write-scope overlap is advisory, not a lock.

Use the names returned by subagent, subagent_fork, or list_agents as owner when assigning or filtering shared tasks. The root can reassign tasks to itself or any continuable descendant; other agents claim ready tasks themselves. Shared-task workflow is list, get, claim with the current revision, perform the work, then complete. Task readiness never starts an owner. The root agent must wait for required teammates before giving the final answer.

Task changes do not end wait_agent calls, add inbox messages, or start idle agents. Use send_message when another agent needs to act on a task.`
```

### 2.5 journal 与 projection

同一 Lead 的所有任务事务都排进一条 per-Session promise 链，保证"读状态 → 校验 → append"不会交错；一条失败不会阻塞后续事务。

**Evidence** `packages/team/agent-team/src/journal.ts:45-55`
```ts
  async transact<T>(rootId: SessionId, operation: () => Promise<T>): Promise<T> {
    const prior = this.tails.get(rootId) ?? Promise.resolve()
    const run = prior.then(operation, operation)
    const tail = run.then(() => undefined, () => undefined)
    this.tails.set(rootId, tail)
    try {
      return await run
    } finally {
      if (this.tails.get(rootId) === tail) this.tails.delete(rootId)
    }
  }
```

提交是"append + session flush"两段式：append 成功后如果 flush 失败或没有 durability listener 参与，抛 `TEAM_TASK_PERSISTENCE_UNCONFIRMED`——任务已经可见，但持久性未知，调用者必须先重读再决定是否重试。

**Evidence** `packages/team/agent-team/src/journal.ts:63-75`
```ts
  async appendAndFlush(root: Agent, task: TeamTaskSnapshot): Promise<void> {
    root.session.append('team/task', { version: 2, teamId: brandString<TeamId>(root.id), task })
    try {
      const participated = await this.ctx.sessions.flush(root.session)
      if (!participated) throw new Error('No session durability listener participated')
    } catch (error: unknown) {
      throw new TeamError(
        `task "${task.id}" revision ${task.revision} is visible, but persistence was not confirmed; read the task before retrying`,
        'TEAM_TASK_PERSISTENCE_UNCONFIRMED',
        { cause: error },
      )
    }
  }
```

projection 是严格重放：新任务必须从 revision 1 开始，后续 revision 必须连续 +1，然后重新校验整张图；任何非法事件把 `failure` 写进投影，之后保持最后一个合法任务集，同时 host 读取会抛 `TEAM_STATE_CORRUPT`。

**Evidence** `packages/team/agent-team/src/projection.ts:130-139`
```ts
function applyTask(state: TeamProjectionState, task: TeamTaskSnapshot): TeamProjectionState {
  const index = state.tasks.findIndex(candidate => candidate.id === task.id)
  const prior = state.tasks[index]
  if (prior === undefined && task.revision !== 1) {
    throw new Error(`team task "${task.id}" must begin at revision 1`)
  }
  if (prior !== undefined && task.revision !== prior.revision + 1) {
    throw new Error(`team task "${task.id}" revision is not contiguous`)
  }
  assertTaskGraphCandidate(state.tasks, task)
```

**Evidence** `packages/team/agent-team/src/projection.ts:104-121`
```ts
function applyProjectionEvent(state: TeamProjectionState, event: SessionEvent): TeamProjectionState {
  try {
    if (event.type === 'team/mode') {
      if (event.seq < state.inheritedEventCount) return state
      return { ...state, ...parsePersisted(event.type, teamModeSchema, event.data) }
    }
    if (state.failure !== undefined || event.type !== 'team/task') return state
    const selector = parsePersisted(event.type, teamEventSelectorSchema, event.data)
    if (selector.teamId !== state.id) return state
    if (selector.version !== 2) {
      throw new Error(`unsupported Agent Teams event version ${String(selector.version)}`)
    }
    return applyTask(state, parsePersisted(event.type, teamTaskEventSchema, event.data).task)
  } catch (error: unknown) {
    /* v8 ignore next -- the owned Team transition throws Error instances. */
    return { ...state, failure: state.failure ?? (error instanceof Error ? error.message : String(error)) }
  }
}
```

### 2.6 工具按模式动态挂载

Team 的四个工具不是全局常驻，而是按每个 Agent 的 root 模式挂载：`AgentToolRegistry.set(agent, enabled ? TEAM_TOOL_NAMES : [])`。事件触发点覆盖 Agent 创建、subagent 启动、`team/mode` 变化与 Agent 销毁。

**Evidence** `packages/team/tool-agent-team/src/index.ts:119-129`
```ts
  const tools = new AgentToolRegistry()
  const sync = (agent: Agent): void => { tools.set(agent, enabled(agent) ? TEAM_TOOL_NAMES : []) }
  const syncAll = (): void => { for (const agent of ctx.agents.list()) sync(agent) }
  ctx.on('agent/created', ({ agent }) => { sync(agent) })
  ctx.on('subagent/start', ({ id }) => {
    const child = ctx.agents.get(id)
    if (child !== undefined) sync(child)
  })
  // A root mode change reaches every descendant; a disposed root leaves its children without Team mode.
  ctx.on('session/event', (_session, event) => { if (event.type === 'team/mode') syncAll() }, { global: true })
  ctx.on('agent/disposed', syncAll)
```

`team_task_update` 的模型参数就是 CAS 语义：必须给 `expected_revision`，action 枚举完整覆盖 claim/release/edit/set_dependencies/complete/reopen/reassign/delete。

**Evidence** `packages/team/tool-agent-team/src/index.ts:222-240`
```ts
  ctx.effect(() => tools.register(defineTool({
    name: 'team_task_update',
    environment: 'independent',
    description: 'Compare-and-set a shared task action using the latest revision from team_task_get or team_task_list.',
    parameters: {
      task_id: { type: 'string', required: true, description: 'Shared task id.' },
      expected_revision: { type: 'integer', required: true, description: 'Current task revision used as the CAS precondition.' },
      action: {
        type: 'string',
        required: true,
        enum: ['claim', 'release', 'edit', 'set_dependencies', 'complete', 'reopen', 'reassign', 'delete'],
        description: 'Task transition to apply.',
      },
      subject: { type: 'string', description: 'Replacement title for edit.' },
      description: { type: 'string', description: 'Replacement details for edit.' },
      blocked_by: { type: 'array', items: { type: 'string' }, description: 'Complete blocker list for set_dependencies.' },
      write_scopes: { type: 'array', items: { type: 'string' }, description: 'Replacement workspace-relative write scopes for edit. Omit to keep current scopes; [] clears them.' },
      owner: { type: 'string', description: 'Agent name of the root or any continuable descendant for root-only reassign; omit to unassign.' },
    },
```

## 3. Workflow：脚本化 fan-out

### 3.1 服务契约：只观察，不控制

`WorkflowEngine.start()` 接收脚本体、meta、args、parent Agent 与可选 signal，返回一个 holder-owned 的 `WorkflowRun`。`result` 永远不 reject，取消与 disposal 是显式 API；`workflow/*` 事件只是观察面，绝不暴露 run 控制。

**Evidence** `packages/workflow/workflow/src/runtime-types.ts:36-49`
```ts
/**
 * Holder-owned live workflow. `result` never rejects; consumers may cancel
 * and must call idempotent `dispose()` to await script and child quiescence.
 */
export interface WorkflowRun {
  readonly id: WorkflowRunId
  /** The validated meta block available before the script body runs. */
  readonly meta: WorkflowMeta
  readonly result: Promise<WorkflowResult>
  /** Cancel the run and its children. */
  cancel(reason?: string): void
  /** Cancel if needed and await script and child cleanup. */
  dispose(): Promise<void>
}
```

**Evidence** `packages/workflow/workflow/src/index.ts:163-174`
```ts
export abstract class WorkflowEngine extends Service {
  constructor(ctx: Context) {
    super(ctx, 'workflowEngine')
  }

  /**
   * Parse and execute a workflow script.
   * @param request - the script, its `args`, the parent agent, and an
   *   optional cancel signal.
   * @returns the live run; its `result` resolves when the script settles.
   */
  abstract start(request: WorkflowStartRequest): WorkflowRun
```

stop reason 是封闭三值：`completed`（脚本跑到最终 return）、`cancelled`（显式 cancel 或 signal）、`error`（脚本抛错、fatal `WorkflowError`、或结果无法 materialize）。非 completed 的结果带 `error`，consumer 应映射为 `isError` tool result，而不是展示部分输出。

**Evidence** `packages/workflow/workflow/src/types.ts:58-77`
```ts
/**
 * Why a run settled. CLOSED union (engine-owned, consumers may exhaust):
 * `completed` = the script ran to its final `return`; `cancelled` = the run
 * was cancelled (caller `cancel()`/signal); `error` = the script threw, a
 * fatal `WorkflowError` propagated, or the result failed materialization.
 */
export type WorkflowStopReason = 'completed' | 'cancelled' | 'error'

/**
 * The outcome resolved by a live workflow run. `value` is
 * the script's materialized return value (plain host-realm JSON data; `null`
 * when the script returned `undefined`) — meaningful only for `completed`.
 * A non-`completed` reason carries the failure in `error`; the consumer maps
 * it to an `isError` tool result rather than reporting partial output.
 */
export interface WorkflowResult {
  /** The script's return value (host JSON data; `null` for no return). */
  value: unknown
  /** Why the run settled. */
  stopReason: WorkflowStopReason
```

`agentsStarted` 在优雅结束时是脚本侧计数（包含仍在排队等并发槽的调用），在 termination path 上退化为 host 观察到的计数——被终止脚本内部的排队调用无法得知。

**Evidence** `packages/workflow/workflow/src/types.ts:78-92`
```ts
  /** The failure message (present iff `stopReason` is not `completed`). */
  error?: string
  /**
   * The code of the fatal {@link WorkflowError} that ended an `error` run;
   * absent when the script's own exception or the engine runtime ended it.
   */
  errorCode?: WorkflowErrorCode
  /**
   * How many `agent()` calls the run accepted over its whole lifetime. On a
   * graceful settlement this is the script-side count (calls still queued for
   * a concurrency slot included); on a termination path (cancellation or
   * process failure) it degrades to the host-observed count — calls queued
   * inside a terminated script are unknowable then.
   */
  agentsStarted: number
```

错误码覆盖脚本解析、meta、参数、schema、agent/item cap、agent 启动与结果、结果不可序列化、取消与普通 run 失败。

**Evidence** `packages/workflow/workflow/src/index.ts:111-123`
```ts
export type WorkflowErrorCode =
  | 'SCRIPT_PARSE'
  | 'META_INVALID'
  | 'INVALID_ARGUMENT'
  | 'UNSUPPORTED_OPTION'
  | 'UNSUPPORTED_SCHEMA'
  | 'AGENT_CAP'
  | 'ITEM_CAP'
  | 'AGENT_START'
  | 'AGENT_RESULT'
  | 'RESULT_UNSERIALIZABLE'
  | 'CANCELLED'
  | 'RUN_FAILED'
```

### 3.2 脚本钩子

脚本是 plain JavaScript body（不是 TypeScript，不能带 `export const meta`），支持 top-level await，并以 `return <json>` 结束。可用钩子只有：`agent()`、`pipeline()`、`parallel()`、`phase()`、`log()`、`args`。

**Evidence** `packages/workflow/tool-workflow/src/index.ts:339-344`
```ts
      script: {
        type: 'string',
        required: true,
        description: 'The plain JavaScript body, not TypeScript and without an `export const meta` statement; top-level await is allowed. '
          + 'End with `return <value>`; the JSON-serializable value is this tool\'s result.',
      },
```

**Evidence** `packages/workflow/tool-workflow/src/index.ts:160-168`
```ts
const DESCRIPTION = `Run a JavaScript workflow script that orchestrates subagents at scale. Use this for work that fans out across many independent pieces — an audit over many files, a migration, multi-angle research, adversarial verification of findings — where you write the orchestration as a script instead of delegating turn by turn.

Script-body hooks:
- \`agent(prompt, opts?): Promise<any>\` — run one subagent to completion. Without \`opts.schema\` it resolves to the child's final text; with \`opts.schema\` (an object-rooted JSON Schema using ONLY type/properties/required/additionalProperties/items/enum/const/oneOf) it resolves to the validated object. Resolves \`null\` when the child fails (filter with \`.filter(Boolean)\`). Other opts: \`label\` (display), \`phase\` (progress group), and independent \`provider\`/\`model\` LLM target overrides.
- \`pipeline(items, ...stages): Promise<any[]>\` — run each item through the stages independently with NO barrier between stages (prefer this for multi-stage work). Each stage receives \`(prev, item, index)\`. A stage throw drops that ITEM to \`null\` and skips its remaining stages.
- \`parallel(thunks): Promise<any[]>\` — run zero-argument functions concurrently and await ALL of them (a barrier; use only when a stage genuinely needs every prior result together). A throwing thunk resolves to \`null\`.
- \`phase(title)\` — start a progress phase; \`log(message)\` — narrate progress; \`args\` — the tool call's \`args\` input, verbatim.

Misused hooks (bad arguments, unknown options, unsupported schemas, tripped caps) end the whole script instead of producing \`null\`. The script has no filesystem, network, timer, or Node.js APIs; the agents do the work.`
```

语义要点：单个 child 失败 → `agent()` resolve `null`；单个 stage 抛错 → 该 item 变 `null` 且跳过后续 stage；但参数错误、未知选项、schema 不支持、cap 触发都是 fatal，直接终止整个脚本。

### 3.3 执行：PTC 沙箱 + caller-owned 子代理

`workflow-ptc` 把脚本放进共享的沙箱 Node PTC executor 中运行；`static inject` 声明 `subagents`、`ptcRuntime`、`sandboxPolicy`、`workingDirectory`。默认 provider 是 `spawn`。

**Evidence** `packages/workflow/workflow-ptc/src/index.ts:105-108`
```ts
class PtcWorkflowEngine extends WorkflowEngine {
  static inject = ['subagents', 'ptcRuntime', 'sandboxPolicy', 'workingDirectory']

  static Config: z<Config> = z.object({
```

默认上限：单次 `parallel()` / `pipeline()` 最多 4096 item；单 run 最多 1000 个 `agent()`；并发上限自动取 `min(16, max(1, cores - 2))`；同步片段 VM 超时 5 秒。

**Evidence** `packages/workflow/workflow-ptc/src/index.ts:35-46`
```ts
export interface Config {
  /** The `ctx.subagents` provider children run on (default `spawn`). */
  provider?: string
  /** Concurrent `agent()` ceiling; `0` (the default) auto-resolves to `min(16, max(1, cores - 2))`. */
  maxConcurrentAgents?: number
  /** Total `agent()` calls one run may start — the runaway-loop backstop (default 1000). */
  maxTotalAgents?: number
  /** Items accepted by a single `parallel()`/`pipeline()` call (default 4096). */
  maxItemsPerCall?: number
  /** VM timeout for the script's initial synchronous slice (default 5000 ms). */
  syncTimeoutMs?: number
}
```

`start()` 在发布 run 之前同步校验 meta、脚本 parse、provider 存在、总 agent cap；这些失败直接抛出，不会产生 run，也不会让模型看到半截结果。

**Evidence** `packages/workflow/workflow-ptc/src/index.ts:136-150`
```ts
  start(request: WorkflowStartRequest): WorkflowRun {
    const meta = validateMeta(request.meta)
    assertBodyParses(request.script, meta.name)
    const subagentProvider = resolveSubagentProvider(this.ctx, this.config.provider, request.subagentProvider)
    const maxTotalAgents = resolveMaxTotalAgents(request.maxTotalAgents, this.config.maxTotalAgents)
    const id = brandString<WorkflowRunId>(randomUUID())
    const info: WorkflowRunInfo = { id, meta }
    const limits: WorkerLimits = {
      maxConcurrentAgents: this.config.maxConcurrentAgents === 0
        ? Math.min(16, Math.max(1, availableParallelism() - 2))
        : this.config.maxConcurrentAgents,
      maxTotalAgents,
      maxItemsPerCall: this.config.maxItemsPerCall,
      syncTimeoutMs: this.config.syncTimeoutMs,
    }
```

每个 `agent()` 子代理都以 `delivery: 'caller'` 启动：结果只回到 workflow，不进父代理的 catalog 通知流。prompt 以 text block 传入，`cwd` 使用父 Agent 的工作目录；`schema` 映射到 `outputSchema`，`provider` / `model` 映射到 `agentOptions`。

**Evidence** `packages/workflow/workflow-ptc/src/host.ts:215-233`
```ts
  private async startChild(request: ChildStartRequest): Promise<PtcJsonValue> {
    this.requireActive()
    const callId = ++this.started
    const run = await this.subagents.startActivation({
      provider: this.provider,
      label: `${this.meta.name} child ${callId}`,
      delivery: 'caller',
      signal: this.controller.signal,
      cwd: await this.cwd,
      prompt: [{ type: 'text', text: request.prompt }],
      parent: this.parent,
      ...request.schema === undefined ? {} : { outputSchema: request.schema },
      ...request.provider === undefined && request.model === undefined ? {} : {
        agentOptions: {
          ...request.provider === undefined ? {} : { provider: request.provider },
          ...request.model === undefined ? {} : { model: request.model },
        },
      },
    })
```

child 结果被裁剪成 JSON：`output`、`stopReason`、可选 `structured`。workflow 取消时用 `Promise.race` 让子代理 result 与 abort 竞争，避免取消后仍卡在 child 上。

**Evidence** `packages/workflow/workflow-ptc/src/host.ts:244-260`
```ts
  private async childResult(record: ChildRecord): Promise<PtcJsonValue> {
    const signal = this.controller.signal
    signal.throwIfAborted()
    const aborted = Promise.withResolvers<never>()
    const onAbort = (): void => { aborted.reject(signal.reason) }
    signal.addEventListener('abort', onAbort, { once: true })
    try {
      const result = await Promise.race([record.run.result, aborted.promise])
      return json({
        output: result.output,
        stopReason: result.stopReason,
        ...result.structured === undefined ? {} : { structured: result.structured },
      })
    } finally {
      signal.removeEventListener('abort', onAbort)
    }
  }
```

取消语义：`cancel(reason)` 第一次生效，abort controller 并立即 dispose 已发布 child；`dispose()` 复用同一个 result 完成 promise，可重复调用。

**Evidence** `packages/workflow/workflow-ptc/src/host.ts:166-181`
```ts
  cancel(reason = 'workflow cancelled'): void {
    if (this.terminal || this.cancelReason !== undefined) return
    this.cancelReason = reason
    this.controller.abort(reason)
    for (const record of this.children.values()) void this.disposeChild(record)
  }

  /**
   * Cancel unfinished work and await the program and child cleanup.
   * @returns One shared completion promise for repeated disposal calls.
   */
  dispose(): Promise<void> {
    this.cancel('workflow disposed')
    this.disposed ??= this.result.then(() => {})
    return this.disposed
  }
```

settle 的 finally 会停掉外部 abort 监听、abort runtime、dispose 所有 child（包括取消后才 publish 的 pending start），再等待所有 pending bindings；最后把所有仍 live 的 agent 以 `cancelled` 结束，保证 start/end 事件配对。

**Evidence** `packages/workflow/workflow-ptc/src/host.ts:325-335`
```ts
    } finally {
      this.terminal = true
      this.signal?.removeEventListener('abort', this.externalAbort)
      this.controller.abort('workflow settled')
      // Disposing published children releases binding waits; pending starts may publish more.
      for (const record of this.children.values()) void this.disposeChild(record)
      while (this.pending.size > 0) await Promise.allSettled([...this.pending])
      await Promise.all([...this.children.values()].map(record => this.disposeChild(record)))
      this.children.clear()
      for (const info of this.liveAgents.values()) this.endAgent({ ...info, outcome: 'cancelled' })
    }
```

sandbox 限制：如果 runtime 没有 sandbox mode，而 policy 不是 `danger-full-access`，直接拒绝执行；否则把 policy 传给 runtime。脚本本身没有文件系统 / 网络 / timer / Node API。

**Evidence** `packages/workflow/workflow-ptc/src/host.ts:300-313`
```ts
      if (this.runtime.sandboxMode === undefined && this.policy.mode !== 'danger-full-access') {
        throw new Error(`workflow runtime cannot enforce the ${this.policy.mode} file policy`)
      }
      const outcome = await this.runtime.run(this.runtime.resolve({
        program: {
          'function-body': PROGRAM,
          repl: `await (async () => {\n${PROGRAM}\n})()`,
          script: `(async () => {\n${PROGRAM}\n})()`,
          'scoped-repl': `await (async () => {\n${PROGRAM}\n})()`,
        }[this.runtime.programFormat],
        bindings: [{ global: 'workflowHost', functions: this.bindings() }],
        cwd,
        ...this.runtime.sandboxMode === undefined ? {} : { sandboxPolicy: this.policy },
        timeoutMs: null,
```

### 3.4 后台运行：映射成 job

`run_in_background: true` 时，tool-workflow 把整个 run 注册成 `kind: 'workflow'` 的 owned job，owner 是调用 Agent，label 是 `meta.name`。真正的 engine 启动发生在 job 的 starter 内，因此同步的 `META_INVALID` / `SCRIPT_PARSE` 会让 job 注册失败，模型收到普通 tool error。

**Evidence** `packages/workflow/tool-workflow/src/index.ts:278-295`
```ts
  const jobId = jobs.start({
    kind: 'workflow',
    label: args.meta.name,
    owner: parent.id,
    toolCall,
    run: (job) => {
      // A synchronous engine rejection (META_INVALID/SCRIPT_PARSE) propagates
      // out of the starter, so the registry registers nothing and the model
      // sees the violation list as an ordinary tool error.
      run = ctx.workflowEngine.start({
        script: args.script,
        meta: args.meta,
        ...args.args !== undefined ? { args: args.args } : {},
        parent,
      })
      deps.mirror.start(run.id, job)
      if (recordsRun) deps.recorder.start(parent.session, run)
      const done = run.result.then(async (result): Promise<JobOutcome> => {
```

后台 run 的 stop reason 映射为 job outcome：completed → `completed`，result 里放渲染后的返回值；cancelled → `killed`（detail 由 registry 合并 kill reason）；error → `failed`，detail 是错误消息。

**Evidence** `packages/workflow/tool-workflow/src/index.ts:221-238`
```ts
function jobOutcomeOf(result: WorkflowResult, name: string, maxChars: number): JobOutcome {
  switch (result.stopReason) {
    case 'completed':
      return {
        status: 'completed',
        detail: `${result.agentsStarted} agent${result.agentsStarted === 1 ? '' : 's'}`,
        result: renderResult(name, result.agentsStarted, result.value as JsonValue, maxChars),
      }
    case 'cancelled':
      return { status: 'killed' }
    case 'error':
      return { status: 'failed', detail: result.error ?? 'unknown error' }
    /* v8 ignore start -- defensive: WorkflowStopReason is a closed union, exhaustive by construction; a future variant fails here loudly */
    default:
      return { status: 'failed', detail: `workflow run ended abnormally (${String(result.stopReason satisfies never)})` }
    /* v8 ignore stop */
  }
}
```

前台模式下，tool-workflow 订阅父 step 的 abort signal 来 `run.cancel('parent step aborted')`，然后 await `run.result`；非 completed 统一转成 coded `WorkflowError`，caller cancellation 保持 AbortError 身份。无论成功失败，finally 都 `dispose()` 整个 run。

**Evidence** `packages/workflow/tool-workflow/src/index.ts:458-474`
```ts
      let result: WorkflowResult | undefined
      try {
        result = await run.result
        const error = stopReasonError(result)
        if (error !== undefined) {
          // Caller cancellation keeps the registry's AbortError identity; any
          // other non-clean finish becomes a coded isError result. Report the
          // reason, not partial output.
          exec.signal.throwIfAborted()
          throw error
        }
        return {
          kind: 'foreground' as const,
          runId: run.id,
          agentsStarted: result.agentsStarted,
          result: result.value as JsonValue,
        }
```

**Evidence** `packages/workflow/tool-workflow/src/index.ts:475-489`
```ts
      } finally {
        exec.signal.removeEventListener('abort', onAbort)
        try {
          // Keep member listeners alive through disposal: an engine may
          // synthesize cancelled member endings while reaching quiescence.
          await run.dispose()
          if (recordsRun) {
            /* v8 ignore next -- WorkflowRun.result never rejects by contract, so result is assigned before finally. */
            if (result === undefined) throw new WorkflowError('workflow run settled without a result', 'RUN_FAILED')
            recorder.finish(run.id, result.stopReason)
          }
        } finally {
          if (recordsRun) recorder.abandon(run.id)
        }
      }
```

### 3.5 限制与依赖

- 脚本没有文件系统、网络、timer、Node API；它只能通过 `agent()` 让子代理做事。
- 同步片段 5 秒 VM 超时；`parallel()` / `pipeline()` 的 item 上限 4096；总 agent 上限 1000；并发默认按 CPU 推导。
- 后台 run 的取消权在 job 层：tool step 的 signal 不再直接拥有它；`job_kill` / owner teardown 触发 `run.cancel()`。
- workflow 事件是 observe-only；`workflow/end` 不携带 result value，避免把可变引用交给 listener。

**Evidence** `packages/workflow/workflow/src/types.ts:124-139`
```ts
/**
 * A settled run's outcome as event data (the `workflow/end` payload): the
 * {@link WorkflowResult} minus `value` (a listener observing outcomes must not
 * receive a mutable alias of the caller's result value; a consumer that needs
 * the value holds the run and awaits `result`).
 */
export interface WorkflowResultInfo {
  /** Why the run settled. */
  stopReason: WorkflowStopReason
  /** The failure message (present iff `stopReason` is not `completed`). */
  error?: string
  /** The fatal code that ended an `error` run (see {@link WorkflowResult.errorCode}). */
  errorCode?: WorkflowErrorCode
  /** How many `agent()` calls the run accepted (see {@link WorkflowResult.agentsStarted}). */
  agentsStarted: number
}
```

## 4. Goal：持久目标与自动续跑

### 4.1 durable 状态

Goal 的 durable phase 只有 `active` / `paused` / `blocked` / `complete`；`blocked` 时必带 `blockedReason`（lower-kebab-case code + 非空 message）。快照包含 `revision`、`objective`、`maxGoalRounds`。

**Evidence** `packages/goal/goal/src/index.ts:220-234`
```ts
function resolveBlockReason(reason: unknown): GoalBlockReason {
  const record = typeof reason === 'object' && reason !== null && !Array.isArray(reason)
    ? reason as Record<string, unknown>
    : undefined
  const code = record?.['code']
  const message = record?.['message']
  if (typeof code !== 'string' || !/^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/.test(code)
    || typeof message !== 'string' || message.trim().length === 0) {
    throw new GoalError(
      'goal block reason requires a lower-kebab-case code and a non-empty message',
      'GOAL_INVALID_BLOCK_REASON',
    )
  }
  return { code, message: message.trim() }
}
```

**Evidence** `packages/goal/goal/src/types.ts:44-49`
```ts
/** Durable continuation phase. Activation is process-local and separate. */
export type GoalPhase =
  | 'active'
  | 'paused'
  | 'blocked'
  | 'complete'
```

**Evidence** `packages/goal/goal/src/types.ts:59-69`
```ts
/** Full durable state written by every non-clear goal mutation. */
export interface GoalSnapshot extends GoalRef {
  /** Human-requested completion objective. */
  readonly objective: string
  /** Durable lifecycle phase. */
  readonly phase: GoalPhase
  /** Present exactly while `phase` is `blocked`. */
  readonly blockedReason?: GoalBlockReason
  /** Total admitted goal-round cap. */
  readonly maxGoalRounds: number
}
```

投影 `goal` 保存当前快照与 `roundsStarted`、`createdAt`、`updatedAt`；`roundsStarted` 只由"被接纳的 goal-sourced user message"推进。

**Evidence** `packages/goal/goal/src/types.ts:107-116`
```ts
export interface GoalProjection {
  /** Current durable goal snapshot (the CAS ref for mutations rides on it). */
  readonly goal: GoalSnapshot
  /** Highest admitted round number for this goal. */
  readonly roundsStarted: number
  /** Epoch milliseconds of the create mutation. */
  readonly createdAt: number
  /** Epoch milliseconds of the latest mutation. */
  readonly updatedAt: number
}
```

事件折叠是严格重放：`goal/change` 必须满足全部字段、revision 连续、phase transition 合法；`user/message` 若 source 是 `goal`，必须是当前 active goal 的下一轮、同一 revision、且不超过 `maxGoalRounds`。

**Evidence** `packages/goal/goal/src/fold.ts:315-334`
```ts
export function applyGoalEvent(state: GoalFoldState, event: SessionEvent): void {
  if (event.type === 'goal/change') {
    const change = decodeGoalChange(event.data)
    /* v8 ignore next -- the event's declared payload always identifies itself as a goal change. */
    if (change === undefined) throw new Error(`goal change at session event ${event.seq} has an invalid kind`)
    applyGoalChange(state, change)
    return
  }
  if (event.type === 'user/message') {
    const source = goalSource(event.data.source)
    if (source === undefined) return
    const current = state.goal
    if (current === undefined || current.phase !== 'active' || source.goalId !== current.id
      || source.revision !== current.revision || source.round !== state.roundsStarted + 1
      || source.round > current.maxGoalRounds) {
      throw new Error(`goal round at session event ${event.seq} is not the next admitted round of the active goal`)
    }
    state.roundsStarted = source.round
  }
}
```

所有 mutation 用 `GoalRef { id, revision }` 做 CAS：revision 不匹配抛 `GOAL_STALE_REVISION`；create 只允许在没有 current goal 或 current 已 complete 时替换。

**Evidence** `packages/goal/goal/src/index.ts:459-469`
```ts
  private expectCurrent(state: GoalProjection | null, ref: GoalRef): GoalProjection {
    if (state === null) throw new GoalError('no current goal', 'GOAL_NOT_FOUND')
    const current = state.goal
    if (ref.id !== current.id || ref.revision !== current.revision) {
      throw new GoalError(
        `stale goal ref "${ref.id}" revision ${ref.revision}; current is "${current.id}" revision ${current.revision}`,
        'GOAL_STALE_REVISION',
      )
    }
    return state
  }
```

**Evidence** `packages/goal/goal/src/index.ts:306-322`
```ts
  create(agent: Agent, request: CreateGoalRequest): GoalView {
    const spec = resolveCreateGoal(request, this.resolved.defaultMaxGoalRounds)
    const [state, runtime] = this.prepareMutation(agent)
    const current = state?.goal
    if (current !== undefined && current.phase !== 'complete') {
      throw new GoalError(`goal "${current.id}" already exists with phase "${current.phase}"`, 'GOAL_ALREADY_EXISTS')
    }
    const now = Date.now()
    const goal: GoalSnapshot = {
      id: brandString<GoalId>(`goal-${randomUUID()}`),
      revision: 1,
      objective: spec.objective,
      phase: 'active',
      maxGoalRounds: spec.maxGoalRounds,
    }
    return this.commitSnapshot(agent, runtime, 'create', goal, 0, now, now, 'armed')
  }
```

### 4.2 activation：进程内、不持久化

`GoalActivation` 只有 `armed` / `disarmed`，它是"本进程是否允许自动续跑"的开关，绝不写进 Session。Agent 创建时默认 disarmed；`goal/change` 提交时只有在 `pendingActivation.offset` 与事件 seq 精确匹配的那一次，才把 activation 设成 mutation 请求的值，否则一律 disarmed。

**Evidence** `packages/goal/goal/src/types.ts:90-99`
```ts
export interface GoalView extends GoalSnapshot {
  /** Highest admitted round number for this goal. */
  readonly roundsStarted: number
  /** Epoch milliseconds of the create mutation. */
  readonly createdAt: number
  /** Epoch milliseconds of the latest mutation. */
  readonly updatedAt: number
  /** Process-local continuation eligibility; never persisted. */
  readonly activation: GoalActivation
}
```

**Evidence** `packages/goal/goal/src/index.ts:256-271`
```ts
  protected async [Service.init](): Promise<void> {
    const ctx = this.ctx
    this.goalProjectionHandle = await ctx.sessionProjections.register(goalProjectionDefinition)
    ctx.on('agent/created', ({ agent }) => {
      this.setActivation(agent.session, 'disarmed')
    })
    ctx.on('session/event', (session, event) => {
      if (event.type !== 'goal/change') return
      const runtime = this.runtimeState(session)
      const activation = runtime.pendingActivation !== undefined
        && SessionSeq(runtime.pendingActivation.offset) === event.seq
        ? runtime.pendingActivation.activation
        : 'disarmed'
      this.setActivation(session, activation)
    })
  }
```

create、resume 会 arm；pause、complete、block、clear 会 disarm。resume 还要求 phase 在 `active|paused|blocked` 中、当前不是"active 且已 armed"、且 `roundsStarted < maxGoalRounds`。

**Evidence** `packages/goal/goal/src/index.ts:367-385`
```ts
  resume(agent: Agent, ref: GoalRef): GoalView {
    const [state, runtime] = this.prepareMutation(agent)
    const currentState = this.expectCurrent(state, ref)
    const current = currentState.goal
    const resumable: readonly GoalPhase[] = ['active', 'paused', 'blocked']
    if (!resumable.includes(current.phase)) {
      throw this.transitionError(current, 'resume', resumable)
    }
    if (current.phase === 'active' && runtime.activation === 'armed') {
      throw new GoalError(`goal "${current.id}" is already active and armed`, 'GOAL_INVALID_TRANSITION')
    }
    if (currentState.roundsStarted >= current.maxGoalRounds) {
      throw new GoalError(
        `goal "${current.id}" exhausted ${current.maxGoalRounds} goal rounds; increase maxGoalRounds before resuming`,
        'GOAL_INVALID_TRANSITION',
      )
    }
    return this.commitCurrent(agent, currentState, runtime, 'resume', this.withPhase(current, 'active'), 'armed')
  }
```

提交路径先写 `pendingActivation`，再 append；只有 append 返回的 seq 匹配才更新 runtime activation，最后发出 agent-scoped `goal/changed`。

**Evidence** `packages/goal/goal/src/index.ts:609-626`
```ts
  private commit(agent: Agent, runtime: GoalRuntimeState, change: GoalChangeMeta, activation: GoalActivation): void {
    const ref = goalChangeRef(change)
    runtime.pendingActivation = { offset: agent.session.seq, activation }
    try {
      const event = agent.session.append('goal/change', change)
      /* v8 ignore next -- Session.append returns the event committed at the pre-append seq. */
      if (SessionSeq(runtime.pendingActivation.offset) === event.seq) runtime.activation = activation
    } finally {
      runtime.pendingActivation = undefined
    }
    const goal = this.view(this.state(agent.session), runtime)
    const notification: GoalChanged = {
      operation: change.operation,
      ref: { ...ref },
      ...goal === undefined ? {} : { goal },
    }
    agentEvents(this.ctx, agent).emit('goal/changed', { change: notification })
  }
```

**解读**：armed 是"权限"而不是"状态"：进程重启 / resume / fork 后，durable phase 仍然是 active，但 activation 变回 disarmed，必须由人类明确 resume 才会再次自动续跑。这防止恢复的 Session 在无人授权时自行烧 token。

### 4.3 round driver：idle 后的单轮推进

`goal-round-driver` 监听 Agent 的 idle、goal 变化、turn 结束与 pre-step。driver 只在以下条件全部满足时推进：插件 fiber ACTIVE、未 stopping、Agent 仍是 registry 中的同一实例、status `idle`、没有竞争性的 queued prompt。

**Evidence** `packages/goal/goal-round-driver/src/index.ts:111-117`
```ts
  function readyToDrive(state: DriverState): boolean {
    return ctx.fiber.state === FiberState.ACTIVE
      && !state.stopping
      && ctx.agents.get(state.agent.id) === state.agent
      && state.agent.status === 'idle'
      && !state.competingQueued
  }
```

每次 goal mutation 都会把 `needsCheckpoint` 置 true；driver 先 flush Session 做 durability checkpoint，flush 失败就 disarm 并放弃。checkpoint 之后要重新检查条件，因为等待期间可能来了新 mutation 或用户输入。

**Evidence** `packages/goal/goal-round-driver/src/index.ts:302-313`
```ts
    ctx.on('goal/changed', ({ agent, change }) => {
      const state = stateFor(agent)
      state.needsCheckpoint = true
      // A host-initiated pause stops goal execution: abort the live turn so the
      // model cannot keep acting or resume in the same turn. A model-initiated
      // pause (update_goal inside its own turn) finishes normally.
      if (change.operation === 'pause' && agent.status === 'running'
        && ctx.agents.currentInitiator() !== agent) {
        agent.cancel({ kind: 'user' }, { keepInbox: true })
      }
      requestDrive(state)
    })
```

**Evidence** `packages/goal/goal-round-driver/src/index.ts:146-162`
```ts
  async function drive(state: DriverState): Promise<void> {
    const { agent } = state
    if (!readyToDrive(state)) return

    if (state.needsCheckpoint) {
      state.needsCheckpoint = false
      try {
        await ctx.sessions.flush(agent.session)
      } catch (error: unknown) {
        ctx.logger.warn(`goal-round-driver: durability checkpoint failed for agent "${agent.id}": ${renderThrown(error)}`)
        disarm(state)
        return
      }
      // A mutation or ordinary prompt may have arrived while the checkpoint
      // was settling. Give it its own checkpoint / turn before reserving.
      if (!readyAfterCheckpoint(state)) return
    }
```

在开新一轮前，driver 会等 subagent tree 的进行中工作结束（`waitForTreeWork`），避免"子代理还在跑，父代理却开新一轮"的空等；若轮数已到 `maxGoalRounds`，直接把 goal block 成 `round-limit` 并结束。

**Evidence** `packages/goal/goal-round-driver/src/index.ts:172-188`
```ts
    const goal = currentGoal(state)
    if (!drivable(goal)) return
    // A round started while descendants progress would only wait for them.
    // Every goal mutation requests a checkpoint, so passing the recheck
    // proves this goal view is still current.
    const subagents = ctx.get('subagents')
    if (subagents !== undefined) {
      await Promise.race([subagents.waitForTreeWork(agent), unloading.promise])
      if (!readyAfterCheckpoint(state)) return
    }
    if (goal.roundsStarted >= goal.maxGoalRounds) {
      ctx.goals.block(agent, goalRef(goal), {
        code: 'round-limit',
        message: `Goal reached its configured limit of ${goal.maxGoalRounds} rounds.`,
      })
      return
    }
```

新一轮本质上是把一条带 `source.kind === 'goal'` 的 user message 放进 Agent 的 followup 队列；message 携带 goal id、revision、round，供 projection 与 pre-step 校验。

**Evidence** `packages/goal/goal-round-driver/src/index.ts:190-195`
```ts
    const round = goal.roundsStarted + 1
    const content = renderGoalRoundPrompt(goal, round)
    const message = createUserMessage({
      content,
      source: { kind: 'goal', goalId: goal.id, revision: goal.revision, round },
    })
```

### 4.4 pre-step 校验：fail closed

真正进入模型 step 之前，driver 会在 `agent/pre-step` 再验证一次 reservation：attempt 必须仍处于 `claimed`、未被标记 stale、内容与 source 完全相同、goal id/revision/phase/activation 仍匹配、且 round 正好是 `roundsStarted + 1`。任何一条不满足就 reject 这一步，并把其他已 claim 的消息按原顺序放回 next-step。

**Evidence** `packages/goal/goal-round-driver/src/index.ts:377-385`

```ts
      const attempt = state.attempt
      const goal = currentGoal(state)
      return ctx.fiber.state === FiberState.ACTIVE
        && !state.stopping && attempt !== undefined && attempt.phase === 'claimed'
      && !attempt.stale && sameQueued(content, source, attempt)
      && goal !== undefined && goal.id === source.goalId && goal.revision === source.revision
      && goal.phase === 'active' && goal.activation === 'armed'
      && source.round === goal.roundsStarted + 1
    }
```

**Evidence** `packages/goal/goal-round-driver/src/index.ts:400-409`
```ts
      if (!valid) {
        const attempt = state.attempt
        if (attempt !== undefined && sameRound(source, attempt)) {
          attempt.stale = true
          state.attempt = undefined
        }
        restoreOtherClaimed(agent, messages, submitted.id)
        requestDrive(state)
        return { kind: 'reject' }
      }
```

插件卸载时会把所有 driver 标 stopping、disarm、把 pending attempt 标 stale，并在 Agent running 时 cancel 当前 turn，然后等待 driver 任务结束。durable phase 不变，只是本进程不再自动续跑。

**Evidence** `packages/goal/goal-round-driver/src/index.ts:463-482`
```ts
    yield async () => {
      unloading.resolve()
      const waits: Promise<void>[] = []
      for (const state of states.values()) {
        state.stopping = true
        disarm(state)
        const attempt = state.attempt
        if (attempt !== undefined) {
          attempt.stale = true
          /* v8 ignore next -- followup reserves the live agent before publishing a queued attempt */
          if (state.agent.status === 'running') {
            state.agent.cancel({ kind: 'parent' })
            waits.push(state.agent.whenIdle())
          }
        }
        if (state.run !== undefined) waits.push(state.run)
      }
      await Promise.allSettled(waits)
      states.clear()
    }
```

### 4.5 工具授权的三种档位

`get_goal` 只读；`create_goal` 要求"direct human turn on a top-level agent"；`update_goal` 的 edit/pause/resume 也要求 direct human；只有 complete/blocked 允许来自"当前 goal 的 exact admitted round"。

**Evidence** `packages/goal/tool-goal/src/authority.ts:65-68`
```ts
function hasDirectHumanInput(ctx: Context, execution: GoalToolExecution): boolean {
  if (ctx.agents.get(execution.agent.id) !== execution.agent || execution.agent.session.header.origin === 'subagent') return false
  return execution.turn.directHuman
}
```

`goalToolExecution()` 还要求调用者是 exact live Agent、status `running`、且是当前 initiator；否则拒绝。这是为了防止 hook / 后台任务伪造 goal 工具调用。

**Evidence** `packages/goal/tool-goal/src/authority.ts:42-58`
```ts
  const agent = exec.agent
  if (agent === undefined) {
    return reject('goal tools require a calling agent', 'GOAL_TOOL_AGENT_REQUIRED')
  }
  if (ctx.agents.get(agent.id) !== agent || agent.status !== 'running'
    || ctx.agents.currentInitiator() !== agent) {
    return reject(
      'goal tools require the exact live calling agent inside its active driver',
      'GOAL_TOOL_DRIVER_REQUIRED',
    )
  }
  const turn = turnOf(agent.session)
  if (turn === null) {
    return reject('goal tools require an open model turn', 'GOAL_TOOL_DRIVER_REQUIRED')
  }
  return { agent, turn }
}
```

`completionAuthority()` 优先返回 direct-human；否则只在当前 turn 的 goalRounds 中存在与当前 goal `id/revision` 匹配、且 round 等于 `roundsStarted` 的记录时，才授予 `goal-round` 权限。

**Evidence** `packages/goal/tool-goal/src/authority.ts:82-100`
```ts
export function requireDirectHuman(ctx: Context, execution: GoalToolExecution): void {
  if (hasDirectHumanInput(ctx, execution)) return
  reject('this goal operation requires a direct human turn on a top-level agent')
}

/**
 * Resolve completion authority from either direct human input or the exact goal round.
 * @param ctx - Context carrying live agents and goal state.
 * @param execution - Authenticated current tool execution.
 * @returns The direct-human or exact-goal-round authority grant.
 */
export function completionAuthority(ctx: Context, execution: GoalToolExecution): GoalToolAuthority {
  if (hasDirectHumanInput(ctx, execution)) return { kind: 'direct-human' }
  const goal = ctx.goals.get(execution.agent)
  if (goal !== undefined && isMatchingGoalRound(execution, goal)) {
    return { kind: 'goal-round', goal }
  }
  return reject('complete and blocked require a direct human turn or the current goal round')
}
```

工具层的硬规则：模型不能 resume 一个 `paused` goal（必须由用户 resume）；`blocked` 在 goal-round 权限下必须已跑够 `blockedAfterConsecutiveRounds`（默认 3）轮，且必须给 `blocked_reason`。

**Evidence** `packages/goal/tool-goal/src/index.ts:40-42`
```ts
export const Config: z<Config> = z.object({
  blockedAfterConsecutiveRounds: z.number().step(1).min(1).default(3),
})
```

**Evidence** `packages/goal/tool-goal/src/index.ts:281-295`
```ts
      if (args.action === 'pause' || args.action === 'resume') {
        requireDirectHuman(ctx, execution)
        const current = ctx.goals.get(execution.agent)
        if (args.action === 'resume' && current?.id === ref.id && current.revision === ref.revision
          && current.phase === 'paused') {
          throw new HarnessError(
            'the model cannot resume a paused goal; the user must resume it',
            'GOAL_TOOL_RESUME_PAUSED',
          )
        }
        const goal = args.action === 'pause'
          ? ctx.goals.pause(execution.agent, ref)
          : ctx.goals.resume(execution.agent, ref)
        return Promise.resolve(goalValue(goal))
      }
```

**Evidence** `packages/goal/tool-goal/src/index.ts:296-314`
```ts
      const authority = completionAuthority(ctx, execution)
      if (args.action === 'blocked'
        && (args.blocked_reason === undefined || args.blocked_reason.trim().length === 0)) {
        throw new HarnessError('blocked_reason is required with action blocked', 'GOAL_TOOL_INVALID_UPDATE')
      }
      if (args.action === 'blocked' && authority.kind === 'goal-round'
        && authority.goal.roundsStarted < resolved.blockedAfterConsecutiveRounds) {
        throw new HarnessError(
          `blocked requires at least ${resolved.blockedAfterConsecutiveRounds} consecutive goal rounds; `
          + `current round is ${authority.goal.roundsStarted}`,
          'GOAL_TOOL_BLOCK_THRESHOLD',
        )
      }
      const goal = args.action === 'complete'
        ? ctx.goals.complete(execution.agent, ref)
        : ctx.goals.block(execution.agent, ref, {
          code: 'model-reported',
          message: args.blocked_reason as string,
        })
```

当 complete/blocked 发生在自动 round 中时，工具通过 `deferContext` 注入一段 wrap-up 指令，要求模型在结束前写一条面向用户的收尾消息，且不再调用工具。这比直接硬停 turn 更自然，也保证用户能看到结果。

**Evidence** `packages/goal/tool-goal/src/wrapup.ts:17-28`
```ts
export function renderWrapupContext(objective: string, blockedReason?: string): ContentBlock[] {
  const heading = `Objective: ${JSON.stringify(objective)}\n`
  const text = blockedReason === undefined
    ? '<goal_complete>\n'
      + heading
      + 'The goal is marked complete and this autonomous run is ending. Write the closing '
      + 'message to the user now: state the outcome, summarize what was done and how it was '
      + 'verified, and point to the concrete results (files, commits, or other artifacts). '
      + GROUNDING
      + 'Note anything the user should review or do next. Address the user directly. Do not '
      + "call any more tools in this run; further work waits for the user's next instruction.\n"
      + '</goal_complete>'
```

### 4.6 依赖

`GoalService` 只注入 `agents` 与 `sessionProjections`，所有 durable 状态都在 owning Session 的 `goal/change` 事件里，`goal` 投影负责重放与 wire view。

**Evidence** `packages/goal/goal/src/index.ts:237-242`
```ts
export class GoalService extends TypertRemoteService {
  static inject = ['agents', 'sessionProjections']

  static Config: z<Config> = z.object({
    defaultMaxGoalRounds: z.number().default(256),
  })
```

round driver 注入 `agents`、`goals`、`sessions`，并通过可选的 `ctx.get('subagents')` 等待树工作；它不直接读写 Session 历史，只通过 `goals` 服务与 Agent inbox。

**Evidence** `packages/goal/goal-round-driver/src/index.ts:19-20`
```ts
export const name = 'goal-round-driver'
export const inject = ['agents', 'goals', 'sessions']
```

## 5. Todo：轻量计划状态

### 5.1 整表替换 + turn-start 清空

`todo_write` 每次提交完整列表，不做增量 patch；列表项只有 `content` 与三态 `status`，没有 id。Session 里写一条 `todo/write` 快照，重放是 last-write-wins。

**Evidence** `packages/todo/tool-todo/src/types.ts:23-35`
```ts
export interface TodoItem {
  /** What this task is — a short imperative line shown in the UI. */
  content: string
  /** Lifecycle state. `in_progress` marks a task being worked now; parallel work may mark several. */
  status: 'pending' | 'in_progress' | 'completed'
}

declare module '@deepseek-ai/dsh-session/types' {
  interface SessionEventMap {
    /** Whole-list snapshot; latest write wins on replay. Log-only UI state; never derived history. */
    'todo/write': { todos: TodoItem[] }
  }
}
```

投影 `todos` 在 `todo/write` 时取新列表，在 `turn/start` 时清成 null：turn 结束时清单仍可见（UI 能展示刚完成的 checklist），下一 turn 开始则视为"站立计划"失效。它不会进入模型历史摘要。

**Evidence** `packages/todo/tool-todo/src/types.ts:37-48`
```ts
declare module '@deepseek-ai/dsh-session-projection/types' {
  interface SessionProjectionMap {
    /**
     * The agent's current whole todo list (the latest `todo/write` snapshot),
     * or `null` before the first write. Whole-value rule: every `todo/write`
     * carries the complete replacement list, so the fold is last-wins.
     * Excluded from Session summary payloads, with `null` kept outside the
     * exclusion mark so the pre-first-write value stays expressible.
     */
    todos: SessionProjectionSummaryExcluded<TodoItem[]> | null
  }
}
```

**Evidence** `packages/todo/tool-todo/src/index.ts:155-169`
```ts
export async function apply(ctx: Context, config: Config): Promise<void> {
  const allowParallel = config.allowParallelInProgress
  // Standing-plan fold: latest whole todo/write list, cleared by the next
  // turn/start (turn/end keeps the finished checklist visible); null before the
  // first write or after a later turn begins; every other event returns the
  // same state reference.
  await ctx.sessionProjections.register<'todos', TodoItem[] | null>({
    key: 'todos',
    stateSchema: todosProjectionSchema,
    init: () => null,
    apply: (state, event) => {
      if (event.type === 'todo/write') return event.data.todos
      if (event.type === 'turn/start') return null
      return state
    },
```

### 5.2 校验策略

内容必须 trim 后非空且不重复；默认只允许一个 `in_progress`。`allowParallelInProgress: true` 时允许多个，但仍要求唯一 content——这样 UI 与模型看到的是同一份 canonical list。

**Evidence** `packages/todo/tool-todo/src/index.ts:120-139`
```ts
function toTodoList(raw: { content: string; status: string }[], allowParallel: boolean): TodoItem[] {
  const todos: TodoItem[] = []
  const seen = new Set<string>()
  let active = 0
  for (const [index, item] of raw.entries()) {
    const content = item.content.trim()
    if (content.length === 0) {
      throw new ToolArgsError([`todos[${index}].content must be a non-empty string`])
    }
    if (seen.has(content)) {
      throw new ToolArgsError([`todos[${index}].content duplicates ${JSON.stringify(content)}`])
    }
    seen.add(content)
    if (item.status === 'in_progress') active++
    todos.push({ content, status: item.status as TodoItem['status'] })
  }
  if (!allowParallel && active > 1) {
    throw new ToolArgsError([`at most one task may be in_progress (got ${active})`])
  }
  return todos
```

工具直接 append 到调用 Agent 的 Session；没有 Agent 的调用者被拒绝，因为列表是 per-Session 状态，没有可写的归属。

**Evidence** `packages/todo/tool-todo/src/index.ts:231-248`
```ts
    execute(args, exec) {
      const todos = toTodoList(args.todos, allowParallel)
      if (!exec.agent) {
        // The list is per-agent-session state; a non-agent caller (no owning
        // session) has nowhere to write it. Reject rather than silently no-op.
        throw new ToolContextUnavailableError('todo_write requires an owning agent session')
      }
      exec.agent.session.append('todo/write', { todos })
      const count = (status: TodoItem['status']): number => todos.filter(t => t.status === status).length
      return Promise.resolve({
        todos: todos.map(todo => ({ content: todo.content, status: todo.status })),
        counts: {
          pending: count('pending'),
          inProgress: count('in_progress'),
          completed: count('completed'),
        },
      })
    },
```

### 5.3 可选提醒

`reminder.enabled` 时，插件注册 host-only 的 `todoReminder` 投影：遇到 `todo/write` 重置计数并保存未完成列表；之后每一条 `assistant/message` 累加；遇到自己注入的 reminder 消息则把计数归零。

**Evidence** `packages/todo/tool-todo/src/reminder.ts:114-130`
```ts
  const projectionReady = ctx.sessionProjections.register({
    key: 'todoReminder',
    stateVersion: 1,
    stateSchema: todoReminderStateSchema,
    init: () => ({
      unfinishedTodos: null,
      assistantMessagesSinceAnchor: 0,
    }),
    apply: (state, event) => {
      if (event.type === 'todo/write') {
        const todos = event.data.todos
        const unfinishedTodos = todos.some(todo => todo.status !== 'completed') ? todos : null
        return {
          unfinishedTodos,
          assistantMessagesSinceAnchor: 0,
        }
      }
```

计数在每次 assistant message 后累加；遇到自己注入的 reminder 消息则归零，避免同一提醒反复触发。

**Evidence** `packages/todo/tool-todo/src/reminder.ts:131-144`
```ts
      if (event.type === 'user/message' && event.data.source.kind === REMINDER_SOURCE_NAME) {
        return state.assistantMessagesSinceAnchor === 0
          ? state
          : { ...state, assistantMessagesSinceAnchor: 0 }
      }
      if (event.type === 'assistant/message' && state.unfinishedTodos !== null) {
        return {
          ...state,
          assistantMessagesSinceAnchor: state.assistantMessagesSinceAnchor + 1,
        }
      }
      return state
    },
  })
```

注入点是 `agent/pre-step` 的最外层监听器：先 `await next()` 让下游决定这一步，再在未被 reject、未 abort、且 `todo_write` 工具对当前 Agent 可见时，把 reminder 作为额外的 user message 追加到 step 输入。这样 reminder 不会改变下游的决策，也不会在没有 todo 工具的 composition 中出现。

**Evidence** `packages/todo/tool-todo/src/reminder.ts:147-160`
```ts
  ctx.on('agent/pre-step', async (
    { agent, signal },
    next,
  ): Promise<PreStepDecision> => {
    const projectionHandle = await projectionReady
    ctx.fiber.assertActive()
    const decision = await next()
    if (decision.kind === 'reject'
      || signal.aborted
      || ctx.tools.get(TODO_WRITE_TOOL_NAME, agent) === undefined) return decision

    const schedule = projectionHandle.stateOf(agent.session)
    const todos = schedule.unfinishedTodos
    if (todos === null || schedule.assistantMessagesSinceAnchor < interval) return decision
```

**Evidence** `packages/todo/tool-todo/src/reminder.ts:162-176`
```ts
    const text = renderReminder(todos, maxReminderChars)
    return {
      ...decision,
      messages: [
        ...decision.messages,
        createUserMessage({
          content: [{ type: 'text', text }],
          source: {
            kind: REMINDER_SOURCE_NAME,
            form: 'snapshot',
            sections: [{ name: REMINDER_SOURCE_NAME, text }],
          },
        }),
      ],
    }
```

**解读**：todo 是五层中最"轻"的：它没有独立服务、没有所有权、没有 CAS、没有后台执行；它只是把模型自己写的计划变成 Session 事件 + 一个可选的 pre-step 提醒。它的价值在于 UI 展示与模型自我校准，而不是强制工作流。

## 6. 跨层依赖对照

| 层 | 服务 / 入口 | 主要持久状态 | 依赖的 Session / Agent / Tool 原语 |
|---|---|---|---|
| jobs | `ctx.jobs`（`JobRegistry`） | `job/registered`、`job/settled`（owner Session） | Agent registry 解析 owner；owner Session append；`tool-jobs` attach controller 并注册 `job_output` / `job_list` / `job_kill` |
| team | `ctx.agentTeams` | `team/mode`、`team/task`（Lead Session）；`agentTeam` projection | `subagents.rootOf` 定位 Team root；`subagents.listDescendants` 校验 assignee；Session flush 做 durability barrier；工具按 Agent 动态挂载 |
| workflow | `ctx.workflowEngine`；`tool-workflow` | `tool-workflow/*` 记录事件（父 Session）；后台 run 另有 `job/*` | `ctx.subagents.startActivation` 以 caller delivery 跑 child；PTC runtime + sandbox policy；jobs 承接后台运行 |
| goal | `ctx.goals`；`goal-round-driver`；`tool-goal` | `goal/change`（owning Session）；`goal` projection | Agent inbox 的 followup / pre-step / cancel；Session flush；goal tool 的 turn authority projection |
| todo | `tool-todo`（无独立服务） | `todo/write`（calling Session）；`todos` projection | `exec.agent.session.append`；`sessionProjections`；可选 `agent/pre-step` reminder |

**Evidence** `packages/jobs/jobs/src/index.ts:89-101`
```ts
export abstract class JobRegistry extends Service {
  constructor(ctx: Context) {
    // `abstract` erases at runtime, so a composition row naming this package
    // would register a ctx.jobs with no method implementations and fail far
    // from the misconfiguration. Fail loud at load instead.
    if (new.target === JobRegistry) {
      throw new Error('@deepseek-ai/dsh-jobs is the abstract job registry seam; load an implementation such as @deepseek-ai/dsh-jobs-local instead')
    }
    super(ctx, 'jobs')
    // Archive admission: the Workspace registry asks what still runs for a
    // Session before hiding it; owned jobs answer here for every implementation.
    installJobArchiveAdmission(ctx, this)
  }
```

**Evidence** `packages/workflow/tool-workflow/src/index.ts:42-43`
```ts
export const name = 'tool-workflow'
export const inject = ['tools', 'workflowEngine', 'systemPrompt']
```

**Evidence** `packages/todo/tool-todo/src/index.ts:37-38`
```ts
export const name = 'tool-todo'
export const inject = ['tools', 'sessionProjections']
```

**解读**：这五层不是一条单向堆栈。jobs 与 workflow 是"执行"关系（workflow 可把 run 寄存为 job）；team 与 subagent 是"协作"关系（team 的成员就是 continuable subagent）；goal 与 todo 是"意图/计划"关系（goal 驱动自动续跑，todo 只做展示与提醒）。它们共同的底座只有两样：Session 事件日志（durable 状态与投影）和 Agent 生命周期（谁在跑、谁 idle、谁能被取消）。

## Files read

- `packages/jobs/jobs/src/types.ts`
- `packages/jobs/jobs/src/index.ts`
- `packages/jobs/jobs/src/view.ts`
- `packages/jobs/jobs-local/src/index.ts`
- `packages/jobs/jobs-local/src/ring.ts`
- `packages/jobs/jobs-local/src/pump.ts`
- `packages/jobs/jobs-local/src/events.ts`
- `packages/jobs/tool-jobs/src/index.ts`
- `packages/team/agent-team/src/index.ts`
- `packages/team/agent-team/src/types.ts`
- `packages/team/agent-team/src/task-board.ts`
- `packages/team/agent-team/src/task-graph.ts`
- `packages/team/agent-team/src/task-view.ts`
- `packages/team/agent-team/src/journal.ts`
- `packages/team/agent-team/src/projection.ts`
- `packages/team/agent-team/src/validation.ts`
- `packages/team/tool-agent-team/src/index.ts`
- `packages/workflow/workflow/src/index.ts`
- `packages/workflow/workflow/src/types.ts`
- `packages/workflow/workflow/src/runtime-types.ts`
- `packages/workflow/tool-workflow/src/index.ts`
- `packages/workflow/workflow-ptc/src/index.ts`
- `packages/workflow/workflow-ptc/src/host.ts`
- `packages/workflow/workflow-ptc/src/guest-types.ts`
- `packages/goal/goal/src/index.ts`
- `packages/goal/goal/src/types.ts`
- `packages/goal/goal/src/domain.ts`
- `packages/goal/goal/src/fold.ts`
- `packages/goal/goal/src/runtime.ts`
- `packages/goal/goal-round-driver/src/index.ts`
- `packages/goal/goal-round-driver/src/prompt.ts`
- `packages/goal/tool-goal/src/index.ts`
- `packages/goal/tool-goal/src/authority.ts`
- `packages/goal/tool-goal/src/projection.ts`
- `packages/goal/tool-goal/src/wrapup.ts`
- `packages/todo/tool-todo/src/index.ts`
- `packages/todo/tool-todo/src/types.ts`
- `packages/todo/tool-todo/src/reminder.ts`
