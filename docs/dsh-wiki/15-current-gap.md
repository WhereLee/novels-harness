# 15 · 当前项目 vs DSH：差距矩阵

> 本页把 DSH 的实现事实与当前仓库源码逐项对齐。每条差距同时给出 DSH 证据和当前项目证据。
> 这不是功能清单，而是“结构能力”清单：同一层缺失，会在很多功能上反复表现为补丁。
> 详细机制见 [03-session](03-session.md)、[05-agent-loop](05-agent-loop.md)、[06-tools](06-tools.md)、[09-subagents](09-subagents.md)、[11-api-client](11-api-client.md)。

## 0. 总结

当前项目不是“DSH 的不完整版本”，而是另一种架构：

- **DSH**：session 事件日志 → agent loop → tools/context/compaction → projection → API/UI；能力通过 seam 组合。
- **当前**：FastAPI handler → 全局 dict + `TurnRuntime` → 单体 `run_question` → if/else 工具 → 手拼 JSON → React 本地 state。

差距集中在六层：session、loop、tools、context、projection、orchestration。

## 1. P0 差距

### GAP-01 Session 事件粒度：turn 级 vs step/event 级

**DSH 事实**：`SessionEventMap` 包含 turn/step、user/assistant/system、tool call/result、request header、compaction 等；模型历史从日志派生。

**Evidence** `packages/core/session/src/types.ts:274-419`

```ts
export interface SessionEventMap {
  'turn/start': { turn: number }
  'turn/end': { turn: number; reason: TurnEndReason }
  'step/start': { turn: number; step: number }
  'step/end': { turn: number; step: number }
  'user/message': UserMessage
  'assistant/message': { ... }
  'tool/call': { ... }
  'tool/result': { ... }
  'request/header': { ... }
  'session/end-seed': { inherited?: true }
}
```

**DSH 事实**：`deriveMessages()` 是唯一历史派生路径。

**Evidence** `packages/core/session/src/session.ts:205-223`

```ts
/**
 * Derive the LLM message history by walking the ordered sequences of
 * message-producing events maintained by `surfaceOp` markers. ...
 */
deriveMessages(): Message[]
```

**当前事实**：会话 JSONL 只有 `turn`、`turn_start`、`turn_snapshot`、`compaction`；没有 step/assistant/tool call 事件。

**Evidence** `src/bookfriend/session.py:47-77`

```python
record = {
    "type": "turn",
    "turn_id": result.turn_id,
    "question": result.question,
    "answer": result.answer,
    "status": result.status,
    "tool_trace": result.tool_trace,
    "citations": result.citations,
    "trace": result.trace,
}
```

**差距**：

- 不能精确 replay 一轮中的 step/tool 序列；
- 不能 fork 在某个 turn/step 边界；
- 不能从事件派生 active turn 以外的 UI；
- 崩溃最多保留 snapshot，不能恢复 tool call 配对；
- 任何“继续/重试/引用”都只能靠 turn 级字段和前端猜。

**优先级**：P0。

### GAP-02 Agent loop：DSH 有 owner/status/inbox，当前是 turn runtime

**DSH 事实**：Agent 有 status、inbox、cancel、whenIdle；输入分 next-turn/next-step。

**Evidence** `packages/core/agent-loop/src/agent.ts:168-187`

```ts
send(message: UserMessage, target: InboxTarget, wakeup: boolean): void {
  ...
}
followup(input: UserMessage): void { this.send(input, 'next-turn', true) }
steer(input: UserMessage): void { this.send(input, 'next-step', true) }
inject(input: UserMessage): void { this.send(input, 'next-step', false) }
```

**DSH 事实**：inbox 是 session-backed projection，有 claim/return/interrupted 恢复。

**Evidence** `packages/core/agent-loop/src/inbox.ts:93-122`

```ts
export const inboxProjectionDefinition = {
  key: 'inbox',
  stateSchema: inboxStateSchema,
  init: () => ({ queues: { 'next-turn': [], 'next-step': [] }, claim: { pending: [], interrupted: [] } }),
  apply(state, event) {
    switch (event.type) {
      case 'agent/inbox/spliced': return foldInboxSplice(state, event)
      case 'step/start': ...
      case 'turn/end': ...
      case 'session/end-seed': ...
    }
  },
}
```

**当前事实**：`TurnRuntime` 有 in-memory event list、cancel_event、done_event；没有 status/inbox/steer/inject，只有“一次请求 → 一个 turn”。

