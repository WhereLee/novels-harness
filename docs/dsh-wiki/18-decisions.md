# 18 · 架构决策记录（ADR）

> 这些决策是本次调研的结论，不是 DSH 的原文。每条决策都引用 DSH 源码作为“为什么这个方向可行”，并说明我们的取舍。
> 决策一旦接受，后续实现不应绕过；如果必须偏离，另开 ADR。

## ADR-001：对齐 DSH 的语义，不复制 Cordis 平台

**状态**：提议  
**日期**：2026-12-11

### 背景

DSH 用 Cordis 把模型适配器、工具、session、agent loop 都做成可替换插件；profile/bundle/patch 在 boot 时组合。这个设计解决多产品、多宿主、多团队和热替换。

### 决策

我们采用 DSH 的**语义和 seam 边界**：

- session、agent loop、tools、context、compaction、projection、subagent、jobs 都有明确接口和 owner；
- 新能力通过接口/registry 挂载，而不是改 handler；
- 允许以后替换 backend。

但**不实现**完整 Cordis：

- 不做插件树、动态加载、HMR、profile/bundle/patch 配置系统；
- 不做 service container 的隐式依赖解析；
- 用 Python Protocol/registry + 显式构造函数注入。

### 依据

【DSH 事实】Cordis 的核心是“plugins contribute services, typed events, and reversible effects to a shared context”；profile/bundle/patch 是组合层。

**Evidence** `vendor/cordis/src/context.ts:35-42`

```ts
/**
 * Root and child dependency containers for Cordis plugins.
 *
 * A context is a proxy: normal property reads go through the service resolver,
 * while `extend()`, `isolate()`, and `intercept()` create scoped child
 * contexts without mutating their parent.
 */
export class Context {
```

【判断】我们的产品是一个书友应用，不是多产品宿主。完整 Cordis 会增加配置/生命周期/热重载的复杂度，而不是解决当前主要问题。我们保留“可替换 seam”，去掉“平台壳”。

### 后果

- 正面：模块边界清楚，调试简单，迁移可控。
- 负面：未来如果要支持多产品/插件市场，需要另做 composition 层；本阶段接受。
- 约束：不允许用全局单例冒充 seam；每个核心能力必须有接口和 owner。

## ADR-002：Session 事件日志是唯一事实来源

**状态**：提议  
**日期**：2026-12-11

### 背景

当前状态分散在 `SessionMeta` JSON、会话 JSONL、`TurnRuntime`、React state；turn 级日志无法 replay/fork/projection。

### 决策

- 每个 Session 一个 append-only typed event log。
- 模型历史由 `deriveMessages()` 从 surface 派生，不另存一份 messages。
- 所有 UI 状态是 projection；`SessionMeta` 只保留非重放性存储元数据。
- 事件写入先校验、再 append；持久化在副作用前 flush。

### 依据

