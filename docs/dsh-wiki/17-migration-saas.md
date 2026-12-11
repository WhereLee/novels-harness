# 17 · 迁移与 SaaS 演进

> 本页回答两个问题：
> 1. 怎么从当前单体迁移到目标架构，而不产生第二座屎山；
> 2. 单进程实现如何为后期 SaaS 留边界，而不现在实现分布式系统。

## 0. 证据基础

本页的“DSH 事实”来自以下源码；具体机制见 `03-session.md`、`04-persistence.md`、`05-agent-loop.md`、`06-tools.md`、`09-subagents.md`、`10-orchestration.md`、`11-api-client.md`。迁移动作本身是【判断】。

**Evidence** `packages/core/session/src/session.ts:24-47`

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

**Evidence** `packages/session/session-persistence-jsonl/src/lease.ts:1-19`

```ts
/**
 * Cross-process write-ownership lock for one session's artifact directory,
 * held for the whole life of a write handle. The arbiter is the kernel: ...
 * Contention maps to `SessionAlreadyOwnedError`; the kernel releases the lock when the
 * holder's descriptor or last object handle closes, including on any process death ...
 */
```

## 1. 迁移原则

【判断】这次迁移必须是“换骨架”，不是“给旧骨架加适配器”。

六条硬规则：

1. **单一目标**：新代码只写进 `harness/`、`domain/`、`app/` 的目标位置，不往 `bookfriend/agent.py`、`bookfriend/server.py` 继续加业务。
2. **影子写**：Phase 1–2 可以旧/新双写做对照，但双写有截止日期；超过该阶段必须删除旧路径。
3. **读旧写新**：迁移期旧数据可读，新数据只写新格式；不做双向同步。
4. **UI 后切换**：先让新 runtime 通过 API 投影验证，再切前端；不要先改 UI 再补后端语义。
5. **每阶段可回滚**：feature flag + 数据备份 + 旧读路径；回滚只切读路径，不回滚已写事件。
6. **删除是交付物**：每个 Phase 都有“删除清单”；没有删除的迁移不算完成。

## 2. 分阶段迁移

### Phase 0：冻结与证据（当前）

产出：

- `docs/dsh-wiki/` 全部页面 + 证据审计。
- 当前 API/前端行为清单。
- pytest/Vitest/Playwright 基线（369/6/17）。
- 数据备份（sessions JSONL + meta JSON）。
- 模块处置表。

退出标准：

- 每个 P0 差距有 DSH 证据 + 当前证据。
- 目标架构不变量通过评审。
- 旧代码没有新增功能。

### Phase 1：新 session/projection 内核

新增：

```text
harness/session/
  events.py          # 事件类型/版本/校验
  session.py         # append-only Session
  store.py           # create/enter/announce/flush
  persistence.py     # backend interface
  persistence_jsonl.py
  repair.py          # interrupted tail closer
  fork.py            # seed/fork cut
harness/projection/
  registry.py
  cache.py
  definitions/
    session_list.py
    transcript.py
    active_turn.py
    inbox.py
```

不接 UI；先做一个只读 replay CLI：

```bash
bookfriend-harness replay <session.jsonl>
bookfriend-harness project <session.jsonl> --key transcript
```

数据迁移：

- 旧 `turn_start` / `turn` / `turn_snapshot` → 新 `turn/start` / `assistant/message` / `turn/end`。
- 旧 `turn.trace` 中的 tool 事件尽量还原成 `tool/call` / `tool/result`；无法还原的保留为 `legacy/trace` 附件事件（只读，不进入模型历史）。
- 旧 `compaction` → `compaction/summary` + surface replace。
- 旧 `SessionMeta.pending_ask` → `inbox` projection / `ask` event。
- 保持 session id 不变；turn id 不变；时间戳尽量保留。

退出标准：

- 同一份旧 JSONL 导入后，transcript projection 与旧 `turnsToMessages` 一致。
- replay 能恢复 `active_turn`、`interrupted`、`pending_ask`。
- 新日志可以 crash 后由 `openTurnClosers` 修复。
- 旧 session 不需要手工改文件。