**Evidence** `src/bookfriend/turns.py:16-50`

```python
class TurnRuntime:
    TERMINAL = frozenset({"done", "cancelled", "error"})
    def __init__(...):
        self.cancel_event = threading.Event()
        self.done_event = threading.Event()
        self._events: list[TurnEvent] = []
```

**差距**：

- 没有 `AgentStatus`/`whenIdle`/owner；
- 没有 `steer`/`inject`；
- 没有 inbox 持久化和 interrupted claim 恢复；
- 取消只对当前 turn 生效，不能表达“停止后继续/保留队列”；
- 无法把子 Agent completion 作为 inbox 输入送回父 Agent。

**优先级**：P0。

### GAP-03 Tools：if/else vs registry + pipeline

**DSH 事实**：ToolDefinition 有 output schema/render/execute/timeout/concurrency-safe/presentation；pipeline 做参数快照、policy、approval、guard、结果归一化。

**Evidence** `packages/core/tools/src/contracts.ts:57-100`

```ts
export interface ToolDefinition extends ToolSchema {
  readonly output: ToolOutputDefinition
  execute(args: unknown, exec: ToolRunContext): Promise<unknown>
  projectContent?(...): ContentBlock[] | undefined
  finalizeContent?(...): ContentBlock[] | undefined
  timeoutMs?: number
  readonly guidance?: ToolGuidance
  isConcurrencySafe?(args: unknown): boolean
  presentCall?(args: unknown): ToolCallView | undefined
  presentResult?(args: unknown, result: ToolResult): ToolResultView | undefined
}
```

**DSH 事实**：batch 支持并行安全调用、exclusive barrier、模型顺序结果、abort 时合成跳过结果。

**Evidence** `packages/core/tools/src/batch.ts:1-12`

```ts
/**
 * Schedules one assistant step's tool calls. Exclusive calls form barriers;
 * parallel calls use a bounded rolling pool and are reclassified before start.
 * Dispatch may overlap, while policy, results, and result context remain
 * model-ordered. Abort or an internal scheduler failure stops replenishment
 * and drains started calls.
 */
```

**当前事实**：`BookTools.execute` 是一个 if/else 链；工具 schema 是静态 `BOOK_TOOL_SCHEMAS`，没有 output schema、timeout、并发分类、presentation 或统一错误。

**Evidence** `src/bookfriend/tools.py:394-404`

```python
def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
    try:
        if name == "list_chapters":
            start = int(args.get("start", 1))
            ...
        if name == "search_text":
            ...
```

**差距**：schema 与执行分离、没有 policy/approval/guard、没有 timeout/并行/展示；新增工具要改大函数和前端分支。

**优先级**：P0。

### GAP-04 读模型：projection 已落地，旧 payload/SSE 仍在迁移

**DSH 事实**：ProjectionDefinition 是纯 fold；框架驱动每个 commit event；client 读 wire view。

**Evidence** `packages/session/session-projection/src/index.ts:76-117`

```ts
export interface ProjectionDefinition<K extends string, S> {
  readonly key: K
  readonly stateSchema: ZodType<S>
  init(header, inheritedEventCount): NoInfer<S>
  apply(state, event): NoInfer<S>
  wire?: { viewSchema; view(state); summary? }
  readonly stateVersion: number
}
```

**当前事实**：旧 `GET /api/sessions/{id}` 仍在手拼 payload；新 `GET /api/sessions/{id}/projections` 已走 `default_registry()`，并支持旧会话回填。

**Evidence** `src/bookfriend/server.py:1977-2012`

```python
@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> dict[str, Any]:
    ...
    return {
        "session": meta.to_dict(),
        "book": record.to_dict(),
        "messages": store.messages(...),
        "turns": [ {...} for turn in turns ],
        "active_turn": _active_turn_payload(record, meta, store),
        "pending_ask": meta.pending_ask,
    }
```

**Evidence** `src/bookfriend/server.py:2037-2045`

```python
@app.get("/api/sessions/{session_id}/projections")
def get_session_projections(session_id: str) -> dict[str, Any]:
    ...
    path = _ensure_harness_session(record, meta, manager)
    session = load_session_readonly(path)
    return _harness_view(record, meta, session)
```

**当前事实**：新前端已不再把 transcript 复制进 `messages`；`sessionStore` 从 projection 水合，SSE 只更新 active turn。

**Evidence** `web-next/src/runtime/sessionStore.ts:202-240`