【DSH 事实】Session 是 append-only log；`deriveMessages()` 是唯一历史派生路径；`Session.append` 在写入前验证。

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
  ...
}
```

**Evidence** `packages/core/session/src/session.ts:205-223`

```ts
deriveMessages(): Message[]
```

【判断】没有事件日志，子 Agent/job/compaction/fork 都只能继续加临时字段；这是当前“屎山”的根因。

### 后果

- 需要一次性迁移旧 JSONL。
- 需要 projection 层；前端不能再直接拿 `turns` 数组。
- 需要事件版本/兼容策略。
- 收益：replay、fork、resume、审计、增量 UI、子 Agent/Job 都有了共同基础。

## ADR-003：核心 harness 重做，不做长期双轨

**状态**：提议  
**日期**：2026-12-11

### 背景

当前 `bookfriend/agent.py` / `server.py` 是单体；如果只加接口/适配器，旧逻辑会继续膨胀。

### 决策

- 新核心写进 `harness/`，旧模块按 Phase 迁移。
- 迁移期允许影子写/旧读，但有明确截止日期。
- 每个 Phase 有删除清单；旧代码不能作为“永久兼容层”保留。
- 领域逻辑（book map、检索、引用校验、阅读档案）保留，但重新挂到新接口。

### 依据

【DSH 事实】DSH 的 core 是“可替换的 spine”，不是 application monolith；loop 是 `agent-loop` 的一个实现，消费者依赖 `agent` 而不是 concrete loop。

**Evidence** `packages/core/agent/src/index.ts:199-205`

```ts
export interface AgentFactory {
  /**
   * The agent-creation factory the loop implementation provides to the registry
   * via {@link AgentRegistry.setFactory}. Kept on the `dsh-agent` interface so
   * consumers (e.g. the ACP bridge) program against `ctx.agents` without
   * depending on the concrete `dsh-agent-loop` package.
   */
```

【判断】我们要的是 DSH 的分层，不是 DSH 的代码。继续在旧单体上加 adapter 会得到“两层单体”。

### 后果

- 短期开发量更大。
- 需要严格迁移计划和测试。
- 长期维护成本显著下降。

## ADR-004：前端从 projection 派生，不再复制 transcript

**状态**：提议  
**日期**：2026-12-11

### 背景

当前 `BookPage` 把服务端 turns 复制到 `messages`，再用 effect/ref 处理 active turn、stop、retry、citations。用户看到的行为问题（刷新、重复消息、计时、状态）很多来自这里。

### 决策

- 前端建立 session-keyed runtime store。
- `transcript`、`activeTurn`、`citations`、`inbox`、`subagents`、`jobs` 都从 projection 快照/增量更新。
- `useTurnStream` 只做 transport：解析、cursor、重连；不做 session 语义。
- 乐观消息用 `client_message_id`，服务端 `user/message` 到达后替换。
- 多标签/刷新通过 projection + cursor，不靠本地 ref。

### 依据

【DSH 事实】ProjectionDefinition 是纯 fold；client 读 wire view；projection 有 change feed。

**Evidence** `packages/session/session-projection/src/index.ts:76-117`

```ts
export interface ProjectionDefinition<K extends string, S> {
  readonly key: K
  readonly stateSchema: ZodType<S>
  init(header, inheritedEventCount): NoInfer<S>
  apply(state, event): NoInfer<S>
  wire?: ...
  readonly stateVersion: number
}
```

【判断】React 本地 state 不能作为第二事实源；否则每加一个状态就要在 server/type/component/hook 四处同步，正是补丁式架构。

### 后果

- 前端重写量较大，组件可复用但状态层要换。
- 需要 projection API/stream 协议。
- 需要 E2E 重写，不以旧行为为不可变约束。

## ADR-005：当前单进程，但按 SaaS 长期形态留 seam

**状态**：提议  
**日期**：2026-12-11

### 背景

当前项目是本地单机；后期是 SaaS。多进程/多租户如果现在实现，会拖慢核心对齐；如果完全不设计，后期会重写。

### 决策

- 当前实现：单进程、本地优先。
- 目标接口：SessionPersistence、SessionLease、SessionController、ProjectionFeed、JobRegistry、ActivationRegistry。
- 当前 backend：JSONL/SQLite + 进程内 registry + `threading.Lock`。
- 后期 backend：远端 persistence、DB/Redis lease、durable mailbox、跨进程 event bus。
- 所有 session/book/job 查询从 `Principal { user_id, tenant_id, roles }` 取归属；当前可以用固定本地 principal。

### 依据

【DSH 事实】DSH 的 persistence 已经有 cross-process write lease；但 subagent/job runtime 仍是 process-local。

**Evidence** `packages/session/session-persistence-jsonl/src/lease.ts:1-28`

```ts
/**
 * Cross-process write-ownership lock for one session's artifact directory,
 * held for the whole life of a write handle. The arbiter is the kernel: ...
 */
```

**Evidence** `packages/jobs/jobs/src/index.ts:89-97`

```ts
export abstract class JobRegistry extends Service {
  constructor(ctx: Context) {
    if (new.target === JobRegistry) {
      throw new Error('@deepseek-ai/dsh-jobs is the abstract job registry seam; load an implementation such as @deepseek-ai/dsh-jobs-local instead')
    }
    super(ctx, 'jobs')
```

【判断】DSH 也没有把“跨进程 agent runtime”做完；我们不必现在做。但 session owner/lease 的语义要在 Phase 1 就进接口。

### 后果

- 当前不能水平扩展；接受。
- 需要持续审计“有没有把状态塞回全局 dict”。
- 后期 SaaS 迁移主要是换 backend/adapter，不是重写业务。

## ADR-006：子 Agent 是 activation，不是同步函数调用

**状态**：提议  
**日期**：2026-12-11

### 背景

当前 `_run_research()` 同步创建临时 Agent，父 turn 阻塞，子 Agent 无 Session/ID/生命周期。

### 决策

- 子 Agent = durable child Session + activation。
- 委派工具立即返回 child name/id；完成通过 completion notice 回到父 inbox。
- 有 capacity/depth/cancel/resume/list/send/interrupt/wait。
- research 是第一个 child 类型，不是唯一类型。
- 不做 Team/Workflow 直到核心 activation 稳定。

### 依据

【DSH 事实】SubagentActivation 有 childId/name/result/dispose；manager 有 capacity/depth/cold resume/catalog；工具立即返回 name。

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

【判断】同步 research 无法支持刷新/恢复/停止/多标签；也不符合“完整生命周期”的标准。

### 后果

- 需要 child Session、activation registry、completion notice、inbox。
- 父 turn 不再被子 Agent 阻塞；UI 需要子 Agent 面板。
- 比同步调用复杂，但这是多 Agent 的正确地基。

## ADR-007：本阶段不做长文本能力

**状态**：提议  
**日期**：2026-12-11

### 背景

长文本小说是产品核心，但当前 harness 还没有干净的地基；在旧结构上做长文本会把检索/记忆/压缩/引用耦合进单体。

### 决策

- 本阶段只做 harness 对齐。
- 长文本能力的设计边界在目标架构中预留：domain/book、domain/reader、token meter、compaction、citation projection。
- 不实现新的长文本检索/记忆/多书/超长上下文优化。

### 依据

【判断】这是产品排序，不是 DSH 事实；DSH 没有小说领域。引用 DSH 只用于说明“context/compaction/retrieval 需要独立层”，例如：

**Evidence** `packages/compaction/compaction/src/index.ts:110-140`

```ts
export abstract class CompactionEngine extends Service {
  abstract compactIfNeeded(...): Promise<CompactionResult | null>
  ...
}
```

### 后果

- 短期长文本体验不提升；接受。
- 需要抵抗“顺手加一个检索优化”的诱惑；所有长文本需求进入 backlog，等 harness 稳定后再做。

## ADR-008：迁移以删除为完成标准

**状态**：提议  
**日期**：2026-12-11

### 背景

过去每次“兼容/过渡”都可能变成永久双轨；代码库逐渐变成补丁堆。

### 决策

- 每个 Phase 有明确的旧代码删除清单。
- 双写/旧读只在迁移窗口存在；窗口结束必须删。
- 旧 API 最多保留一个版本，且内部转新命令。
- 完成标准不是“新功能可用”，而是“旧路径已删除、测试覆盖新路径”。

### 依据

【判断】这是工程决策，不是 DSH 事实。DSH 的包边界/生命周期说明“可替换”需要真正的 owner 和 disposer，而不是永久兼容层。

**Evidence** `packages/core/agent/src/index.ts:182-197`

```ts
/**
 * An owned agent plus its disposer ... The disposer is a CAPABILITY ...
 * `dispose()` stops the loop, awaits its exit, unregisters the agent, removes
 * its session from the store, and finally unwinds its scoped world.
 */
export interface AgentHandle {
  agent: Agent
  dispose(): Promise<void>
}
```

### 后果

- 迁移期需要更多测试和协调。
- 代码库不会长期保留两套 runtime。
- 每次 Phase 评审必须看删除清单，而不是只看新增功能。

## 决策之间的关系

```text
ADR-001（语义不照搬平台）
  ├─ ADR-002（session 事件日志）
  │    ├─ ADR-004（projection 前端）
  │    └─ ADR-006（subagent activation）
  ├─ ADR-003（核心重做）
  │    └─ ADR-008（删除为完成）
  └─ ADR-005（单进程 + SaaS seam）
       └─ ADR-007（长文本后置）
```

## 待确认

1. ADR-001 的“不做 Cordis”是否接受？如果未来要做插件市场，需要重新评估。
2. ADR-005 的 tenant 字段是否现在就进 session header？建议进，但当前固定 `local`。
3. ADR-007 的长文本 backlog 是否单独建文档？建议在 harness 稳定后另开 `docs/long-text/`。
