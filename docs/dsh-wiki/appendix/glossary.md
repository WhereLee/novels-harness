# 术语表

> 本页只定义 DSH 里的概念，并给出源码证据。它不是产品文档；每个词都指向实现，而不是营销描述。
> 读法：先读“一句话”，再看 Evidence 片段；跨页链接给出完整机制。

## Session

**一句话**：一次 agent 交互的 append-only 事件日志，是模型历史、恢复、fork、投影和审计的唯一事实来源。

**Evidence** `packages/core/session/src/session.ts:24-41`

```ts
/**
 * An event-sourced session: an append-only log of {@link SessionEvent}s with
 * its storage header, and the request state and message history derived from
 * that log. ...
 */
export interface Session {
  readonly surface: SessionSurface
  readonly header: SessionHeader
  readonly inheritedEventCount: SessionLogOffset
  readonly id: SessionId
```

【判断】Session 不是“聊天记录数组”，而是“事件日志 + 从日志派生的 surface”。

## SessionEvent / seq

**一句话**：日志里的一条不可变 typed event；`seq` 是连续位置，`time` 是 epoch ms。

**Evidence** `packages/core/session/src/types.ts:34-68`

```ts
/** Sequence number of one existing event in a Session log. */
export type SessionSeq = BrandedNumber<'SessionSeq'>
/**
 * Admit a numeric value as an existing Session event position.
 * ...
 */
export function SessionSeq(value: number): SessionSeq {
  if (!Number.isSafeInteger(value) || value < 0 || Object.is(value, -0)) {
    throw new TypeError(`SessionSeq must be a non-negative safe integer, got ${String(value)}`)
  }
  return brandNumber<SessionSeq>(value)
}
```

**Evidence** `packages/core/session/src/session.ts:71-78`

```ts
/**
 * Return the immutable event stored at one exact sequence number.
 * @deprecated Existing logic may remain unmigrated for now, but new calls are prohibited.
 * See the [Agent Note](../../../../.agents/notes/implemented/architecture/2026-09-09-deprecate-synchronous-session-event-reads.md).
 * @param seq - event sequence number.
 * @returns the accepted event, or undefined when the log does not contain it.
 */
eventAt(seq: SessionSeq): SessionEvent | undefined
```

## Surface / surfaceOp

**一句话**：模型可见消息的“有序视图”；每个产生消息的事件必须声明它如何进入 surface（append/replace），原始事件仍在日志里。

**Evidence** `packages/core/session/src/session.ts:205-223`

```ts
/**
 * Derive the LLM message history by walking the ordered sequences of
 * message-producing events maintained by `surfaceOp` markers. The
 * surface is the single source of derived history: every message-producing
 * append records its `surfaceOp`, so a raw event with no marker (a chunk, a
 * turn boundary) is correctly absent, and a compaction `replace` deletes the
 * shadowed nodes from the derivation.
 */
deriveMessages(): Message[]
```

## Turn

**一句话**：从一个输入被 claim 开始，到没有任何未完成工作为止；包含 0..N 个 step。

**Evidence** `packages/core/session/src/types.ts:193-225`

```ts
export interface TurnEndReasonMap {
  completed: { kind: 'completed' }
  aborted: { kind: 'aborted'; reason: TurnEndCancelCause }
  blocked: { kind: 'blocked' }
  error: { kind: 'error'; error: LlmFailure }
  'max-tokens': { kind: 'max-tokens' }
  interrupted: { kind: 'interrupted' }
  forked: { kind: 'forked' }
}
```

**Evidence** `packages/core/agent-loop/src/agent.ts:315-324`

```ts
private async turn(): Promise<boolean> {
  ...
  this.session.append('turn/start', { turn })
```

## Step

**一句话**：一次模型请求 + 它请求的工具执行；一个 turn 可包含多个 step。

**Evidence** `packages/core/agent-loop/src/agent.ts:347-375`

```ts
this.session.append('step/start', { turn, step })
phase.step = step
const toolRecovery = new ToolCallRecovery()
...
this.session.append('step/end', { turn, step })
```

## Agent / AgentHandle