```ts
export function sessionReducer(state, action) {
  switch (action.type) {
    case "hydrate": {
      const view = action.view;
      ...
      return {
        ...state,
        transcript: projectionToTranscript(projections.transcript.messages),
        active: activeFromProjection(projections.activeTurn),
        pendingAsk: projections.pendingAsk ?? null,
      };
    }
```

**差距**：读侧已经切到 projection，但写路径仍是旧 `TurnRuntime`，SSE 仍是旧 `status/delta/process/done` 帧；旧 `/api/sessions/{id}` 只是迁移期兼容层，尚未删除。还没有 projection cache/增量 patch/状态版本。

**优先级**：P0。

### GAP-05 子 Agent：同步 research vs activation

**DSH 事实**：SubagentActivation 有 childId/name/result/dispose；manager 有 capacity/depth/cold resume/catalog；工具立即返回 name，完成走 notice。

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

**DSH 事实**：`startLocal()` 在 initial inbox acceptance 后返回；失败回滚 activation/capacity。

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

**当前事实**：`_run_research()` 创建临时 `BookFriendAgent`，同步 `run_question()`，返回 brief；没有 child Session/id/lifecycle，也不传 `cancel_check`。

**Evidence** `src/bookfriend/agent.py:2032-2085`

```python
child = BookFriendAgent(
    self.book, self.provider, self.model,
    max_steps=8, max_tool_calls=6, time_budget_s=90.0,
    mode="research", depth=self.depth + 1, max_depth=self.max_depth,
)
result = child.run_question(task, max_tool_calls=24)
return {"brief": result.answer, "status": result.status, "tool_trace": result.tool_trace, "usage": result.usage}
```

**差距**：父 turn 阻塞；子 Agent 无 durable Session/无法恢复；父取消不传子；无 catalog/list/send/interrupt/wait；无容量/深度 runtime 错误；无 structured output/failure taxonomy；无 UI 子 Agent 面板。

**优先级**：P0。

### GAP-06 持久化/崩溃恢复：turn 级 snapshot vs event checkpoint

**DSH 事实**：`session-checkpoint-policy` 在模型请求前/工具 body 前 flush；失败 fail-closed。

**Evidence** `packages/session/session-checkpoint-policy/src/index.ts:63-82`

```ts
export function apply(ctx: Context): void {
  ctx.on('llm/stream', (options, next): AsyncIterable<StreamChunk> => {
    if (options.sessionId === undefined) return next()
    const session = ctx.sessions.get(options.sessionId)
    return session === undefined ? next() : afterCheckpoint(ctx, session, next)
  })

  ctx.on('tools/execute', async (exec, next): Promise<ToolExecutionResult> => {
    if (exec.agent === undefined || exec.parent !== undefined) return next()
    await ctx.sessions.flush(exec.agent.session)
    if (exec.signal.aborted) return abortedBeforeDispatchResult()
    return next()
  })
}
```

**DSH 事实**：`openTurnClosers()` 为崩溃尾部补 synthetic tool results + turn/end。

**Evidence** `packages/core/session/src/repair.ts:53-98`

```ts
export function openTurnClosers(events: readonly SessionEvent[], cause: OpenTurnCloseCause): SessionEvent[] {
  ...
  const closers: SessionEvent[] = recovery.results()
  ...
  closers.push({ type: 'turn/end', seq: SessionSeq(seq++), time, data: { turn: openTurn, reason: { kind: cause.kind } } })
  return closers
}
```

**当前事实**：每 750ms 写 `turn_snapshot`；崩溃后 `_recover_interrupted_turns()` 用 snapshot 合成一个 `interrupted` turn。没有 tool result 配对，没有 checkpoint 前副作用屏障。

**Evidence** `src/bookfriend/server.py:467-482`

```python
def _start_turn_snapshotter(store, runtime):
    def run():
        while not runtime.closed:
            time.sleep(_TURN_SNAPSHOT_INTERVAL_S)
            snapshot = runtime.snapshot()
            ...
            store.append_turn_snapshot(...)
```

**差距**：崩溃最多丢 750ms 草稿，但 tool call 配对/step 状态不可恢复；没有“副作用前先落盘”；没有 synthetic tool result；没有 fork seed/resume marker；没有 persistence lease/多进程 writer 保护。

**优先级**：P0（语义层），P1（多进程）。

## 2. P1 差距

### GAP-07 Context/prompt：字符串拼接 vs sections