> **V1-01 实施注记（2026-12-11）**
>
> 新的 V1 计划把 Phase 1 拆成 V1-01（session/event 内核）和 V1-10（旧数据迁移）。V1-01 已按本页 03/04 的源码事实落地：transcript 用 append-origin surface，model history 用 surface fold；未知非 `ignorable` 事件 fail-closed；repair 区分 `TOOL_NOT_STARTED` / `TOOL_OUTCOME_UNKNOWN`；JSONL 写打开负责 torn-tail 截断和 repair，只读打开不写；当前 lease 是单进程实现，跨进程 lease 后置。旧数据 parity 不在 V1-01，放在 V1-10。

> **V1-02a 实施注记（2026-12-11）**
>
> V1-02 拆成 V1-02a（LLM runtime + Responses/Chat）和 V1-02b（Messages adapter）。V1-02a 已实现 provider registry、prepared call、StreamChunk/BlockAssembler、compact stream、attempt 帧、retry/fallback/timeout/cancel、usage 归一、错误分类、Responses/Chat adapter，并扩展 Session 的 reasoning/source/usage 校验。关键差异：fallback 是显式 route plan（首内容前才切换），不是 DSH 的自动 failover；retry executor 在 02a，`llm/retry` 持久化留给 V1-04；02a 不写 Session，只产生 attempt 帧；Messages 留到 02b，02a 用 fake Messages-like adapter 验证前向兼容。测试：V1-02a 107 passed，全量后端 508 passed。

> **V1-02b 实施注记（2026-12-11）**
>
> V1-02b 新增共享的 `AnthropicMessagesAdapter`，同时服务 DeepSeek 和 MiMo 的 Messages 路由。官方端点：DeepSeek `https://api.deepseek.com/anthropic`，MiMo 当前 token-plan 为 `https://token-plan-cn.xiaomimimo.com/anthropic`；两家都支持 text/thinking/tool_use/tool_result、streaming、signature。关键差异：DeepSeek 支持 `output_config.effort`、`refusal`、忽略 tool_result `is_error`；MiMo 不发 `output_config`、有 `content_filter` / `repetition_truncation`。02b 先以 `message_start.usage` 初始化，再按字段合并 `message_delta.usage`，不累加；replay 校验 provider+model+block 类型/数量/signature，避免共享 adapter 串 signature。真实 smoke 两家均通过 text/thinking/tool_use/replay 第二轮；V1-02b 子集 69 passed + 4 skipped，全量后端 577 passed + 4 skipped；三轮独立审查完成，第三轮无阻塞项。files/images/betas/extensions、deferred tools、tool update、in-history system 均后置。

> **V1-03 实施注记（2026-12-11）**
>
> V1-03 在 `src/bookfriend/harness/tools/` 落地工具运行时：`ToolDefinition` + `ToolOutput`、扁平 `ToolRegistry`（register/include/dispose/model_schemas）、受支持 JSON Schema 子集（object/array/scalar、properties/required/additionalProperties/items/enum/const/oneOf、有限 double 数字域）、`ToolPipeline`（无损参数 snapshot/freeze、approval fail-closed、协作式 timeout drain、输出 schema/render/presentation_meta）、`execute_tool_batch`（concurrency-safe 并行、exclusive 屏障、按模型顺序提交、abort 合成结果）、card-tagged view 词汇。与 DSH 的差异：V1-03 用扁平 registry，不实现 scope/restriction/shadow/`ToolStep`、PTC、environment、MCP、sandbox、Session 写入和 post-execute waterfall；timeout 用 Python `CancelToken` + deadline，deadline 触发后先 drain 协作式 body 再返回 `TOOL_TIMEOUT`；batch 在 group 形成时 prepare，早于 DSH 的 rolling prepare；跨 include 重名 fail-closed。`ToolResult.to_message()` 和 `ToolRegistry.model_schemas()` 接 V1-02a/V1-04；当前注册业务工具数量为 0（本 V1 只做运行时）。测试：V1-03 子集 69 passed，全量后端 646 passed + 4 skipped；ruff clean；wiki 证据审计 0/0/0/0；六轮独立审查完成，第六轮完成条件已满足。