**一句话**：`Agent` 是插件编程的公共句柄；`AgentHandle` 是创建者持有的 teardown 能力。

**Evidence** `packages/core/agent/src/index.ts:194-197`

```ts
export interface AgentHandle {
  agent: Agent
  dispose(): Promise<void>
}
```

**Evidence** `packages/core/agent-loop/src/agent.ts:168-197`

```ts
send(message: UserMessage, target: InboxTarget, wakeup: boolean): void {
  ...
  this.inbox.splice(resolvedTarget, Infinity, 0, [message])
  if (wakeup) this.wakeDriver(wakingAfterAbort)
}
followup(input: UserMessage): void { this.send(input, 'next-turn', true) }
steer(input: UserMessage): void { this.send(input, 'next-step', true) }
inject(input: UserMessage): void { this.send(input, 'next-step', false) }
cancel(cause: AgentCancelCause, options: CancelOptions = {}): void { ... }
```

## Inbox / followup / steer / inject

**一句话**：durable 的两级待处理输入队列：`next-turn` 生成新 turn，`next-step` 在当前 turn 的下一个 step 边界消费；`inject` 不唤醒。

**Evidence** `packages/core/agent-loop/src/inbox.ts:23-41`

```ts
const inboxProjectionSchema = z.object({
  'next-turn': messages,
  'next-step': messages,
}).readonly()

const inboxClaimSchema = z.object({
  pending: messages,
  interrupted: messages,
}).readonly()
```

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

## ToolDefinition

**一句话**：工具不只是 schema；它必须声明 canonical output schema、render、执行函数、可选 timeout/presentation/concurrency-safe 分类。

**Evidence** `packages/core/tools/src/contracts.ts:57-70`

```ts
export interface ToolDefinition extends ToolSchema {
  /** Mandatory canonical output declaration. */
  readonly output: ToolOutputDefinition
  /**
   * Run one accepted call and return only its canonical lossless-JSON value.
   * ...
   */
  execute(args: unknown, exec: ToolRunContext): Promise<unknown>
```

## ToolRegistry / ToolStep

**一句话**：registry 是可组合、可按 scope 过滤的工具集合；`ToolStep` 是一次模型 step 实际可见的工具快照，dispatch 时再次校验，防止 step 中途工具被替换。

**Evidence** `packages/core/tools/src/registry.ts:17-48`

```ts
export interface ToolRegistry {
  register(tool: ToolDefinition): () => void
  include(registry: Pick<ToolRegistry, 'get' | 'getAll'>): () => void
  get(name: string, scope?: ScopeKey): ToolDefinition | undefined
  getAll(scope?: ScopeKey): readonly ToolDefinition[]
}
```

**Evidence** `packages/core/tools/src/registry.ts:51-81`

```ts
export interface ToolBatchInput {
  readonly calls: readonly ToolCallBlock[]
  readonly signal: AbortSignal
  readonly maxParallelToolCalls?: number
  readonly agent?: Agent
  readonly toolStep?: ToolStep
  readonly log?: { readonly turn: number; readonly step: number }
}
```

## Tool pipeline

**一句话**：围绕工具 body 的统一执行阶段：lookup/refusal → 参数快照 → environment → pre-execute policy/approval/guard → execute wrappers → post-execute → 结果归一化/投影。

**Evidence** `packages/core/tools/src/pipeline.ts:83-98`

```ts
export class ToolExecutionPipeline {
  private readonly tools: ToolsService
  constructor(private readonly ctx: Context, private readonly source: ToolExecutionSource) {
    // Accepted calls retain their event subject while the service is withdrawn during shutdown.
    this.tools = ctx.tools
  }
```

**Evidence** `packages/core/tools/src/pipeline.ts:209-217`

```ts
const detached = snapshotJsonValue(exec.arguments)
if (detached === undefined) {
  throw new TypeError('tool execution arguments must be losslessly JSON-serializable')
}
args = { value: deepFreeze(detached) }
```

## System prompt / section

**一句话**：system prompt 不是一段字符串，而是按 order 组合的 sections + dynamic contexts + tool schemas + variables；每次组装会与 session 已 admission 的 section 比较，生成增量 `system/message`。

