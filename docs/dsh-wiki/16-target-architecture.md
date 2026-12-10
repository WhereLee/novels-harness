# 16 · 目标架构（对齐 DSH，服务书友 + 后期 SaaS）

> 本页是**提案**，不是 DSH 的既成事实。每个“DSH 这样做”都附源码证据；每个“我们这样做”都标【判断】。
> 目标：把当前的单体应用改造成一个完整的 agent harness，同时保留书友领域能力；长文本能力本阶段不实现。

## 1. 设计不变量

这 10 条是目标架构的硬约束。任何实现如果违反其中一条，就不进入主干。

### INV-01 Session 是唯一事实来源

【DSH 事实】Session 是 append-only 日志，模型历史由 `deriveMessages()` 从日志派生。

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

【我们的选择】当前 `SessionMeta` JSON、会话 JSONL、`TurnRuntime`、React `messages` 四套状态合并成：

```text
SessionEvent log (durable, append-only)
   ├─ model history (derived)
   ├─ transcript projection
   ├─ session list projection
   ├─ active turn projection
   ├─ citations projection
   └─ subagent/job/task projections
```

`SessionMeta` 只保留非重放性的存储元数据（book id、created_at、title 等），不再承载 `active_turn_id`、`pending_ask` 这类可从事件派生的状态。

### INV-02 每个模型可见事实都是事件

【DSH 事实】Turn/step、user/assistant/system message、tool call/result、request header、compaction 都是 `SessionEventMap` 的成员。

**Evidence** `packages/core/session/src/types.ts:274-419`

```ts
export interface SessionEventMap {
  'turn/start': { turn: number }
  'turn/end': { turn: number; reason: TurnEndReason }
  'step/start': { turn: number; step: number }
  'step/end': { turn: number; step: number }
  'user/message': UserMessage
  'assistant/message': { ... }
  'tool/call': { turn; step; callId; name; arguments }
  'tool/result': { turn; step; message; error?; meta? }
  'request/header': { header; reason; startsSeries? }
  'session/end-seed': { inherited?: true }
}
```

【我们的选择】书友领域的事件目录从 DSH 裁剪，但保留同样的“模型可见即记录”原则：

```text
session/created
turn/start, turn/end
step/start, step/end
user/message, system/message, assistant/message, assistant/attempt
tool/call, tool/result
request/header, request/context
compaction/start, compaction/summary, compaction/end
subagent/start, subagent/end
job/start, job/end
session/end-seed
```

书友特有的 citation/observed span 不一定要成为顶层事件；可以作为 `tool/result` 的 `meta` 或 projection 派生。关键原则是：**UI 展示的东西要么来自事件，要么是事件的纯投影。**

### INV-03 Turn/step 有唯一 owner 和明确生命周期

【DSH 事实】`turn()` 先 append `turn/start`，再 claim 输入；每个 step append `step/start`/`step/end`；`turn/end` 在 finally 中关闭。

**Evidence** `packages/core/agent-loop/src/agent.ts:314-348`

```ts
private async turn(): Promise<boolean> {
  ...
  this.session.append('turn/start', { turn })
  ...
  while (true) {
    ...
    this.session.append('step/start', { turn, step })
    phase.step = step
    const toolRecovery = new ToolCallRecovery()
```

**Evidence** `packages/core/agent-loop/src/agent.ts:386-410`

```ts
const cause = abortedCancelCause(signal)
...
this.inbox.returnClaims()
...
this.session.append('turn/end', { turn, reason: turnEnds! })
```

【我们的选择】`TurnRuntime` 只保留为进程内事件总线/SSE fanout，不再承担领域状态；真正的 turn/step 状态写进 session log。一个 session 同时只允许一个 live turn，由 owner/lease 保证。

### INV-04 输入有两条 durable 队列：next-turn 和 next-step