**DSH 事实**：PromptSection 有 name/order/text provider/retirement；assembly 生成增量 system/message。

**Evidence** `packages/core/system-prompt/src/index.ts:64-100`

```ts
export interface PromptSection {
  readonly name: string
  readonly order: number
  readonly text: string | ((context: AssembleContext) => string)
  ...
  readonly retirement?: string
}
```

**当前事实**：`build_system_prompt()` 返回一大段 f-string；`run_question` 再追加“立场连续性”等字符串。

**Evidence** `src/bookfriend/prompts.py:136-148`、`src/bookfriend/agent.py:497-507`

```python
def build_system_prompt(
    title: str,
    profile_summary: str = "",
) -> str:
    ...
    return _TEMPLATE.replace("{title}", title).replace(
        "{profile}", profile
    )
```

**差距**：无法按 section 增量更新/退役；无法观察哪段 prompt 来自哪个能力；无法为不同 agent preset 组合；容易重复/冲突。

**优先级**：P1。

### GAP-08 Compaction：手动摘要 vs engine/bracket

**DSH 事实**：CompactionEngine 有 compactIfNeeded/compactNow/compactRegion；durable `compaction/start` 是锁，summary 是 surface replace。

**Evidence** `packages/compaction/compaction/src/index.ts:110-166`

```ts
export abstract class CompactionEngine extends Service {
  abstract compactIfNeeded(...): Promise<CompactionResult | null>
  abstract compactNow(...): Promise<CompactionResult | null>
  abstract compactRegion(...): Promise<CompactionResult>
}
```

**当前事实**：`compact_history`/`_maybe_compact` 在 agent 内手动摘要；`/api/sessions/{id}/compact` 调它；没有 durable bracket，没有自动 pressure/overflow 触发。

**Evidence** `src/bookfriend/agent.py:433-448`

```python
def compact_history(
    self,
    history: list[dict[str, Any]],
    *,
    force: bool = True,
    memory_anchors: dict[str, list[str]] | None = None,
) -> tuple[...]:
    usage = Usage()
    compacted, meta = self._maybe_compact(...)
    return compacted, meta, usage.as_dict()
```

**差距**：压缩与 turn 生命周期没有锁关系；并发手动压缩/正常请求可能竞争；没有 token meter 统一；没有 surface replace 的可重放记录。

**优先级**：P1。

### GAP-09 Job：dict/thread vs registry

**DSH 事实**：JobRegistry 有 owner、id、status、output ring、read/readAt/kill/wait；tool-jobs 支持 completion notice + idle wake。

**Evidence** `packages/jobs/jobs/src/index.ts:89-114`

```ts
export abstract class JobRegistry extends Service {
  abstract start(spec: JobSpec): JobId
  abstract list(caller?: SessionId): JobView[]
  abstract read(id: JobId, caller?: SessionId): JobRead
  abstract kill(id: JobId, caller?: SessionId, reason?: string): 'requested' | 'already-finished'
  abstract wait(...): Promise<JobView>
}
```

**当前事实**：`_jobs` dict + `_submit_job` 线程；只服务知识库构建，没有 owner/通知/取消协议。

**Evidence** `src/bookfriend/server.py:193-203`、`624-647`

```python
_jobs: dict[str, dict[str, Any]] = {}
...
def _submit_job(book_id, kind, busy_detail, work):
    ...
    job = {"job_id": job_id, "status": "running", ...}
```

**差距**：后台任务不可观察、不可恢复、不可取消；不能作为子 Agent/长任务的统一基础。

**优先级**：P1。

### GAP-10 API/session controller：handler 直连 vs controller/projection

**DSH 事实**：SessionController 负责冷读、Agent 命令、live control state、projection、history、cancel、fork 等。

**Evidence** `packages/api/session-controller/src/index.ts:1-24`

```ts
/** Session Remote owner: cold reads, explicit Agent commands, and live control state. */
...
import { HistoryController } from './history/controller.ts'
import { StateController } from './state/controller.ts'
import { WebController } from './web/controller.ts'
```

**当前事实**：FastAPI handler 直接访问 `_session_or_404`、`SessionStore`、`_turn_runtimes`、`_active_turn`；每个 endpoint 都知道内部结构。

**Evidence** `src/bookfriend/server.py:2476-2560`

```python
@app.post("/api/sessions/{session_id}/messages")
def send_message(...):
    record, meta, manager = _session_or_404(session_id)
    ...
    with _send_lock:
        runtime = _get_turn(turn_id)
        ...
```