**Evidence** `packages/core/system-prompt/src/index.ts:64-100`

```ts
export interface PromptSection {
  readonly name: string
  readonly order: number
  readonly text: string | ((context: AssembleContext) => string)
  readonly interpolate?: boolean
  readonly complete?: boolean
  readonly replacement?: string
  readonly retirement?: string
}
```

**Evidence** `packages/core/system-prompt/src/index.ts:167-189`

```ts
export interface PromptPresentation {
  sections: AssembledSection[]
  contexts: AssembledContext[]
  variables: Record<string, string | undefined>
}
export interface PromptAssembly extends PromptPresentation {
  systemUpdates: (retry: boolean) => readonly SystemUpdate[]
  tools: ToolSchema[]
}
```

## Compaction

**一句话**：把旧 surface 的一段替换成一条摘要节点；原始事件仍在日志里，summary 是新的 user-role checkpoint。不是删除历史，而是改变派生 surface。

**Evidence** `packages/compaction/compaction/src/index.ts:110-140`

```ts
export abstract class CompactionEngine extends Service {
  ...
  abstract compactIfNeeded(
    agent: CompactionAgentContext,
    trigger: CompactionTrigger,
    signal: AbortSignal,
  ): Promise<CompactionResult | null>
```

**Evidence** `packages/compaction/compaction/src/index.ts:142-193`

```ts
abstract compactNow(
  agent: ManualCompactAgentContext,
  signal: AbortSignal,
  sourceCommandId?: CommandId,
): Promise<CompactionResult | null>
abstract compactRegion(
  start: SessionSeq,
  end: SessionSeq,
  agent: CompactionAgentContext,
  signal?: AbortSignal,
): Promise<CompactionResult>
```

## Projection

**一句话**：从 session 事件纯函数折叠出的读模型；host 维护 watermark/缓存，client 读取 wire view。它不是第二套事实来源。

**Evidence** `packages/session/session-projection/src/index.ts:76-117`

```ts
export interface ProjectionDefinition<K extends string, S> {
  readonly key: K
  readonly stateSchema: ZodType<S>
  init(header: SessionHeader, inheritedEventCount: SessionLogOffset): NoInfer<S>
  apply(state: NoInfer<S>, event: SessionEvent): NoInfer<S>
  wire?: ...
  readonly stateVersion: number
}
```

**Evidence** `packages/session/session-projection/src/index.ts:136-159`

```ts
export type ProjectionChangeListener = (
  session: Session,
  key: Extract<keyof SessionProjectionMap, string>,
  value: unknown,
  seq: SessionSeq,
) => void
export type ProjectionEventChangeListener = (
  session: Session,
  changes: readonly { readonly key: ...; readonly val: unknown }[],
  seq: SessionSeq,
) => void
```

## Subagent / Activation

**一句话**：子 Agent 是一次受管理的 activation：有 durable child Session、稳定 childId、名字、容量槽、取消、结果和 dispose；不是同步函数调用。

**Evidence** `packages/subagent/subagent/src/types.ts:56-74`

```ts
export interface SubagentActivation {
  readonly childId: SessionId
  readonly name: string
  readonly messageId?: MessageId
  readonly result: Promise<SubagentResult>
  dispose(): Promise<void>
}
```

**Evidence** `packages/subagent/subagent/src/manager.ts:322-343`

```ts
async startLocal(
  spec: SubagentActivationSpec,
  prepare: (request: ContinuableCreateRequest) => Promise<ContinuableCreateSpec>,
): Promise<SubagentActivation & { messageId: MessageId }> {
  const parent = spec.parent
  this.assertAdmitting(parent)
  const ancestry = this.ancestryForChild(parent)
  const reservation = this.reserveName(parent, spec.name)
  ...
}
```

## Job

**一句话**：后台工作的 owner-fenced 记录：稳定 id、状态、输出 ring、消费 cursor、观察者 offset、settle 通知和 kill。

**Evidence** `packages/jobs/jobs/src/index.ts:89-114`