### Phase 2：Agent loop + LLM + tools

新增：

```text
harness/agent/
  agent.py           # Agent/AgentHandle/status
  registry.py
  loop.py            # turn/step
  inbox.py
harness/llm/
  adapter.py         # LlmAdapter/PreparedCall/StreamChunk
  runtime.py
  retry.py
harness/tools/
  definition.py
  registry.py
  pipeline.py
  batch.py
  presentation.py
```

迁移：

- `ResponsesClient` / `ChatClient` → `DeepSeekResponsesAdapter` / `DeepSeekChatAdapter`。
- `ResilientClient` / `FallbackClient` → `LlmRuntime` + retry policy + fallback route。
- `BookTools.execute` → 每个工具一个 `ToolDefinition`；`BOOK_TOOL_SCHEMAS` 改成 definition 的 parameter schema。
- `BookFriendAgent.run_question` 的 loop 部分 → `AgentLoop`；质量检查/引用校验 → `agent/pre-step`/`tools/post-execute`/`turn/end` 策略。
- `context.py` 的 budget/estimator → `ContextBudget`/`TokenMeter`。
- `_maybe_compact` → `CompactionEngine`（先接 manual，再接 pressure）。

影子模式：

- 同一请求写旧 JSONL + 新事件日志。
- 比较：最终 answer、citations、tool trace、usage、status。
- 差异进入 `docs/dsh-wiki/migration/shadow-diff.md`，逐项解释。

退出标准：

- 新 loop 能回答当前 17 个 E2E 场景。
- 停止/重试/引用/ask 行为一致。
- 不依赖旧 `TurnRuntime` 的 snapshot 恢复。
- 旧 `run_question` 只作为 domain fallback，不再接收新功能。

### Phase 3：API + 前端切换

新增：

```text
harness/api/
  gateway.py
  session_controller.py
  projections.py
  stream.py
web-next/src/runtime/
  sessionStore.ts
  stream.ts
  commands.ts
```

迁移：

- `GET /api/sessions/{id}` → `GET /api/sessions/{id}/projections` + snapshot。
- `POST /api/sessions/{id}/messages` → `POST /api/sessions/{id}/prompts`（返回 turn_id + accepted）；旧 endpoint 保留一个版本，内部转新命令。
- SSE → projection patch + assistant stream frames；保留 `Last-Event-ID` 语义。
- `BookPage` 本地 `messages` → `sessionStore.transcript`。
- `useTurnStream` 只保留 transport 层；session 语义进 store。
- citations/active turn/pending ask/subagents/jobs 全部读 projection。

退出标准：

- 刷新、多标签、断线、取消、重试、引用抽屉全部通过。
- 旧 `BookPage`/`useTurnStream` 删除。
- 没有 React effect 负责“从服务端 transcript 同步本地 messages”。

### Phase 4：编排能力

- Subagent activation（research 先行）：child Session、catalog、capacity、depth、completion notice、list/send/interrupt/wait。
- JobRegistry：长任务、输出 ring、完成通知、kill。
- Compaction 自动触发：pressure/overflow/model switch。
- 视需求再做 Team/Workflow/Goal/Todo。

退出标准：

- 子 Agent 不再同步阻塞父 turn。
- 父/子都能刷新恢复；服务重启显示 interrupted。
- job 可观察、可取消、可通知。
- 没有“在 server.py 里再加一个 dict”的后台任务。

### Phase 5：SaaS seams

- Principal/Tenant context。
- Storage 分区 + 迁移。
- Session owner/lease。
- Event bus/durable mailbox（如需要）。
- Quota/rate limit/audit。
- 多进程/多副本。

## 3. 模块处置表