【DSH 事实】Inbox projection 保存 `next-turn`/`next-step`，claim 时按 target 消费；`steer` 进 next-step，`followup` 进 next-turn，`inject` 不唤醒。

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
```

【我们的选择】当前 `pending_ask`/`retryQuestion`/`stoppedQuestion` 这些前端状态改成 inbox/投影：

- 普通用户消息：next-turn
- 运行中的“补充一句/纠偏”：next-step（steer）
- 子 Agent completion notice：next-step 或 next-turn，取决于父是否 idle
- 系统注入（时间、阅读上下文、引用提示）：inject

### INV-05 工具必须经过 registry + pipeline

【DSH 事实】ToolDefinition 有 canonical output schema、render、execute、timeout、concurrency-safe、presentation；pipeline 负责 lookup、参数快照、policy、approval、guard、execute、post-execute、结果归一化。

**Evidence** `packages/core/tools/src/contracts.ts:57-100`

```ts
export interface ToolDefinition extends ToolSchema {
  readonly output: ToolOutputDefinition
  execute(args: unknown, exec: ToolRunContext): Promise<unknown>
  projectContent?(...): ContentBlock[] | undefined
  finalizeContent?(...): ContentBlock[] | undefined
  timeoutMs?: number
  readonly guidance?: ToolGuidance
  readonly environment?: ToolEnvironmentMode
  ...
  isConcurrencySafe?(args: unknown): boolean
  presentCall?(args: unknown): ToolCallView | undefined
  presentResult?(args: unknown, result: ToolResult): ToolResultView | undefined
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

【我们的选择】`BookTools.execute` 的 if/else 拆成：

```python
class ToolDefinition:
    name: str
    description: str
    parameter_schema: JsonSchema
    output_schema: JsonSchema
    execute(args, ctx) -> JsonValue
    render(args, value) -> list[ContentBlock]
    timeout_s: float | None
    concurrency_safe: bool
```

`ToolRegistry` 按 agent/session scope 解析；`ToolPipeline` 负责参数校验、取消、超时、结果归一化、错误 taxonomy、presentation。书友工具保持领域实现，但通过统一接口挂载。

### INV-06 Context 是组装出来的，不是拼字符串

【DSH 事实】System prompt 由有序 sections、dynamic contexts、tool schemas、variables 组装；每次组装与 session 已 admission 的 section 比较，生成增量 `system/message`。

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

【我们的选择】当前 `build_system_prompt`/`build_research_prompt` 拆成：

```text
prompt/sections/
  identity.py
  reader_persona.py
  book_context.py
  citation_policy.py
  tool_guidance.py
  safety.py
prompt/context/
  time.py
  reader_profile.py
  session_reference.py
  subagent_identity.py
```

每个 section 有 name/order/text provider；每次请求只追加变化的 section，不在每轮重写整段 prompt。

### INV-07 Compaction 是 surface 替换，不是删历史

【DSH 事实】Compaction 把旧 surface 段替换成一条 summary 节点；原始事件保留；有 durable `compaction/start`/`compaction/end` 锁。

**Evidence** `packages/compaction/compaction/src/index.ts:110-166`

```ts
export abstract class CompactionEngine extends Service {
  abstract compactIfNeeded(agent, trigger, signal): Promise<CompactionResult | null>
  abstract compactNow(agent, signal, sourceCommandId?): Promise<CompactionResult | null>
  abstract compactRegion(start, end, agent, signal?): Promise<CompactionResult>
}
```

**Evidence** `packages/compaction/compaction/src/index.ts:142-151`

```ts
/**
 * Explicitly compact useful history even below automatic pressure thresholds.
 * ... append a standalone `compaction/start` before summarization.
 * That durable marker is the compaction lock until one `compaction/end` attempt.
 */
```

【我们的选择】当前“手动 compact + 旧工具结果裁剪”升级成：

- `compaction/start`（durable lock）
- `compaction/summary`（摘要内容）
- `compaction/end`（成功/失败）
- `surfaceOp: replace` 的 summary checkpoint
- token meter 基于真实请求/usage 校准
- 自动触发：pre-step 压力、context overflow、模型切换
- 书友领域保留“引用/证据不可丢”的规则：摘要可以压缩对话，但不能把已核引文从 projection 中丢掉

### INV-08 读模型是 projection，不是 hand-built payload

【DSH 事实】ProjectionDefinition 是纯 fold；注册表驱动所有 commit event；client 读 wire view；cache 有 stateVersion。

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

【我们的选择】定义这些 projection：

| key | 内容 | 消费者 |
|---|---|---|
| `sessionList` | 标题、消息数、最近活动、active status | 书架/侧栏 |
| `transcript` | 渲染用 messages、turn 边界、status | 聊天列 |
| `activeTurn` | 当前 turn/step、草稿、elapsed、cancel 状态 | 聊天列/状态行 |
| `citations` | 本轮 quoted/observed/stale | 引用抽屉 |
| `inbox` | next-turn/next-step/pending ask | composer/提示 |
| `subagents` | 树、状态、容量 | 子 Agent 面板 |
| `jobs` | 后台任务状态/输出摘要 | 任务面板 |
| `reader` | 阅读档案/偏好投影 | 侧栏/设置 |

`GET /api/sessions/{id}` 不再手拼这些字段；它读 projection snapshot。SSE 推送 projection patch + 进程内 assistant stream 帧。

### INV-09 子 Agent / Job 是 session-backed activation

【DSH 事实】SubagentActivation 有 childId/name/result/dispose；JobRegistry 有 owner-fenced id/status/output/read/kill/wait。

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

**Evidence** `packages/jobs/jobs/src/index.ts:89-114`

```ts
export abstract class JobRegistry extends Service {
  abstract start(spec: JobSpec): JobId
  abstract list(caller?: SessionId): JobView[]
  abstract get(id: JobId, caller?: SessionId): JobView
  abstract read(id: JobId, caller?: SessionId): JobRead
  abstract kill(id: JobId, caller?: SessionId, reason?: string): 'requested' | 'already-finished'
  abstract wait(id: JobId, timeoutMs: number, caller?: SessionId, signal?: AbortSignal): Promise<JobView>
}
```

【我们的选择】书友先做 `SubagentActivation`（research child），后做通用 `JobRegistry`。子 Agent = 独立 Session + turn + 自己的工具；父 Session 只记录 `subagent/start`/`subagent/end` 和 completion notice。不要再用同步 `_run_research()`。

### INV-10 持久化在副作用之前 checkpoint

【DSH 事实】`session-checkpoint-policy` 在模型请求前、顶层工具 body 前、下一步前 flush；checkpoint 失败则 fail-closed，不调用下游。

**Evidence** `packages/session/session-checkpoint-policy/src/index.ts:29-38`

```ts
function afterCheckpoint(
  ctx: Context,
  session: Session,
  next: () => AsyncIterable<StreamChunk>,
): AsyncIterable<StreamChunk> {
  return (async function* (): AsyncIterable<StreamChunk> {
    await ctx.sessions.flush(session)
    yield* next()
  })()
}
```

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

【我们的选择】模型调用/工具副作用前必须 `flush`；失败就拒绝，不“先执行再补日志”。这是崩溃恢复和审计的底线。

## 2. 目标代码布局

【判断】建议新代码不继续塞进 `bookfriend/server.py` / `bookfriend/agent.py`，而是按 harness 分层：

```text
src/
  harness/
    session/          # events, session, store, persistence, repair, fork
    projection/       # projection registry, cache, snapshot
    agent/            # Agent, AgentHandle, registry, loop, inbox
    llm/              # adapter registry, prepared call, stream, retry
    tools/            # definition, registry, pipeline, batch, presentation
    context/          # prompt sections, contexts, token meter
    compaction/       # engine, basic backend, pruner
    subagent/         # activation, provider, control, catalog
    jobs/             # registry, local backend, tools
    api/              # gateway, session controller, projections, SSE
  domain/
    book/             # library, ingest, book map, chapters
    reader/           # profile, reading memory, citations, evidence
    chat/             # book-specific tools and prompts
  app/
    server.py         # thin FastAPI adapter only
    web/              # frontend
```

依赖方向：

```text
app -> api -> agent -> tools/context/llm -> session
domain -> tools (via interfaces), never api/agent
```

【判断】`domain` 不依赖 `harness` 的具体实现，只依赖 harness 暴露的 tool/context 接口；这样长文本能力以后可以替换/扩展，不会牵动核心 runtime。

## 3. 目标运行时流程

```text
POST /api/sessions/{id}/prompts
  -> validate tenant/user/session
  -> append user/message (source=user)
  -> agent.followup(message)
  -> return { turn_id, accepted: true }
  -> SSE /api/sessions/{id}/stream

AgentLoop:
  claim inbox.next-turn
  append turn/start
  assemble prompt sections + tools
  append system/message updates
  append request/header
  flush
  stream model
  append assistant/message (or assistant/attempt)
  append tool/call*
  execute tool batch through pipeline
  append tool/result*
  append step/end
  repeat if tool results or next-step input
  append turn/end

ProjectionRegistry:
  fold every committed event
  publish projection changes to SSE / snapshot readers

Frontend:
  session store keyed by session_id
  projection snapshot + patches
  transcript/active turn/citations/inbox/subagents/jobs derived
  optimistic user message with client message id, reconciled by server event
```

【判断】这套流程与当前 `send_message` 的最大区别：

- 请求立即返回 `turn_id`，不再把 HTTP 连接当作 worker 生命周期；
- SSE 可以后 attach，也可以多标签；
- UI 不复制 transcript，而是消费 projection；
- 取消、子 Agent、job、compaction 都通过 session/agent 接口，不走 server 全局 dict。

## 4. 前端目标

【判断】前端不是“把现有组件修好”，而是重做状态层：

```text
web-next/src/
  runtime/
    sessionStore.ts      # session-keyed projection cache
    stream.ts            # SSE/WS transport, cursor, reconnect
    commands.ts          # prompt/cancel/retry/fork/compact
  features/
    library/
    chat/
      Transcript.tsx
      Composer.tsx
      ActivityPanel.tsx
      SubagentPanel.tsx
      CitationDrawer.tsx
    sessions/
    reader/
```

硬约束：

1. `messages` 不再由 `BookPage` 本地维护；transcript 是 `sessionStore` 的 projection。
2. `useTurnStream` 只做 transport：解析帧、更新 cursor、重连；不做 session 语义。
3. 每个 UI 状态有明确来源：active turn / inbox / citation / subagent / job。
4. 乐观消息有 `client_message_id`，服务端 `user/message` 到达后替换，不重复。
5. 多标签通过 projection patch + cursor 同步，不靠 `sessionStorage` 猜状态。
6. 所有异步操作有显式状态机：idle / submitting / running / waiting_input / cancelling / interrupted / failed。
7. 视觉/交互验收和 Playwright 一起做，不把“能点”当完成。

## 5. SaaS 边界

【判断】当前实现单进程，但目标接口必须允许后期 SaaS：

| 能力 | 当前 | 目标 seam |
|---|---|---|
| 身份 | HMAC 服务间 | `Principal`/`Tenant` context + auth middleware |
| 存储 | 本地文件/JSONL | `SessionPersistence` 接口，JSONL/SQLite/远端 backend |
| Session owner | 进程内 dict | `SessionController` + 写租约 |
| 事件分发 | SSE + 进程内 | projection feed + 跨进程 bus 可替换 |
| Job/Activation | 进程内 | registry 接口 + 可恢复 backend |
| 配额 | 无 | token/concurrency/storage quota |
| 审计 | 部分 trace | tenant/session/turn/agent 维度事件 |
| 多进程 | 不支持 | durable mailbox/lease（后期） |

不要求现在实现，但要求：

- 不在业务层直接读写全局 dict；
- 不把 `process.cwd()`、本地路径、单例当接口；
- 所有 id 都有 tenant/session 归属；
- 事件写入有 owner/lease 抽象，哪怕当前实现是 `threading.Lock`；
- API 从 principal 取 tenant，而不是从 URL 猜。

## 6. 迁移策略

### Phase 0：冻结与考古（本次调研）

- 产出本 wiki。
- 冻结当前 API/前端行为清单和测试基线。
- 标记保留/替换/删除的模块。

### Phase 1：新 session/event/projection 内核（不接 UI）

- 新 `harness/session` + `harness/projection` + `harness/agent` 最小骨架。
- JSONL/SQLite backend 只做一种，接口留好。
- 旧 session 导入器：把 `turn_start`/`turn`/snapshot 转成新事件。
- 影子模式：同一请求同时写旧/新日志，比较投影结果。
- 验收：replay、resume、interrupted repair、projection snapshot。

### Phase 2：Agent loop + LLM + tools

- 新 loop 接管 turn/step/inbox/cancel。
- LLM adapter 接管 Responses/Chat。
- Tool registry/pipeline 接管 BookTools。
- 旧 `run_question` 只保留为 domain fallback，逐项下线。
- 验收：同一组问题回答质量不回退；工具调用/引用/停止行为一致。

### Phase 3：API + 前端切换

- 新 session controller/projection API。
- 新前端 sessionStore；旧 `BookPage` 下线。
- 多标签/刷新/断线/取消/重试 E2E。
- 验收：Playwright + 真实浏览器 + 真实后端。

### Phase 4：编排能力

- 子 Agent activation（research 先行）。
- jobs registry。
- compaction 正式化。
- 后续再评估 Team/Workflow。

### Phase 5：SaaS seams

- tenant/principal、存储分区、租约、配额、审计。
- 不改变核心 runtime 语义，只替换 backend/adapter。

## 7. 明确不做（本阶段）

- 长文本小说新能力（检索/记忆/多书/长上下文优化）。
- Cordis 插件树 / profile-bundle-patch 的完整复制。
- ACP/Codex/Claude Code 外部 backend。
- 多进程/跨进程 mailbox/lease 的实现。
- Team/Workflow 的完整实现。
- 自动 goal continuation / plan mode。

## 8. 验收标准

- 任何 UI 状态都能从 session projection 解释，不能靠 React 本地补。
- 任何模型请求都能从 session log 重建；重启后不丢 turn/step/tool 事实。
- 任何工具调用都有 schema、参数快照、取消、结果、错误分类、presentation。
- 任何后台工作都有 owner、状态、输出、完成通知/取消。
- 任何子 Agent 都是独立 Session，可 attach、可恢复、可停止。
- 旧代码的删除有清单；不能长期保留两套 runtime。
- 真实浏览器/后端证据通过，不以 pytest 代替。

## 9. 本页依赖的 DSH 页面

- `03-session.md`、`04-persistence.md`：事件、恢复、投影
- `05-agent-loop.md`：turn/step/inbox/cancel
- `06-tools.md`：registry/pipeline/batch
- `07-context.md`、`08-compaction.md`
- `09-subagents.md`、`10-orchestration.md`
- `11-api-client.md`
- `14-current-architecture.md`、`15-current-gap.md`