```ts
export abstract class JobRegistry extends Service {
  ...
  abstract start(spec: JobSpec): JobId
  abstract list(caller?: SessionId): JobView[]
  abstract get(id: JobId, caller?: SessionId): JobView
  abstract read(id: JobId, caller?: SessionId): JobRead
  abstract readAt(id: JobId, from: number, caller?: SessionId): JobOutputRead
  abstract kill(id: JobId, caller?: SessionId, reason?: string): 'requested' | 'already-finished'
  abstract wait(id: JobId, timeoutMs: number, caller?: SessionId, signal?: AbortSignal): Promise<JobView>
```

## Team / Task board

**一句话**：Team 在 subagent tree 上加一个 durable 共享任务板；任务有 revision、owner、依赖 DAG、advisory write scopes，变更用 CAS。

**Evidence** `packages/team/agent-team/src/task-board.ts:110-155`

```ts
async update(caller, root, request, signal): Promise<TeamTaskView> {
  return this.journal.transact(root.id, async () => {
    const state = this.state(root)
    const current = state.tasks.find(task => task.id === request.taskId)
    if (current.revision !== request.expectedRevision) {
      throw new TeamError(..., 'TEAM_TASK_STALE_REVISION')
    }
    ...
    case 'claim': {
      if (!taskReady(state, current)) {
        throw new TeamError(..., 'TEAM_TASK_BLOCKED')
      }
      ...
    }
```

## Workflow

**一句话**：模型写一段 JS 脚本，用 `agent()/parallel()/pipeline()/phase()/log()` fan-out 子 Agent；前台阻塞父 turn，后台注册成 job；没有 journal/resume。

**Evidence** `packages/workflow/workflow/src/types.ts:25-93`

```ts
export interface WorkflowMeta {
  name: string
  description: string
  whenToUse?: string
  phases?: WorkflowPhase[]
}
export interface WorkflowResult {
  value: unknown
  stopReason: 'completed' | 'cancelled' | 'error'
  error?: string
  errorCode?: WorkflowErrorCode
  agentsStarted: number
}
```

## Seam（Service Definition / Provider / Consumer）

**一句话**：可替换能力的三角色契约：定义接口、实现 provider、消费方；一个 provider 替换改变整个产品，而不是改调用点。

**Evidence** `packages/llm/llm/src/index.ts:1-7`

```ts
/**
 * LLM service: adapter registry with a waterfall-interceptable streaming call
 * API. Exports the `LlmRuntime` default, the abstract `LlmAdapter` for
 * provider backends, and `BlockAssembler` for chunk assembly.
 *
 * @module @deepseek-ai/dsh-llm
 */
```

## Cordis / profile / bundle / patch / preset

**一句话**：DSH 的 composition 机制。Cordis 提供 service/context/lifecycle；profile 是命名组合；bundle 是分发 patch；patch 按 row id 覆盖 config；preset 是 agent 级组合。

**Evidence** `packages/boot/app-boot/src/index.ts:1-7`

```ts
/**
 * Shared boot glue for `dsh` profiles, including the CLI packaged by the Python runtime wheel: load the gitignored
 * `.env`, install the fail-loud Loader guards, resolve the config path (snapshot-aware), load the
 * optional user patch layers from the Harness home (`~/.dsh`), expose its path resolver to
 * config expressions, and drive the Cordis Loader against a leaf `cordis.yml` until the tree settles.
 * @module @deepseek-ai/dsh-app-boot
 */
```

**Evidence** `packages/bundle/base/cordis.patch.yml:1-10`

```yaml
# The dsh-base bundle patch: the shared core of each base-backed profile, applied as
# ONE insert over the empty profile root. Later bundle patches and the user's
# profile cordis.patch.yml address these rows by id, with the last write
# winning per row.
#
# A patch replaces the targeted row's whole `config` rather than merging into
# it ...
```

## 使用提醒

- 这些词汇是**实现概念**，不是产品文案；跨页引用时不要把它们简化成“聊天”“工具”“子任务”。
- 任何“DSH 有 X”的句子，都要能落到本页或对应页面的 Evidence 片段。
- 任何“我们应该 X”的句子，必须标注【判断】，并说明与 DSH 事实的关系。