| 当前模块 | 目标位置 | 处置 |
|---|---|---|
| `bookfriend/server.py` | `app/server.py` + `harness/api/*` | 拆薄；handler 只做 transport；业务进 controller |
| `bookfriend/agent.py` | `harness/agent/loop.py` + `domain/chat/*` | 拆：loop / policy / domain tools / citation verifier |
| `bookfriend/tools.py` | `domain/chat/tools/*` + `harness/tools` | 保留领域实现，重挂 ToolDefinition |
| `novel_harness/llm.py` | `harness/llm/adapters/*` | 拆 adapter/runtime/retry；保留协议细节 |
| `bookfriend/session.py` | `harness/session/*` | 重写为事件日志；旧格式迁移 |
| `bookfriend/sessions.py` | `harness/session/store.py` | meta 只留非派生字段 |
| `bookfriend/turns.py` | `harness/agent/runtime.py` | 只保留 transport fanout，不再承载领域状态 |
| `bookfriend/context.py` | `harness/context/*` | 保留 estimator/budget 算法，接口化 |
| `bookfriend/journal.py` | `domain/reader/journal.py` | 领域 projection/存储，不参与 turn 状态 |
| `bookfriend/book_map.py` / `knowledge*` | `domain/book/*` | 保留 |
| `bookfriend/internal_auth.py` | `harness/api/auth.py` | 保留 HMAC 作为 service auth，另加 principal |
| `web-next/src/features/chat/BookPage.tsx` | `web-next/src/features/chat/*` + runtime store | 重写状态层，组件可复用 |
| `web-next/src/features/chat/useTurnStream.ts` | `web-next/src/runtime/stream.ts` | 只做 transport |
| `web/src/*`（legacy） | 只读归档 | 迁移完成后删除或冻结 |

## 4. 旧数据迁移细节

### 4.1 旧事件映射

| 旧记录 | 新事件 | 说明 |
|---|---|---|
| `turn_start` | `turn/start` | 保留 turn_id/time；补 `source` |
| `turn_snapshot` | 不直接写事件 | 用 snapshot 生成 `assistant/attempt` 或 `legacy/snapshot` 附件；不伪造完整 assistant message |
| `turn` | `user/message` + `assistant/message` + `turn/end` | status/answer/citations/usage 映射 |
| `compaction` | `compaction/summary` + `surface replace` | 保留 before/after tokens、summary |
| `SessionMeta.pending_ask` | `ask` 事件 / inbox projection | 旧数据无法还原来源时标 `legacy` |
| `journal` | `domain/reader` projection | 不作为模型历史 |

### 4.2 不能无损迁移的部分

- 旧 `trace` 里的 mid-turn tool call 顺序可能不完整；只能保留为 `legacy/trace`，不进入模型历史。
- 旧 snapshot 是“可见草稿”，不是完整 assistant message；迁移时标 `partial: true`，不要让模型误以为那是完整回复。
- 旧 `turn` 的 `answer` 已经过质量重写，无法还原原始 stream；保留为 final message 即可。
- 旧 `SessionMeta.message_count`/`answered_count` 可能与 turns 不一致；以事件投影为准，meta 只做兼容读。

### 4.3 迁移校验

- 每条旧 turn 至少生成一个 `turn/start` + `turn/end`。
- 每条非空 answer 生成一个 `assistant/message`。
- citations 投影数量与旧 `turn.citations` 一致。
- title/session list 与旧 `SessionManager.list()` 一致。
- 旧 session 的 `turn_id` 全部可查。

## 5. SaaS 演进

### 5.1 身份边界

【判断】当前 `InternalAuthMiddleware` 是服务间 HMAC，不是用户身份。SaaS 需要：

```text
Request
  -> AuthN (session/token/OAuth)
  -> Principal { user_id, tenant_id, roles }
  -> Authorization (session/book/tool)
  -> SessionController
```

目标接口：

```python
@dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    roles: frozenset[str]
```

所有 session/book/job 查询必须带 principal；禁止从 URL 猜 tenant。

### 5.2 存储边界

当前：`data/books/<book>/sessions/<id>.jsonl` + `<id>.json`。

目标：

```text
SessionPersistence
  create(header, seed)
  open(session_id, mode)
  stat/list/export
  flush(session)
```

实现：

- `JsonlPersistence`（本地/单机）
- `SqlitePersistence`（单机/小规模）
- 后期 `RemotePersistence`（SaaS）

