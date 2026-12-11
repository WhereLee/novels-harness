# 15 · 当前项目 vs DSH：差距矩阵

> 本页把 DSH 的实现事实与当前仓库源码逐项对齐。每条差距同时给出 DSH 证据和当前项目证据。
> 这不是功能清单，而是“结构能力”清单：同一层缺失，会在很多功能上反复表现为补丁。
> 详细机制见 [03-session](03-session.md)、[05-agent-loop](05-agent-loop.md)、[06-tools](06-tools.md)、[09-subagents](09-subagents.md)、[11-api-client](11-api-client.md)。

## 0. 总结

当前项目不是“DSH 的不完整版本”，而是另一种架构：

- **DSH**：session 事件日志 → agent loop → tools/context/compaction → projection → API/UI；能力通过 seam 组合。
- **当前**：FastAPI handler → 全局 dict + `TurnRuntime` → 单体 `run_question` → registry 工具（V1-10a 已迁，但生产 turn 未接 harness pipeline）→ 手拼 JSON → React 本地 state。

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

**当前事实**：V1-10b 后会话日志是 harness append-only 事件日志，包含 turn/step/assistant/tool 事件；旧 turn JSONL 只在只读档案与导入时存在。

**Evidence** `src/bookfriend/harness/session/session.py:37-60`

```python
class Session:
    """An event-sourced session.

    ``append`` validates the complete batch, writes it through the optional
    sink, and only then commits it to memory. This local JSONL implementation
    chooses a transactional append instead of DSH's asynchronous best-effort
    observer; durability still belongs to ``flush``.
    """

    def __init__(
        self,
        header: SessionHeader,
        events: Iterable[SessionEvent] = (),
        *,
        inherited_event_count: int = 0,
```

**差距**：已关闭（V1-01/04/06/10b）：事件日志支持 step/tool replay 与投影；剩余 fork seed/多进程 lease 见 V1-11/P1。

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

**当前事实**：V1-04/08 后 `AgentLoop` 有 status/owner/durable inbox（next-turn/next-step、steer/inject、cancel cause）；子 Agent completion notice 作为 inbox 输入；旧 `TurnRuntime` 已删除。

**Evidence** `src/bookfriend/harness/agent/inbox.py:1-16`

```python
"""Durable agent inbox: next-turn / next-step queues over the session log."""

from __future__ import annotations

import math
import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Sequence

from ..session.session import Session
from ..session.types import SessionEvent

InboxTarget = Literal["next-turn", "next-step"]
_TARGETS = ("next-turn", "next-step")
```

**差距**：已关闭（V1-04/08）；剩余为异步研究 UX（V1-11）。

**优先级**：P0。

### GAP-03 Tools：if/else vs registry + pipeline

**DSH 事实**：ToolDefinition 有 output schema/render/execute/timeout/concurrency-safe/presentation；pipeline 做参数快照、policy、approval、guard、结果归一化。

**Evidence** `packages/core/tools/src/contracts.ts:57-172`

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

**当前事实**：V1-10a 后 `BookTools.execute` 已改为 domain pack registry 派发；工具定义（参数/output schema、执行、presentation 接缝）在 `src/bookfriend/domains/novel/pack.py`。V1-10b 后生产聊天 turn 已经 harness 工具管线；`agent.py` 仅 knowledge 任务仍直连 `BookTools`（D-57）。

**Evidence** `src/bookfriend/tools.py:87-104`

```python
    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        tool = self.tool_registry.get(name)
        if tool is None:
            return {"error": f"未知工具：{name}"}
        context = ToolRunContext(
            call_id="",
            tool_name=name,
            arguments=args,
            cancel=CancelToken(),
        )
        try:
            return tool.execute(args, context)
        except ToolInputError as exc:
            return {"error": str(exc)}
```

**差距**：工具已是声明式对象，但生产 turn 仍直连旧 loop；timeout/并行/policy/approval 只在 harness 侧实现，生产未接线（V1-10b cutover）。

**优先级**：P0。

### GAP-04 读模型：hand-built payload + React state vs projection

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

**当前事实**：会话读取面是 harness projection API（`HarnessSessionService` + projection registry）；旧 `GET /api/sessions/{id}` 手工组装已删除。

**Evidence** `src/bookfriend/harness/api/controller.py:27-45`

```python
class HarnessSessionService:
    """Read model owner. One instance owns one process's sessions."""

    def __init__(
        self,
        registry: ProjectionRegistry | None = None,
        authorizer: Authorizer | None = None,
    ) -> None:
        self.registry = registry or default_registry()
        self.authorizer = authorizer
        self._sessions: dict[str, Session] = {}
        self._generation = 0
```

**当前事实**：前端只读 projection store；旧 `BookPage` effect 同步本地 messages 已删除。

**Evidence** `web-next/src/features/harness/HarnessBookPage.tsx:36-50`

```tsx
export function HarnessBookPage() {
  const { bookId = "", sessionId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const creatingRef = useRef(false);
  const [errorBanner, setErrorBanner] = useState("");
```

**差距**：已关闭（V1-06/07/10b）：读模型由 projection 派生，前端无本地 transcript 副本；刷新/多标签/重试由 mux generation + seq repair 处理。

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

**当前事实**：harness 的 JSONL 打开时用 `open_turn_closers` 确定性补齐未闭合 turn：先补 tool result，再补 `step/end` 与 `turn/end(interrupted)`；没有 750ms 草稿快照。

**Evidence** `src/bookfriend/harness/session/repair.py:140-160`

```python
def open_turn_closers(
    events: Iterable[SessionEvent],
    cause: OpenTurnCloseCause = "interrupted",
) -> list[SessionEvent]:
    """Return deterministic synthetic events closing one open tail turn.

    Unmatched tool calls receive error results first, followed by an open
    ``step/end`` and a cause-specific ``turn/end``. A balanced or empty log
    returns no events. Synthetic timestamps reuse the last real event time.
    """
```

**差距**：已关闭（V1-01/04）：崩溃恢复合成完整 close 序列；剩余为多进程 lease（P1）与 fork seed（V1-11）。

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

**当前事实**：通用 job 已由 `JobRegistry` 承担（owner fence、output ring、通知、取消、重启恢复）；server 侧 `_jobs` 仅保留 knowledge 构建轮询。

**Evidence** `src/bookfriend/harness/jobs/registry.py:110-125`

```python
class JobRegistry:
    """Process-wide in-memory registry serving one composition."""

    def __init__(
        self,
        *,
        agents: Callable[[str], Any | None] | None = None,
        retain_bytes: int = DEFAULT_RETAIN_BYTES,
        settled_retain_bytes: int = DEFAULT_SETTLED_RETAIN_BYTES,
```

**差距**：已关闭（V1-09/10b）；knowledge job 轮询属 D-57 的残留，不影响聊天。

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

**当前事实**：生产聊天 API 通过 `create_production_router` 调 `ProductionHarness`，读模型经 `HarnessSessionService`；旧 `send_message`/`_session_or_404` 已删除。

**Evidence** `src/bookfriend/app/routes.py:14-24`

```python
    @router.post("/api/harness/sessions/{session_id}/messages")
    def submit_message(session_id: str, body: dict) -> JSONResponse:
        text = str(body.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="text must not be empty")
        try:
            harness.submit(session_id, text)
        except SessionBusy as error:
            raise HTTPException(status_code=409, detail=str(error)) from None
```

**差距**：已关闭（V1-06/10b）；knowledge/书籍 CRUD 仍由旧 handler 承担（D-57）。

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