**差距**：API 与 runtime 强耦合；不能替换 transport；难以做权限/租户/审计；每个新读模型都要改 handler。

**优先级**：P1。

## 3. P2 差距

### GAP-11 Composition/preset

**DSH 事实**：profile/bundle/patch 组合；preset 可给不同 agent 不同 persona/tools。

**Evidence** `packages/preset/agent-preset/src/index.ts:11-29`

```ts
/** Registers child plugin configuration without owning Agents using older revisions. */
export default class AgentPreset {
  static inject = ['agentPresets']
  static readonly [EntryGroup.key] = true
  static Config = z.object({
    id: z.string().required(),
    name: z.string(),
    description: z.string(),
    order: z.number(),
    plugins: z.array(z.any()).required(),
  })
  async* [Service.init]() {
    yield await this.ctx.agentPresets.register(this.config)
  }
}
```

**当前事实**：所有配置来自环境变量和单例；没有 preset/composition。

**差距**：无法为“主 Agent / research 子 Agent / 未来 reviewer”配置不同模型、工具、提示词；只能改构造参数。

**优先级**：P2（但子 Agent 阶段会变成 P1）。

### GAP-12 Team/Workflow/Goal/Todo

**DSH 事实**：Team task board、Workflow fan-out、Goal、Todo 都存在，且建立在 session/agent/subagent 之上。

**Evidence** `packages/team/agent-team/src/task-board.ts:110-155`

```ts
async update(
  caller: Agent,
  root: Agent,
  request: UpdateTeamTaskRequest,
  signal?: AbortSignal,
): Promise<TeamTaskView> {
  return this.journal.transact(root.id, async () => {
    ...
    if (current.revision !== request.expectedRevision) {
      throw new TeamError(..., 'TEAM_TASK_STALE_REVISION')
    }
    ...
```

**当前事实**：没有共享任务板、workflow、goal、todo；复杂题靠 `run_question` 内部变量。

**差距**：多子 Agent 分工、长任务编排、计划可见性都缺。

**优先级**：P2；但目标架构要预留 session event 和 projection。

### GAP-13 多租户/多进程

**DSH 事实**：`remoteAccess`/principal 存在；但 subagent/job runtime 仍是 process-local，跨进程未完成。

**Evidence** `packages/api/session-controller/src/index.ts:214-218`

```ts
async list(_request, signal): Promise<SessionListValue> {
  const items = await this.listState.list(signal)
  return { items: items.filter(item => this.ctx.remoteAccess.allows({ kind: 'session', id: item.sessionId })) }
}
```

**当前事实**：只有 Java→Python HMAC；没有 user/tenant 身份；所有 session 全局共享。

**Evidence** `src/bookfriend/internal_auth.py:98-127`

```python
class InternalAuthMiddleware:
    """Java → Python 的服务间鉴权。"""
    ...
    if scope.get("type") != "http" or not self.secret:
        await self.app(scope, receive, send)
        return
```

**差距**：SaaS 需要 principal/tenant/配额/审计；需要 session owner/lease；当前接口没有承载点。

**优先级**：P2（当前单进程），但接口必须在 Phase 1 留好。

## 4. 为什么这些是“补丁”而不是“功能缺失”

当前每加一个功能，都要在 4 个地方同步：

1. `server.py` 的 payload/状态；
2. `SessionStore` 的 turn 字段；
3. `TurnRuntime` 的事件；
4. `BookPage`/`useTurnStream` 的本地 state。

这就是补丁式架构的根源。DSH 的对应做法是：

- 新事实 → 新 session event；
- 新读模型 → 新 projection；
- 新能力 → 新 tool/policy；
- 新 Agent → 新 activation/preset。

目标不是“把四个地方改得更好”，而是把四个地方合并成一个事件源 + 多个纯投影。

## 5. 相关页面

- [03-session](03-session.md)、[04-persistence](04-persistence.md)
- [05-agent-loop](05-agent-loop.md)
- [06-tools](06-tools.md)
- [07-context](07-context.md)、[08-compaction](08-compaction.md)
- [09-subagents](09-subagents.md)、[10-orchestration](10-orchestration.md)
- [11-api-client](11-api-client.md)
- [14-current-architecture](14-current-architecture.md)
- [16-target-architecture](16-target-architecture.md)、[17-migration-saas](17-migration-saas.md)