按 tenant 分区：`tenant_id` 进 session header，不进事件 payload；路径/DB key 带 tenant。

### 5.3 Session owner / lease

当前：进程内 `_active_sessions` + `_send_lock`。

目标：

```python
class SessionLease:
    acquire(session_id, owner_id, ttl) -> Lease
    renew(lease)
    release(lease)
```

单进程实现用 `threading.Lock`；多进程用 DB lease/Redis lease。核心语义不变：**同一 session 同时只有一个 writer/turn owner**。

### 5.4 事件分发

当前：SSE 直接读 `TurnRuntime`。

目标：

```text
SessionEvent log -> ProjectionRegistry -> ProjectionChange feed -> SSE/WS
                                      -> Job/Subagent notices
```

单进程用 in-memory feed；多进程用 durable bus/outbox。客户端只消费 projection patch，不直接依赖进程内对象。

### 5.5 配额与审计

- Token quota：按 tenant/user/session 统计 usage。
- Concurrency quota：active turns / active subagents / jobs。
- Storage quota：books/sessions/attachments。
- Audit：who/when/session/turn/tool/citation。
- 这些是 projection/事件消费者，不是散落在 handler 里的 if。

### 5.6 多进程边界

【判断】多进程不是“把 uvicorn workers 调大”，而是：

- session owner 必须跨进程互斥；
- turn worker 必须能被任意进程 claim；
- cancel 必须能路由到持有 turn 的进程；
- completion notice 必须有 durable mailbox；
- projection cache 必须可失效/重建；
- SSE fanout 必须跨进程。

当前实现不做，但接口要允许替换：

```text
SessionStore -> SessionPersistence + Lease
TurnRuntime -> AgentRuntimeRegistry
SSE -> ProjectionFeed
Jobs -> JobRegistry
Subagents -> ActivationRegistry
```

## 6. 风险与回滚

| 风险 | 缓解 |
|---|---|
| 新旧双写导致数据不一致 | 双写只用于对照；新格式为唯一写源；差异表逐项关闭 |
| 迁移旧 turn 丢失 tool 细节 | 标 `legacy/trace`，不伪造；只保证 transcript/citations |
| 前端切换导致行为回退 | 保留旧读路径一个版本；Playwright 双跑 |
| 性能下降 | 事件日志/投影增加 I/O；用 batch append、projection cache、SSE patch |
| 开发周期长 | 按 Phase 交付；每阶段可独立验收；不一次性切换 |
| SaaS 过度设计 | 只留接口，不实现分布式；单进程 backend 先跑通 |

## 7. 删除清单（最终交付必须为零）

- `bookfriend/server.py` 中的业务编排（保留 thin app adapter）
- `bookfriend/agent.py` 的 `run_question` 单体（保留 domain policy 函数）
- `bookfriend/tools.py` 的 `BookTools.execute` if/else
- `bookfriend/session.py` 的 turn-level `SessionStore`
- `bookfriend/turns.py` 的领域状态职责
- `web-next/BookPage` 的本地 transcript 状态
- `useTurnStream` 的 session 语义
- `web/` legacy（或明确归档，不参与构建）
- 旧 `_jobs` dict / `_active_sessions` 全局（换成 registry/lease）

## 8. 验收顺序

1. 单测：event append/validation/replay/repair/projection。
2. 集成：同一请求旧/新 runtime 影子对比。
3. API：projection snapshot/patch、SSE resume、cancel。
4. 浏览器：刷新、多标签、停止、重试、引用、ask、子 Agent。
5. 崩溃：kill server，重启，interrupted + retry/resume。
6. 性能：首 token、长会话、投影延迟、日志大小。
7. SaaS dry-run：tenant 分区/lease 模拟，不实际多进程。

## 9. 结论

【判断】迁移的关键不是“先写哪个功能”，而是**先停止在旧结构上叠功能**。Phase 1 一旦建立新 session/projection，后续每个能力都应该变成“事件 + projection + tool/policy”，而不是“改 server.py + 改 BookPage + 改 types”。

只要遵守这条，迁移期可以长，但不会再产生第二座屎山。
