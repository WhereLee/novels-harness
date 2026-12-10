# 09 · 子代理（subagents）

> 研究对象：DSH `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`（`0.2.3-alpha.4`）。本页只讨论子代理能力层：`ctx.subagents` 服务契约、激活管理器、内置本地后端、控制面工具，以及这些组件对 Session / Agent / Tool 原语的依赖。

## 1. 定位：一个带 provider registry 的委派服务

`@deepseek-ai/dsh-subagent` 本身是 Service Definition，而不是某一种执行后端。它维护按名字索引的 `SubagentProvider` 表，并把每次委派交给统一的 activation manager；模型侧工具、in-process 后端、out-of-process 后端都是独立包。

**Evidence** `packages/subagent/subagent/src/index.ts:1-19`
```ts
/**
 * Service Definition for the subagent capability seam (`ctx.subagents`): a named-provider registry plus a
 * capability-validating asynchronous start API. Providers establish a
 * child before returning its run, so fulfillment is the single publication and
 * ownership-transfer boundary.
 *
 * Multiple providers coexist: each registers under a unique name and callers
 * select one by name.
 *
 * This package owns the Service Definition role of the capability seam. Service Providers
 * (`@deepseek-ai/dsh-subagent-spawn-in-process`, `-fork`, `-acp`) and the model-facing
 * consumer (`@deepseek-ai/dsh-tool-subagent`) are separate packages.
 *
 * `startActivation` establishes every child under the activation manager, which
 * owns execution, result delivery, and resource release. Local providers seed
 * resumable Agents; external providers return a single execution handle.
 * `sendMessage` steers between local Agents in one subagent tree without exposing
 * whether a child is resident. Discovery combines real child Sessions with
 * parent-owned records for external executions.
```

**Interpretation**：这里的"服务"只负责生命周期与注册表，不负责具体传输；`spawn`、`fork`、ACP、Codex、Claude Code、DSH SDK 都是可替换 provider。这也解释了为什么子代理的"本地/外部"差异不是服务层分支，而是 provider 是否实现 `prepareContinuable`。

## 2. 激活：身份、状态与容量槽

### 2.1 激活收据与 durable child 身份

`startActivation` 返回的 `SubagentActivation` 是一个"精确激活"的收据：`childId` 是 durable Session id，`name` 是模型可见名，`result` 在 teardown 与通知之后才 settle，`dispose()` 只停止这一次激活，不会作用到之后的 resume。

**Evidence** `packages/subagent/subagent/src/types.ts:56-74`
```ts
/** A managed execution; disposal addresses this exact activation, never a later resume. */
export interface SubagentActivation {
  /** Stable identity of the child. */
  readonly childId: SessionId
  /**
   * Model-facing name: slash-separated names from the root when every creator
   * below the root is named, otherwise the child Session id.
   */
  readonly name: string
  /** Accepted inbox message, when the backend has a local inbox. */
  readonly messageId?: MessageId
  /**
   * Execution result after teardown settles and notifications are sent; capture failures reject.
   * Teardown failures are reported by dispose() without replacing a captured result.
   */
  readonly result: Promise<SubagentResult>
  /** Stop and release only this activation; rejects on teardown failure. */
  dispose(): Promise<void>
}
```

### 2.2 一次 residency epoch 的内部状态

manager 内部用 `ActivationBase` 记录一个"驻留纪元"：`runId` 标识一次 start/end 生命周期对（冷恢复会换新 `runId`），`provider` 保留创建时的后端名，`root` 是共享容量池的 live tree root，`ancestors` 是已核验的创建祖先链，`path` 是名字路径，`accepted` 决定是否欠父代理一个结算通知，`maintenance` 表示只为记录 durable 状态而恢复、不占容量也不发事件。

**Evidence** `packages/subagent/subagent/src/activation.ts:47-63`
```ts
interface ActivationBase {
  /** Return this epoch's slot after its handle has finished disposal. */
  readonly releaseSlot: () => void
  /** The durable child this Activation is an epoch of. */
  readonly childId: SessionId
  /** Unique identity shared by this residency epoch's start/end event pair. */
  readonly runId: SubagentRunId
  /** Provider recorded at creation, retained across cold resumes. */
  readonly provider: string
  /** Exact live subagent tree root owning this instance and its shared capacity. */
  readonly root: Agent
  /** Verified creation ancestors, from subagent tree root to direct creator. */
  readonly ancestors: readonly SessionId[]
  /** Slash-separated names from the root; undefined when this child or a creator below the root has no name. */
  readonly path: string | undefined
  readonly delivery: 'parent' | 'caller'
  readonly result: PromiseWithResolvers<SubagentResult>
```

`accepted` 与 `maintenance` 也属于这个 base：前者决定 teardown 是否欠父代理一个结算通知，后者表示这是一次只记录 durable 状态、不占槽、不发事件、不接受输入的恢复。

**Evidence** `packages/subagent/subagent/src/activation.ts:64-77`
```ts
  /** Published synchronously before teardown; subsequent callers share this transaction. */
  closing: Promise<void> | undefined
  /**
   * Whether local input was accepted or external startup completed, including
   * any required catalog publication. Until then, teardown owes the parent no
   * settlement notice, even if this epoch's start event was already published.
   */
  accepted: boolean
  /**
   * Whether this local epoch was restored only to record durable child state.
   * It holds no capacity slot, publishes no lifecycle events, admits no input,
   * and closes before its child lock is released.
   */
  readonly maintenance: boolean
```

### 2.3 容量：每棵树共享、开始即占槽

容量池按"精确 root Agent"共享，`starting`、`resident`、`stopping` 的子代理都占槽，root 自身不占。`reserve()` 在容量满时同步抛 `ACTIVATION_LIMIT_REACHED`，释放函数是幂等的，因此"已 reserve 但尚未 publish"的失败回滚也能安全归还。

**Evidence** `packages/subagent/subagent/src/activation.ts:24-40`
```ts
  /**
   * Reserve before reconstruction; release also tolerates unpublished rollback.
   * @param capacity - the maximum simultaneous activations in this pool.
   * @returns an idempotent slot release.
   */
  reserve(capacity: number): () => void {
    if (this.slots.size >= capacity) {
      throw new SubagentError(
        `subagent limit reached (active child limit: ${capacity}); wait for an existing child to finish `
        + 'or complete this work with the current agents',
        'ACTIVATION_LIMIT_REACHED',
      )
    }
    const slot = Symbol()
    this.slots.add(slot)
    return () => { this.slots.delete(slot) }
  }
```

`SubagentCapacity` 明确说明 `running` 可能超过 `limit`：限额调低后，已经在跑的子代理不会被强行杀掉，只会拒绝新启动。

**Evidence** `packages/subagent/subagent/src/types.ts:16-22`
```ts
/** Current concurrency capacity of one subagent tree; observing it reserves no slots. */
export interface SubagentCapacity {
  /** Occupied slots, including starting, resident, and stopping children; excludes the root. */
  readonly running: number
  /** Configured maximum; running may exceed it after the limit is lowered. */
  readonly limit: number
}
```

`materialize()` 是唯一真正 reserve 的位置；`maintenance` 恢复走空释放函数，不参与执行容量竞争。

**Evidence** `packages/subagent/subagent/src/manager.ts:894-900`
```ts
  private materialize(inputs: MaterializeInputs): Promise<Activation> {
    this.assertAdmitting(inputs.root)
    inputs.signal.throwIfAborted()
    // Maintenance runs no work, so it does not compete for execution capacity.
    const releaseSlot = inputs.kind === 'local' && inputs.maintenance === true
      ? () => {}
      : this.rootPool(inputs.root).reserve(this.maxActiveSubagents())
```

默认值来自服务配置：`maxActiveSubagents = 8`，`maxDepth = 1`。

**Evidence** `packages/subagent/subagent/src/index.ts:197-203`
```ts
/** Named provider registry with managed activations, durable discovery, and local child messaging. */
export class SubagentRuntime extends TypertRemoteService {
  static Config = z.object({
    maxDepth: z.number().step(1).min(0).max(Number.MAX_SAFE_INTEGER).default(1).volatile(),
    maxActiveSubagents: z.number().step(1).min(1).max(Number.MAX_SAFE_INTEGER).default(8).volatile(),
  })
  static inject = ['workingDirectory', 'sessionProjections']
```

### 2.4 深度：持久化 header 是单调下限

委派深度不是单纯的运行时参数。`delegationDepthOf()` 取 `session.header.delegationDepth` 与 `AgentOptions.subagentDepth` 的最大值，注释明确说明原因：恢复的子代理会带着全新的 options，如果从 0 重新计数，它就能伪装成顶层代理继续委派。

**Evidence** `packages/subagent/subagent/src/depth.ts:29-37`
```ts
export function delegationDepthOf(agent: Agent): number {
  const runtime = agent.options.subagentDepth
  if (runtime !== undefined && (!Number.isSafeInteger(runtime) || runtime < 0 || Object.is(runtime, -0))) {
    throw new SubagentError('agent subagentDepth must be a non-negative safe integer', 'INVALID_DEPTH')
  }
  // The header value was validated at the session boundary (creation and
  // persistence load both construct through the store).
  return Math.max(agent.session.header.delegationDepth ?? 0, runtime ?? 0)
}
```

`maxDepth` 是绝对上限：子深度 = 父深度 + 1，超过上限抛 `SubagentDepthError`（code `DEPTH_EXCEEDED`）。

**Evidence** `packages/subagent/subagent/src/child-agent.ts:49-58`
```ts
export function resolveChildDepth(parent: Agent, maxDepth: number | undefined): number {
  const childDepth = delegationDepthOf(parent) + 1
  if (!Number.isSafeInteger(childDepth)) {
    throw new SubagentError('subagent child depth exceeds the safe-integer range', 'INVALID_DEPTH')
  }
  if (maxDepth !== undefined && childDepth > maxDepth) {
    throw new SubagentDepthError(childDepth, maxDepth)
  }
  return childDepth
}
```

## 3. `startActivation`：统一调度入口

服务层的 `startActivation` 先做四类同步校验：provider 存在；保留 `childId` 必须搭配本地后端；`maxDepth` 合法；请求的能力集合被 provider 支持。然后校验 parent 是 registry 中"同一个 live Agent"实例，最后按 `prepareContinuable` 是否存在选择本地或外部路径。

**Evidence** `packages/subagent/subagent/src/index.ts:276-294`
```ts
  async startActivation(spec: SubagentActivationSpec): Promise<SubagentActivation> {
    const provider = this.expectProvider(spec.provider)
    if (spec.childId !== undefined && provider.prepareContinuable === undefined) {
      throw new SubagentError('reserved child ids require a local backend', 'UNSUPPORTED_CAPABILITY')
    }
    assertSubagentMaxDepth(spec.maxDepth)
    this.assertCapabilities(provider, spec)
    const manager = this.requireManager()
    if (this.ctx.get('agents')?.get(spec.parent.id) !== spec.parent) {
      throw new SubagentError('subagent creation requires the exact live parent agent', 'UNAUTHORIZED')
    }
    if (spec.outputSchema !== undefined) assertObjectJsonSchema(spec.outputSchema)
    const prepare = provider.prepareContinuable?.bind(provider)
    if (prepare !== undefined) {
      return manager.startLocal(spec, (request) => {
        this.assertProviderCurrent(provider)
        return prepare(request)
      })
    }
```

外部路径则调用 provider 的 `start`；两条路径都在真正 dispatch 前重新检查 provider 未被 HMR 替换（`PROVIDER_CHANGED`）。

**Evidence** `packages/subagent/subagent/src/index.ts:295-301`
```ts
    // oxlint-disable-next-line typescript/no-non-null-assertion -- registerProvider requires start when prepareContinuable is absent.
    const start = provider.start!.bind(provider)
    return manager.startExternal(spec, (request) => {
      this.assertProviderCurrent(provider)
      return start(request)
    })
  }
```

本地启动的关键顺序是：先在锁外同步预留 sibling name，再在 per-child lock 内做重复 id 检查与 `materialize`，最后把初始 prompt 送入 inbox 并在成功后提交父 Session 的 catalog 记录。锁保证同一 durable child 的 delivery、release、disposal 串行。

**Evidence** `packages/subagent/subagent/src/manager.ts:388-400`
```ts
      const messageId = await this.locks.run(childId, async () => {
        signal.throwIfAborted()
        this.assertAdmitting(parent)
        this.assertChildIdAvailable(childId)
        if (spec.childId !== undefined) {
          const persisted = await persistence?.stat(childId, { signal: signal })
          signal.throwIfAborted()
          this.assertAdmitting(parent)
          this.assertChildIdAvailable(childId)
          if (persisted !== undefined) {
            throw new SubagentError(`subagent "${childId}" already exists`, 'DUPLICATE_CHILD')
          }
        }
```

**Evidence** `packages/subagent/subagent/src/manager.ts:424-438`
```ts
        const child = requireLocalActivation(activation).handle.agent
        const childHeader = child.session.header
        const task = createAgentMessage(parent, agentAddress(this.pathOf(parent, ancestry.root), parent.id), spec.prompt)
        return await this.submitMaterialized(
          activation,
          spec.delivery !== 'caller'
            ? withResultDeliveryGuidance([...task.content])
            : [...task.content],
          { source: task.source, signal, delivery: 'queue', authorize: () => { this.assertAdmitting(parent) } },
          ancestry.root,
          () => {
            this.assertAdmitting(parent)
            establishCatalogChild(parent.session, childHeader, descriptor, reservation.name)
          },
        )
```

`delivery: 'parent'` 与 `'caller'` 的差别是结果投递策略：`parent` 会把结算通知送到 durable 父代理，`caller` 只让调用方通过 `result` 取结果；无论哪种，本地子代理都会进入父 catalog。

**Evidence** `packages/subagent/subagent/src/types.ts:40-53`
```ts
  /** Short task label retained in cataloged child membership. */
  readonly label: string
  /**
   * Requested name, unique among the parent's children: 1–32 lower-case
   * letters, digits, or hyphens starting with a letter, other than `lead`.
   * Omission selects the first free `agent-N`.
   */
  readonly name?: string
  /** Optional reserved identity for a local child; external backends allocate their own ids. */
  readonly childId?: SessionId
  /** Cancellation before publication; callers own later cancellation through dispose. */
  readonly signal: AbortSignal
  /** Parent delivery notifies the model; caller delivery only returns the result. Local children always enter the parent catalog. */
  readonly delivery: 'parent' | 'caller'
```

## 4. 本地 vs 外部后端

### 4.1 本地后端只贡献"是否 seed"

continuable provider 的协议被刻意收窄成"数据贡献"：`prepareContinuable` 只返回 `ContinuableCreateSpec`（可选 `seed`），不返回 Agent、handle、prompt 投递、result、dispose 或 resume 操作。生命周期全部由 continuation manager 拥有。

**Evidence** `packages/subagent/subagent/src/types.ts:228-242`
```ts
/**
 * A provider's detached contribution to one continuable child's creation. This
 * is DATA, never a capability: it carries no Agent, `AgentHandle`, prompt
 * delivery, result, disposal, or resume operation, because the continuation
 * manager owns the child's whole lifecycle after preparation.
 */
export interface ContinuableCreateSpec {
  /**
   * Unmodified completed-turn prefix of the parent's log, contiguous from seq
   * 0 with lossless JSON and balanced steps and turns; absent for a fresh child.
   * The manager uses its length as the fork cut and stores the prefix as
   * supplied, so a transformed prefix would diverge from the parent history.
   */
  readonly seed?: readonly SessionEvent[]
}
```

`spawn` 是"全新上下文"后端：不继承父对话，capabilities 全开（包括 `agentPreset`、`outputSchema`、`depthLimit`），`prepareContinuable` 返回空对象。

**Evidence** `packages/subagent/subagent-spawn-in-process/src/index.ts:38-55`
```ts
class SpawnInProcessProvider implements SubagentProvider {
  readonly capabilities: SubagentCapabilities = {
    agentOptions: true,
    agentPreset: true,
    outputSchema: true,
    depthLimit: true,
  }
  // Context contract: a spawned child starts fresh — it never sees the parent conversation.
  readonly inheritsParentContext = false

  constructor(readonly name: string) {}

  prepareContinuable(): Promise<ContinuableCreateSpec> {
    // A spawned child starts fresh, so it contributes no seed; the continuation
    // manager owns every later operation on it.
    return Promise.resolve({})
  }
}
```

`fork` 则把父 Session 日志中"最后一个完整 turn/end 为止"的前缀作为 seed，且只在创建时捕获一次；冷恢复重放 child 自己的 durable transcript，不会重新 fork 父代理更新的历史。它不支持独立的 `agentPreset`（必须继承父组合）。

**Evidence** `packages/subagent/subagent-fork-in-process/src/index.ts:59-78`
```ts
class ForkInProcessProvider implements SubagentProvider {
  readonly capabilities: SubagentCapabilities = {
    agentOptions: true,
    agentPreset: false,
    outputSchema: true,
    depthLimit: true,
  }
  // Context contract: a forked child IS seeded with the parent's completed-turn prefix.
  readonly inheritsParentContext = true

  constructor(readonly name: string) {}

  async prepareContinuable(request: ContinuableCreateRequest): Promise<ContinuableCreateSpec> {
    // The fork prefix is captured ONCE, at creation: it becomes part of the
    // child's own durable transcript, so a later cold resume replays that
    // prefix instead of re-forking the parent's newer history.
    const seed = await completedTurnPrefix(request.parent)
    return seed.length > 0 ? { seed } : {}
  }
}
```

省略 `agentPreset` 时，child 组合从父 `ctx` 复制；只有显式选择才 mount 独立 preset。因此 fork 的"继承父组合"不是口头约定，而是 `applyChildComposition` 的分支行为。

**Evidence** `packages/subagent/subagent/src/child-agent.ts:185-201`
```ts
export function applyChildComposition(
  childCtx: Context,
  parent: Agent | undefined,
  composition: ChildComposition,
): void | Promise<void> {
  if (composition.agentPreset !== undefined) {
    const presets = childCtx.get('agentPresets')
    if (presets === undefined) {
      throw new SubagentError('selecting a child agent preset requires the agent-presets service', 'PRESET_UNAVAILABLE')
    }
    return presets.mount(childCtx, composition.agentPreset).then(() => {
      applyChildOverrides(childCtx, composition)
    })
  }
  if (parent !== undefined) childCtx.get('agentPresets')?.composeFrom(childCtx, parent.ctx)
  applyChildOverrides(childCtx, composition)
}
```

### 4.2 外部后端的契约

out-of-process 后端统一声明"零启动能力"：跨进程子代理无法兑现父端强制的 `agentOptions` / `agentPreset` / `outputSchema` / `maxDepth`，服务因此在 `start` 前直接拒绝，而不是接受后忽略。

**Evidence** `packages/subagent/subagent/src/out-of-process.ts:51-62`
```ts
/**
 * The capability advertisement of an out-of-process backend: NONE. A child in
 * another process cannot honor parent-enforced start features
 * (`agentOptions`/`agentPreset`/`outputSchema`/`maxDepth`), so the service rejects a
 * request needing any of them before `start` runs — never accepted-then-ignored.
 */
export const NO_START_CAPABILITIES: SubagentCapabilities = Object.freeze({
  agentOptions: false,
  agentPreset: false,
  outputSchema: false,
  depthLimit: false,
})
```

外部 run 的 `result` 对"子代理层面的失败"不 reject：模型/传输失败以 `stopReason: 'error'` 解析；只有 seam 无法表达的基础设施故障才 reject。

**Evidence** `packages/subagent/subagent/src/types.ts:305-321`
```ts
export interface SubagentRun {
  /** Provider-minted id, unique across all parents, providers, and local Sessions in this runtime. */
  readonly id: SessionId
  /**
   * Resolves with the child's terminal {@link SubagentResult} when the run
   * settles. Does NOT reject on a child-level failure — a model/transport
   * failure resolves with `stopReason: 'error'` so the consumer maps it to an
   * `isError` tool result. Rejects on an infrastructure fault the seam cannot
   * represent as a stop reason.
   */
  readonly result: Promise<SubagentResult>
  /**
   * Cancel remaining work, reach child quiescence, and release resources.
   * Idempotent.
   */
  dispose(): Promise<void>
}
```

外部子代理不会出现在可续聊的 catalog 中（只有 parent-delivered 的外部 run 才会记录 `mode: 'external'` 的叶子条目）；caller-delivered 外部 run 连名字都不允许，因为它不会被 catalog 化。

**Evidence** `packages/subagent/subagent/src/manager.ts:457-462`
```ts
    if (delivery === 'caller' && requestedName !== undefined) {
      throw new SubagentError('agent names require a cataloged child; caller-delivered external runs are not cataloged', 'UNSUPPORTED_CAPABILITY')
    }
    // Only parent-delivered external runs enter the catalog, so only they hold a name.
    const reservation = delivery === 'parent' ? this.reserveName(parent, requestedName) : undefined
    const path = joinAgentPath(this.pathOf(parent, ancestry.root), reservation?.name)
```

**Interpretation**：因此"本地 vs 外部"在能力上不是对称的：本地子代理可以做 cold resume、收 `send_message`、选择模型；外部子代理更像一次性的黑盒执行，只能被 interrupt 和收集结果。这个差异由 `prepareContinuable` 是否存在直接决定。

## 5. 冷恢复：只恢复目标，不复活祖先

`restoreTarget()` 的流程是：用 `sessionQuery.observeSession` 读取 durable Session；切出 child 自己拥有的后缀事件；折叠 `subagent/descriptor`，必须是当前版本且 `mode === 'continuable'`；然后用父 catalog 链反向核验创建祖先与名字路径；最后以 descriptor 中记录的 provider 重新 `materialize`。

**Evidence** `packages/subagent/subagent/src/manager.ts:1431-1449`
```ts
      using source = await this.observeContinuation(childId, signal)
      this.assertAdmitting(root)
      const ownEvents = source.events.slice(source.inheritedEventCount)
      let descriptor: ReturnType<typeof foldSubagentDescriptor>
      try {
        descriptor = foldSubagentDescriptor(ownEvents)
      } catch (error: unknown) {
        throw new SubagentError(
          `subagent "${childId}" has a corrupt continuation descriptor and cannot be resumed; choose a different target`,
          'NOT_RESUMABLE',
          { cause: error },
        )
      }
      if (descriptor === undefined || descriptor.mode !== 'continuable') {
        throw new SubagentError(
          `subagent "${childId}" has no supported continuation state and cannot be resumed; choose a different target`,
          'NOT_RESUMABLE',
        )
      }
```

恢复时 `create` 输入为空，因此走 `ownerCtx.agents.resume(...)` 而不是 `create(...)`；历史 descriptor 里的 persona / toolFilter 会重新应用，模型选择来自 `restorationOptions`。

**Evidence** `packages/subagent/subagent/src/manager.ts:1460-1460`
```ts
      const agentOptions = restorationOptions(descriptor, source.projections?.values.modelSelection?.next, maintenanceSelection)
```

**Evidence** `packages/subagent/subagent/src/manager.ts:1461-1480`
```ts
      let activation: Activation
      try {
        const projectedPreset = source.projections?.values.agentPreset
        if (projectedPreset === undefined && source.events.some(event => event.type === 'agent-preset/selected')) {
          throw new SubagentError(`subagent "${childId}" has no agent preset projection for restoration`, 'NOT_RESUMABLE')
        }
        const agentPreset = projectedPreset ?? source.header.agentPreset
        activation = await this.materialize({
          kind: 'local',
          childId,
          provider: descriptor.provider,
          root,
          ancestors,
          path,
          agentOptions,
          composition: {
            agentPreset: agentPreset ?? undefined,
            persona: descriptor.persona,
            toolFilter: descriptor.toolFilter,
          },
```

continuable 子代理强依赖两个基础设施：Session persistence（创建时检查 id 是否已存在）与 Session query（冷恢复读取历史）。缺少任一者都会以明确错误失败，而不是静默降级。

**Evidence** `packages/subagent/subagent/src/manager.ts:1565-1574`
```ts
  private requirePersistence(): SessionPersistence {
    const persistence = this.ctx.get('sessionPersistence')
    if (persistence === undefined) {
      throw new SubagentError(
        'continuable subagents require session persistence (load a dsh-session-persistence backend)',
        'PERSISTENCE_UNAVAILABLE',
      )
    }
    return persistence
  }
```

**Evidence** `packages/subagent/subagent/src/manager.ts:1577-1586`
```ts
  private requireSessionQuery(): SessionQueryEngine {
    const query = this.ctx.get('sessionQuery')
    if (query === undefined) {
      throw new SubagentError(
        'continuable subagents require session query (load @deepseek-ai/dsh-session-query)',
        'CONTINUATION_UNAVAILABLE',
      )
    }
    return query
  }
```

冷恢复的 `materialize` 最终调用 `agents.resume`；新建则调用 `agents.create`，并传入 seed、父 source、inheritedEventCount 与 setup。子 Agent 的创建窗口由 manager 的 `setup` 负责：先 mount preset、追加 descriptor 与 model selection、写入委派策略，再设置工作目录。

**Evidence** `packages/subagent/subagent/src/manager.ts:1047-1064`
```ts
      const handle = create === undefined
        ? await this.ownerCtx.agents.resume({
          resumeSessionId: childId,
          agentOptions: inputs.agentOptions,
          signal: inputs.signal,
          setup,
        })
        : await this.ownerCtx.agents.create({
          sessionId: childId,
          meta: create.meta,
          ...(create.seed === undefined ? {} : {
            seed: create.seed, parentSource: { sessionId: create.parent.id, endSeq: SessionLogOffset(create.seed.length) },
          }),
          inheritedEventCount: create.inheritedEventCount,
          agentOptions: inputs.agentOptions,
          signal: inputs.signal,
          setup,
        })
```

**解读**：cold resume 不是"把旧 Activation 找回来"，而是以同一 `childId` 开一个新的 residency epoch（新 `runId`、新容量槽），因此 `dispose()` 的收据永远只对创建它的那个 epoch 有效。恢复只针对目标子代理，创建祖先不会被重新激活；这一步依赖父 catalog 的 `subagent/catalog` 记录做逐级授权。

## 6. 结算：结果、停止原因与父通知

### 6.1 本地结果的捕获

`captureLocalResult()` 把本次 epoch 的 `assistant/message` 折叠成最终输出，把 `ConsumedWork` 折叠成 stop reason，并附带诊断与结构化结果。若请求了 `outputSchema` 但 child 以 `completed` 结束却没有有效捕获，结果会被降级成 `error`。

**Evidence** `packages/subagent/subagent/src/activation.ts:209-223`
```ts
export function captureLocalResult(activation: LocalActivation): SubagentResult {
  if (activation.outputFailure !== undefined) throw activation.outputFailure.error
  if (activation.failureAt === undefined && activation.workFailure !== undefined) throw activation.workFailure.error
  const output = activation.output.collect() ?? []
  const stopReason = activation.failureAt === undefined ? epochStopReason(activation.work ?? { droppedUnrun: false }) : 'error'
  const diagnostic = activation.failureAt === undefined ? endingDiagnostic(activation.work?.end?.data.reason) : undefined
  const result: SubagentResult = diagnostic === undefined ? { output, stopReason } : { output, stopReason, diagnostic }
  const structured = activation.structured
  if (structured !== undefined) {
    const captured = structured.captured()
    if (captured !== undefined) return { ...result, structured: captured.value }
    if (stopReason === 'completed') return { output, stopReason: 'error' }
  }
  return result
}
```

最终输出规则是"最后一条非空 assistant message；没有则用累积的 assistant 文本流；再没有就是 `[]`"。空内容消息（例如 max-tokens 后只记 usage 的消息）不会覆盖之前的输出。

**Evidence** `packages/subagent/subagent/src/assistant-output.ts:60-64`
```ts
  collect(): readonly ContentBlock[] | undefined {
    if (this.message !== undefined) return this.message
    const text = this.partial.join('')
    return text.length > 0 ? [{ type: 'text', text }] : undefined
  }
```

### 6.2 停止原因映射

`epochStopReason()` 把 child 自己的 turn-end 词汇映射到 seam 的 `SubagentStopReason`：`max-tokens` 保留；`aborted` / `interrupted` → `aborted`；`error` → `error`；pre-step 的 `blocked`（hook deny、policy plugin）→ `refusal`；干净结束或没有 accounting turn → `completed`，但如果有已接受却被取消、从未开跑的输入，则变成 `aborted`。

**Evidence** `packages/subagent/subagent/src/lifecycle.ts:80-98`
```ts
export function epochStopReason(work: ConsumedWork): SubagentResult['stopReason'] {
  const { end, droppedUnrun } = work
  switch (end?.data.reason.kind) {
    case 'max-tokens':
      return 'max-tokens'
    case 'aborted':
    case 'interrupted':
      return 'aborted'
    case 'error':
      return 'error'
    // A pre-step rejection — a hook deny, a policy plugin — discarded input
    // this epoch had claimed: the work was declined, not done.
    case 'blocked':
      return 'refusal'
    // A clean ending and no accounting turn at all share one rule: the epoch
    // finished what it was given unless a cancelled queue says otherwise.
    case undefined:
    case 'completed':
      return droppedUnrun ? 'aborted' : 'completed'
```

未知的 backend 扩展变体一律按 `error` 处理，注释明确说"把无法命名的结束当成成功会上报失败的工作"。停止原因本身是 merge-extensible 的。

**Evidence** `packages/subagent/subagent/src/lifecycle.ts:99-106`
```ts
    /* v8 ignore next 4 -- `forked` appears only in constructor seed history, while
     * this function reads an epoch-owned suffix. `TurnEndReason` is merge-extensible,
     * so a backend-added variant cannot be listed; treating an unnameable reason as
     * success would report failed work as completed. */
    default:
      return 'error'
  }
}
```

### 6.3 销毁顺序

显式 `dispose()` 与自然结算共用 `finishDisposal()`。若需要 stop：外部 run 先 `controller.abort({kind:'parent'})` 再 `run.dispose()`；本地 child 先 `agent.cancel({kind:'parent'})`、等 `whenIdle()`、flush Session，再捕获结果。之后统一 dispose handle、删除 resident、释放容量槽。

**Evidence** `packages/subagent/subagent/src/manager.ts:1253-1270`
```ts
    try {
      if (activation.kind === 'external') {
        if (stop) {
          activation.controller.abort({ kind: 'parent' })
          // Some backends settle their result only when disposal begins.
          externalDisposal = Promise.resolve().then(() => activation.run.dispose())
          void externalDisposal.catch(() => undefined)
        }
        result = await activation.run.result
      } else {
        if (stop) {
          activation.handle.agent.cancel({ kind: 'parent' })
          const idle = activation.handle.agent.whenIdle()
          await idle
          await this.flushFinalState(activation)
        }
        result = captureLocalResult(activation)
      }
```

结算的可见顺序是：删除 resident → 释放槽 → 构造 `terminal` → 给父代理发通知 → 发 `subagent/end` → resolve 或 reject `activation.result`。`subagent/end` 的 `stopReason` 使用 `terminal`，而父通知使用捕获到的 `result`（两者在 teardown failure 时可能不同）。

**Evidence** `packages/subagent/subagent/src/manager.ts:1305-1319`
```ts
    this.resident.delete(childId)
    activation.releaseSlot()
    const terminal: SubagentResult = failure === undefined ? result : { output: [], stopReason: 'error' }
    this.notifySettlement(activation, result)
    // The sole end publication follows resource release and parent notification,
    // before result delivery.
    if (!activation.maintenance) {
      this.host.emitLifecycle('subagent/end', {
        ...this.runInfo(activation),
        stopReason: terminal.stopReason,
        ...terminal.output.length === 0 ? {} : { lastAssistantMessage: terminal.output },
      }, activation.root)
    }
    if (resultFailure === undefined) activation.result.resolve(result)
    else activation.result.reject(resultFailure.error)
```

### 6.4 父通知

父通知只在 `accepted === true` 且 `delivery === 'parent'` 时发送；父 Agent 必须仍然 live、fiber ACTIVE、并且属于同一棵 subagent tree。父代理 idle 时消息进入下一 turn 队列，running 时以 steer 投递；如果父树正在 teardown，则改为 `inject()`，避免再开新 turn。

**Evidence** `packages/subagent/subagent/src/manager.ts:1324-1339`
```ts
  private notifySettlement(activation: Activation, terminal: SubagentResult): void {
    if (!activation.accepted || activation.delivery === 'caller') return
    try {
      const parentId = activation.ancestors.at(-1) as SessionId
      const parent = this.ctx.agents.get(parentId)
      if (parent === undefined || parent.ctx.fiber.state !== FiberState.ACTIVE
        || this.rootOf(parent) !== activation.root) return
      const message = createSettlementMessage(
        activation.childId, agentAddress(activation.path, activation.childId), terminal,
        activation.kind === 'local', activation.kind === 'local' && activation.omitClosingText,
      )
      if (this.closingTeardownFor(parent) !== undefined) {
        parent.inject(message)
        return
      }
      this.sendWaking(parent, message, parent.status === 'idle' ? 'queue' : 'steer')
```

通知的首行会区分"可继续/不可继续"，并针对 `aborted`、`max-tokens`、`refusal`、`error` 给出不同措辞；未知变体按"异常结束"上报，不冒充成功。

**Evidence** `packages/subagent/subagent/src/continuation-messages.ts:106-122`
```ts
function settlementSummary(childName: string, stopReason: SubagentResult['stopReason'], continuable: boolean): string {
  const subject = `Background subagent ${childName}`
  switch (stopReason) {
    case 'completed':
      return continuable
        ? `${subject} finished and will do no further work unless you send it more.`
        : `${subject} finished. It cannot receive follow-up messages.`
    case 'aborted':
      return `${subject} was stopped before it finished.`
    case 'max-tokens':
      return `${subject} ran out of room before it finished.`
    // A pre-step rejection — a hook deny, a policy plugin — discarded input
    // the child had claimed, so the parent must not treat the task as done.
    case 'refusal':
      return `${subject} declined the task.`
    case 'error':
      return `${subject} failed before it finished.`
```

通知正文只保留 child 输出中的 text block（避免把非文本 block 塞给可能拒绝它们的父 provider），并附上 structured result 与 diagnostic。若 child 最后一步是给直接父代理发消息，则省略 closing text，只留一句说明。

**Evidence** `packages/subagent/subagent/src/continuation-messages.ts:148-162`
```ts
  const summary = settlementSummary(childName, terminal.stopReason, continuable)
  // Parent providers receive this notice as a user message and may reject
  // nontext assistant blocks. Keep this conversion local so SDK/UI consumers
  // retain the complete child output.
  const closingText = terminal.output.flatMap(block =>
    block.type === 'text' && block.text.length > 0 ? [block] : [],
  )
  return createUserMessage({
    content: [
      { type: 'text' as const, text: summary },
      ...omitClosingText
        ? [{ type: 'text' as const, text: 'It sent you a message just before finishing, so its closing message is omitted.' }]
        : closingText.length === 0
          ? [{ type: 'text' as const, text: 'It left no closing message.' }]
          : [{ type: 'text' as const, text: 'Its closing message:' }, ...closingText],
```

启动本地子代理时，parent-delivered 的初始 prompt 会自动追加"结果投递指引"：最终答案会被自动送达，父代理看不到完整 transcript / tool output / reasoning；如果最后动作是给父代理发消息，通知会省略最终答案，所以结果要写进那条消息。

**Evidence** `packages/subagent/subagent/src/continuation-messages.ts:83-96`
```ts
export function withResultDeliveryGuidance(
  prompt: ContentBlock[],
): ContentBlock[] {
  return [
    ...prompt,
    {
      type: 'text',
      text: 'Your final answer is delivered automatically if your '
        + 'parent is still online. Include the result and relevant evidence in that answer; the parent does not '
        + 'receive your full transcript, tool output, or reasoning. If your last action is a message to your '
        + 'parent, the completion notice omits your final answer; include the result and relevant evidence in that message.',
    },
  ]
}
```

## 7. 名字、catalog 与发现

### 7.1 命名规则

root 固定叫 `lead`，任何子代理不得占用；子名必须匹配 `^[a-z][a-z0-9-]{0,31}$`。名字只在"同一创建者的兄弟之间"唯一，因此完整名是从 root 开始的斜杠路径。

**Evidence** `packages/subagent/subagent/src/names.ts:12-25`
```ts
/** The root agent's fixed name; no child may take it. */
export const ROOT_AGENT_NAME = 'lead'

/** One lower-case segment of at most 32 characters, so a 36-character UUID never matches. */
const NAME_PATTERN = /^[a-z][a-z0-9-]{0,31}$/u

/**
 * Whether a string is a valid child name.
 * @param value - candidate name segment.
 * @returns true for 1–32 lower-case letters, digits, or hyphens starting with a letter, other than `lead`.
 */
export function isAgentName(value: string): boolean {
  return NAME_PATTERN.test(value) && value !== ROOT_AGENT_NAME
}
```

名字在第一次 `await` 之前同步预留，同时检查已提交 catalog 与 in-flight siblings，避免并发创建拿到同名；省略名字时选第一个空闲的 `agent-N`。

**Evidence** `packages/subagent/subagent/src/names.ts:82-101`
```ts
    if (requested === undefined) {
      let ordinal = 1
      while (taken(`agent-${ordinal}`)) ordinal++
      name = `agent-${ordinal}`
    } else {
      if (!isAgentName(requested)) {
        throw new SubagentError(
          `agent name ${JSON.stringify(requested)} is invalid; use 1-32 lower-case letters, digits, or hyphens `
          + `starting with a letter, other than "${ROOT_AGENT_NAME}"`,
          'INVALID_AGENT_NAME',
        )
      }
      if (taken(requested)) {
        throw new SubagentError(
          `agent name ${JSON.stringify(requested)} is already used by another subagent you created; choose another name`,
          'DUPLICATE_AGENT_NAME',
        )
      }
      name = requested
    }
```

### 7.2 catalog 是父 Session 的 durable 事实

catalog 不是子代理自己写的，而是父代理在子代理成功建立后向自己的 Session 追加 `subagent/catalog`（当前 version 3），记录 `childId`、创建时间、mode、label、name。因此父代理不依赖 child Session 就能列出直接子代理。

**Evidence** `packages/subagent/subagent/src/catalog.ts:149-163`
```ts
export function establishCatalogChild(
  parent: Session,
  child: SessionHeader,
  descriptor: { readonly mode: 'continuable'; readonly label: string },
  name: string,
): void {
  parent.append('subagent/catalog', {
    version: SUBAGENT_CATALOG_VERSION,
    childId: child.id,
    childCreatedAt: child.createdAt,
    mode: descriptor.mode,
    label: descriptor.label,
    name,
  })
}
```

模型名解析 `resolveName()`：`lead` 直接返回 root；含 `/` 的名字沿 catalog 逐段查找，找不到就抛 `AGENT_NAME_NOT_FOUND`；不含 `/` 的任意 token 被当作可能的 Session id 原样返回，因为单个 token 无法与 UUID 区分。解析本身不授予任何权限。

**Evidence** `packages/subagent/subagent/src/index.ts:349-361`
```ts
  async resolveName(caller: Agent, name: string, signal: AbortSignal): Promise<SessionId> {
    const root = this.rootOf(caller)
    if (name === ROOT_AGENT_NAME) return root.id
    const resolved = await resolveAgentPath(this.ctx, root.id, name, signal)
    if (resolved !== undefined) return resolved
    if (name.includes('/')) {
      throw new SubagentError(
        `agent name ${JSON.stringify(name)} was not found in this subagent tree; use list_agents to see the names`,
        'AGENT_NAME_NOT_FOUND',
      )
    }
    return brandString<SessionId>(name)
  }
```

递归发现 `listDescendants()` 只读父 catalog，不加载或恢复任何 Agent；external 条目是叶子，不再往下读；某个分支的 catalog 损坏会产出 diagnostic 行并停止该分支，而不会拖垮整次 listing。

**Evidence** `packages/subagent/subagent/src/list-children.ts:97-115`
```ts
  for (let position = stack.pop(); position !== undefined; position = stack.pop()) {
    const { entry, parentId, depth, parentPath } = position
    if (visited.has(entry.id)) continue
    visited.add(entry.id)
    const path = joinAgentPath(parentPath, 'name' in entry ? entry.name : undefined)
    const at = { parentId, depth, ...path === undefined ? {} : { path } }
    let children: SubagentCatalogEntry[]
    try {
      children = entry.mode === 'external' ? [] : await readChildren(entry.id)
    } catch (error) {
      if (error instanceof SubagentError) throw error
      const code = error instanceof Error && 'code' in error ? error.code : undefined
      result.push({
        kind: 'diagnostic', id: entry.id, ...at,
        reason: code === 'SESSION_QUERY_CORRUPT_SESSION' || code === 'SESSION_QUERY_SOURCE_CONFLICT'
          ? 'corrupt' : 'unavailable',
      })
      continue
    }
```

### 7.3 树根身份

`rootOf()` 要求 caller 是 registry 中的 exact live Agent；普通 Session fork 自己就是一棵树的 root；delegated Agent 若找不到 active runtime owner 就抛 `UNAUTHORIZED`，不会退化成"以自己为 root"。

**Evidence** `packages/subagent/subagent/src/manager.ts:530-543`
```ts
  rootOf(caller: Agent): Agent {
    if (this.ctx.agents.get(caller.id) !== caller) {
      throw new SubagentError('subagent tree access requires the exact live caller', 'UNAUTHORIZED')
    }
    const identity = this.host.identityOf(caller.session)
    const delegated = caller.session.header.origin === 'subagent' || identity != null && caller.session.isOwnSeq(identity.seq)
    const activation = this.resident.get(caller.id)
    if (activation !== undefined && activationAgent(activation) === caller
      && this.ctx.agents.get(activation.root.id) === activation.root) return activation.root
    if (delegated || activation !== undefined) {
      throw new SubagentError('agent has no active runtime owner', 'UNAUTHORIZED')
    }
    return caller
  }
```

## 8. 控制面工具：send / interrupt / list / wait

### 8.1 `send_message`

`send_message` 先用 `resolveName` 把模型给的名字解析成 Session id，再调用服务。服务要求 sender 是 exact live 成员、target 不是自己、树未在 drain，然后通过 `deliverToMember` 投递；目标若是冷 child，会先恢复它（只恢复目标）。

**Evidence** `packages/subagent/subagent/src/manager.ts:1388-1392`
```ts
        const activation = this.resident.get(childId)
        if (activation === undefined) {
          const restored = await this.restoreTarget(root, childId, options.signal)
          return { messageId: await this.submitMaterialized(restored, content, options, root) }
        }
```

**Evidence** `packages/subagent/subagent/src/manager.ts:588-604`
```ts
  async sendMessage(sender: Agent, targetId: SessionId, content: ContentBlock[], options: SubagentSendMessageOptions): Promise<MessageId> {
    options.signal.throwIfAborted()
    const root = this.rootOf(sender)
    if (sender.id === targetId) throw new SubagentError('send_message requires another agent in the subagent tree', 'UNAUTHORIZED')
    this.assertAdmitting(sender)
    const message = createAgentMessage(sender, agentAddress(this.pathOf(sender, root), sender.id), content)
    const activation = this.resident.get(sender.id)
    return this.deliverToMember(root, targetId, [...message.content], {
      signal: options.signal, delivery: 'steer', source: message.source,
      authorize: () => { this.assertAdmitting(sender) },
      onAccepted: () => {
        if (activation?.kind === 'local' && activation.ancestors.at(-1) === targetId) {
          activation.omitClosingText = true
        }
      },
    })
  }
```

工具层只是薄封装：模型给 `agent` 名字和 `message` 文本，工具返回 inbox 接受的 `messageId`。

**Evidence** `packages/subagent/tool-subagent-control/src/index.ts:75-84`
```ts
    async execute(args, exec) {
      const sender = exec.agent
      if (!sender) {
        throw new ToolContextUnavailableError('send_message requires a calling agent (exec.agent was undefined)')
      }
      const message: ContentBlock[] = [{ type: 'text', text: args.message }]
      const targetId = await ctx.subagents.resolveName(sender, args.agent, exec.signal)
      const messageId = await ctx.subagents.sendMessage(sender, targetId, message, { signal: exec.signal })
      return { messageId }
    },
```

投递的 inbox 语义由 manager 的 `deliver()` 决定：`steer` 走 `agent.steer()`，`queue` 走 `agent.followup()`；closing 或 maintenance activation 拒绝新输入。

**Evidence** `packages/subagent/subagent/src/manager.ts:824-837`
```ts
  private deliver(activation: Activation, message: UserMessage, delivery: SubagentDelivery): void {
    if (activation.closing !== undefined || activation.maintenance) {
      throw new SubagentError(
        'subagent activation is being disposed; the message was not accepted',
        'ACTIVATION_CLOSING',
      )
    }
    const local = requireLocalActivation(activation)
    if (local.structured?.acceptsInput() === false) {
      throw new SubagentError('subagent is submitting or has submitted its structured result; the message was not accepted', 'INPUT_CLOSED')
    }
    if (delivery === 'steer') local.handle.agent.steer(message)
    else local.handle.agent.followup(message)
  }
```

### 8.2 `interrupt_agent`

interrupt 的 authority 只有两种：可信的 user 操作，或"目标创建祖先链中的 exact live Agent"。服务端会重新检查 caller 是 registry 中的同一实例、不能中断自己、必须与目标同 root 且在 `ancestors` 中。

**Evidence** `packages/subagent/subagent/src/manager.ts:220-234`
```ts
    if (authority.kind === 'ancestor') {
      const caller = authority.agent
      if (this.ctx.agents.get(caller.id) !== caller) {
        throw new SubagentError(
          `interrupting "${targetSessionId}" requires the exact live ancestor agent`,
          'UNAUTHORIZED',
        )
      }
      if (caller.id === targetSessionId) {
        throw new SubagentError(
          `agent "${caller.id}" cannot interrupt itself`,
          'UNAUTHORIZED',
        )
      }
    }
```

**Evidence** `packages/subagent/subagent/src/types.ts:84-91`
```ts
/**
 * Authority under which a child control operation is admitted. `user` is a trusted
 * host operation; Remote callers need permission on the target Session before
 * invoking it. `ancestor` carries an exact live Agent in the target's creation ancestry.
 */
export type SubagentInterruptAuthority =
  | { readonly kind: 'user' }
  | { readonly kind: 'ancestor'; readonly agent: Agent }
```

**Evidence** `packages/subagent/subagent/src/manager.ts:235-254`
```ts
    const activation = this.resident.get(targetSessionId)
    if (activation === undefined) return
    if (authority.kind === 'ancestor'
      && (this.rootOf(authority.agent) !== activation.root || !activation.ancestors.includes(authority.agent.id))) {
      throw new SubagentError(
        `subagent "${targetSessionId}" is not a live descendant of agent "${authority.agent.id}"`,
        'UNAUTHORIZED',
      )
    }
    // Disposal already stopped the target with a whole-Activation teardown;
    // a second cancel would be a redundant signal on a closing handle.
    if (activation.closing !== undefined) return
    const kind = authority.kind === 'user' ? 'user' : 'parent'
    if (activation.kind === 'local') {
      activation.handle.agent.cancel({ kind }, { keepInbox: true })
    } else {
      activation.controller.abort({ kind })
      // The settlement observer reports teardown failures.
      void this.dispose(activation).catch(() => undefined)
    }
```

本地 child 用 `cancel({ keepInbox: true })`，即只停当前 turn，保留未领取的 inbox 与激活；外部 backend 则是 abort + dispose，永久停止。工具只传 `{ kind: 'ancestor', agent: caller }`，不自行扩权。

**Evidence** `packages/subagent/tool-subagent-control/src/index.ts:148-159`
```ts
    async execute(args, exec) {
      const caller = exec.agent
      if (!caller) {
        // Ancestor authority requires an exact live calling agent.
        throw new ToolContextUnavailableError('interrupt_agent requires a calling agent (exec.agent was undefined)')
      }
      const targetId = await ctx.subagents.resolveName(caller, args.agent, exec.signal)
      // The service authorizes the exact live caller against the target's
      // recorded lineage; the tool adds no authority of its own.
      ctx.subagents.interrupt(targetId, { kind: 'ancestor', agent: caller })
      return { accepted: true }
    },
```

### 8.3 `list_agents`

`list_agents` 用 caller 的 root id 做递归 catalog listing，返回 `running` / `limit` 与树成员。root 行固定为 `lead`；one-shot 与 external 子代理不会作为可操作项出现（`project()` 过滤 `mode !== 'continuable'`），但它们的 continuable 后代仍会被遍历到。

**Evidence** `packages/subagent/tool-subagent-control/src/list-agents.ts:26-37`
```ts
/** Project one service row into the model-facing entry, or omit a one-shot or external child. */
function project(
  agents: { get(id: SessionId): Agent | undefined },
  entry: SubagentDescendantListEntry,
): ListAgentsEntry | undefined {
  const name = entry.path ?? entry.id
  if (entry.kind === 'diagnostic') return { name, status: entry.reason }
  // One-shot children cannot be continued by send_message, so the model
  // never selects them; discovery still traversed them for descendants.
  if (entry.mode !== 'continuable') return undefined
  return { name, status: statusOf(agents, entry.id), description: entry.label }
}
```

**Evidence** `packages/subagent/tool-subagent-control/src/list-agents.ts:91-108`
```ts
    async execute(_args, exec) {
      const parent = exec.agent
      if (!parent) {
        // Non-agent callers have no session whose children could be listed.
        throw new ToolContextUnavailableError('list_agents requires a calling agent (exec.agent was undefined)')
      }
      const root = ctx.subagents.rootOf(parent)
      const entries = await ctx.subagents.listDescendants(root.id, exec.signal)
      return {
        ...ctx.subagents.capacityOf(parent),
        agents: [
          { name: ROOT_AGENT_NAME, status: statusOf(ctx.agents, root.id), description: 'root agent' },
          ...entries
            .map(entry => project(ctx.agents, entry))
            .filter(entry => entry !== undefined),
        ],
      }
    },
```

### 8.4 `wait_agent`

`wait_agent` 等待"新的 next-step 输入"（agent 消息、完成通知、用户 steer），不消费输入；`timedOut: false` 表示已有新输入待处理。它只在最新一次成功 wait 已报告过的输入集合之外唤醒，避免同一个 `run_code` 循环反复自旋。

**Evidence** `packages/subagent/tool-subagent-control/src/wait-agent.ts:50-56`
```ts
    const onInput = (): void => {
      const pending = agent.inbox.nextStep
      if (pending.some(message => seen?.has(message.id) !== true)) {
        reported.set(agent, { rootCallId, ids: new Set(pending.map(message => message.id)) })
        finish(() => { resolve({ timedOut: false }) })
      }
    }
```

超时范围是 10 秒到 1 小时，默认 30 秒；插件卸载时会 abort 所有仍在等待的调用。

**Evidence** `packages/subagent/tool-subagent-control/src/wait-agent.ts:84-89`
```ts
export function registerWaitAgent(ctx: Context): void {
  const lifetime = new AbortController()
  const reported: ReportedInput = new WeakMap()
  ctx.effect(() => () => {
    lifetime.abort(new AgentWaitError('wait_agent ended because its plugin was unloaded', 'WAIT_UNAVAILABLE'))
  }, 'subagent-control.waits()')
```

**Evidence** `packages/subagent/tool-subagent-control/src/wait-agent.ts:90-99`
```ts
  ctx.tools.register(defineTool({
    name: 'wait_agent',
    environment: 'independent',
    description: 'Wait for input at your next step, including agent messages, completion notifications, and user steering. Returns immediately if new input is pending. `timedOut: false` means new input is pending. Pending input is delivered to the model after code execution finishes.',
    parameters: {
      timeout_ms: {
        type: 'integer',
        description: 'Wait duration in milliseconds, from 10000 through 3600000. Defaults to 30000.',
      },
    },
```

## 9. 结构化输出

请求 `outputSchema` 的本地 child 会得到一个 child-scoped `structured_output` 工具和一条 prompt 指令；工具参数用同一 schema 校验，且只有 child 的最终 `tools/result` 成功后才提交捕获值。提交后 input 关闭；若最终结果失败，捕获丢弃且 input 重开。

**Evidence** `packages/subagent/subagent/src/structured.ts:33-46`
```ts
export interface StructuredAttachment {
  /**
   * Input stays closed from capture staging through its final result, including
   * an enclosing PTC execution. A failed result discards its capture and reopens input.
   * @returns whether the activation can accept another message.
   */
  acceptsInput(): boolean
  /**
   * The captured value, once the child called the tool with valid arguments
   * and the authoritative final tool result accepted that call.
   * @returns the committed value, or undefined while none was accepted.
   */
  captured(): { value: unknown } | undefined
}
```

**Evidence** `packages/subagent/subagent/src/structured.ts:19-30`
```ts
/** The model-facing tool name a structured child must call to finish. */
export const STRUCTURED_OUTPUT_TOOL = 'structured_output'

/**
 * The instruction registered as the child's trailing scoped prompt section:
 * the demand travels with the
 * tool, as ordinary prompt state of exactly one agent.
 */
export const STRUCTURED_OUTPUT_INSTRUCTION
  = 'When you have your final answer, you MUST report it by calling the '
    + `\`${STRUCTURED_OUTPUT_TOOL}\` tool with arguments matching its parameter schema exactly. `
    + 'Do not finish with a plain text answer: only the tool call counts as your result.'
```

**Evidence** `packages/subagent/subagent/src/structured.ts:96-110`
```ts
    execute(args: unknown, exec: ToolRunContext): Promise<{ recorded: true }> {
      const violations = validateJsonSchemaValue(schema, args)
      // ToolArgsError → isError result with INVALID_ARGS: the model retries
      // within the same turn, exactly like a schema-validated defineTool call.
      if (violations.length > 0) throw new ToolArgsError(violations)
      if (!canComplete()) {
        throw new SubagentError('Process pending messages before submitting structured output.', 'STRUCTURED_OUTPUT_PENDING_INPUT')
      }
      // Two-phase commit, keyed by THIS execution: later transformable
      // waterfalls may still turn the success into an error. ToolRuntime has
      // already frozen model-bound arguments at the actual input boundary.
      staged.set(exec, { value: args })
      exec.concludeTurn()
      return Promise.resolve({ recorded: true })
    },
```

**解读**：structured output 的实现证明了子代理不是"复制一份父 Agent 配置"：它允许在一个 child scope 内注册真实工具、prompt section 和 pre-execute guard，并且 disposal 后不留全局残留。这是"子代理 = 独立 Agent + 自己的 Session/ctx"的直接证据。

## 10. 依赖关系

子代理服务强依赖三类原语：

- **Session**：`catalog`、`descriptor`、`model/selection`、`subagent/descriptor` 都是 Session event；冷恢复通过 Session query 读取历史；continuable 子代理还要求 persistence。
- **Agent**：本地 child 通过 `ctx.agents.create/resume` 建立，root 身份、inbox、turn/step、cancel、whenIdle、dispose 全部来自 Agent 服务；容量按 root 共享。
- **Tool / Prompt**：`tool-subagent` 只是 `ctx.tools` 上的一个定义；`tool-subagent-control` 注册 `send_message`、`interrupt_agent`、`list_agents`、`wait_agent`，并通过 `systemPrompt.context` 注入身份说明。

服务自身的注入声明只有 `workingDirectory` 与 `sessionProjections`，manager 在 `agents` 可用后由 `ctx.inject(['agents'], ...)` 延迟创建。

**Evidence** `packages/subagent/subagent/src/index.ts:218-236`
```ts
  protected async [Service.init](): Promise<void> {
    const ctx = this.ctx
    const catalogProjection = await ctx.sessionProjections.register(subagentCatalogProjectionDefinition)
    await ctx.sessionProjections.register(subagentTimingProjectionDefinition)
    const identityProjection = await ctx.sessionProjections.register(subagentIdentityProjectionDefinition)
    if (ctx.fiber.uid === null) return
    ctx.inject(['agents'], (childCtx: Context) => {
      const manager = new SubagentManager(childCtx, {
        identityOf: session => identityProjection.stateOf(session).identity,
        catalogOf: session => subagentCatalogProjectionDefinition.wire.view(catalogProjection.stateOf(session)),
        emitLifecycle: this.emitLifecycle,
      }, () => this.maxActiveSubagents)
      this.manager = manager
      childCtx.effect(() => () => {
        /* v8 ignore else -- one injected binding owns the slot until its fiber disposes. */
        if (this.manager === manager) this.manager = undefined
      }, 'subagents.managerBinding()')
    })
  }
```

模型侧委派工具注入 `tools` / `subagents` / `systemPrompt`，每次调用就是一次 `startActivation`，只返回 child 名字，后续结果由运行时通知。

**Evidence** `packages/subagent/tool-subagent/src/index.ts:38-39`
```ts
export const name = 'tool-subagent'
export const inject = ['tools', 'subagents', 'systemPrompt']
```

**Evidence** `packages/subagent/tool-subagent/src/index.ts:350-358`
```ts
        const started = await ctx.subagents.startActivation({
          provider: config.provider,
          label: args.description,
          ...args.name === undefined ? {} : { name: args.name },
          ...request,
          signal: exec.signal,
          delivery: 'parent',
        })
        return { kind: 'activation' as const, name: started.name }
```

工具 description 明确告诉模型：调用立即返回名字；只要父代理还在线，结束时运行时自动投递完成通知；若 child 在结束前刚给父代理发过消息，通知会省略最终答案。

**Evidence** `packages/subagent/tool-subagent/src/index.ts:227-234`
```ts
      description: wording.description
        + ' This tool starts an independently managed subagent and immediately returns its name. If you are still online when it finishes, the runtime automatically delivers its completion notice. The notice includes the final answer unless the child sent you a message just before finishing.'
        + (subagentProvider.prepareContinuable !== undefined
          ? ' Use `send_message` to steer it while running or continue its conversation after it finishes.'
          : ' This backend does not accept follow-up messages.')
        + (modelSelectionEnabled && subagentProvider.inheritsParentContext
          ? ' Changing the route can prevent provider-side reuse of the inherited conversation prefix.'
          : ''),
```

## 11. 小结

| 维度 | 结论 |
|---|---|
| 服务入口 | `ctx.subagents.startActivation`；按 provider 名调度，服务层统一做能力与 live-parent 校验 |
| 身份 | durable `childId` + 每次驻留的 `runId`；`dispose()` 只绑定当前 activation |
| 容量 | 每棵 subagent tree 一个 pool，默认 8；starting/resident/stopping 都占槽，maintenance 恢复不占 |
| 深度 | header `delegationDepth` 是单调下限；`maxDepth` 是绝对上限，默认 1 |
| 本地/外部 | `prepareContinuable` 存在 → 本地；否则 `start` → 外部。外部零启动能力、不可续聊 |
| 冷恢复 | 只恢复目标、不复活祖先；要求 continuable descriptor + persistence + session query |
| 结果 | 最后一条非空 assistant message；stop reason ∈ completed / aborted / error / max-tokens / refusal |
| 通知 | 仅 parent-delivery 且 accepted；父代理离线或跨树则不通知；busy steer / idle queue |
| 控制面 | send / interrupt / list / wait 都是薄工具；权限在服务层按 exact live Agent + 祖先链判定 |

## Files read

- `packages/subagent/README.md`
- `packages/subagent/subagent/src/types.ts`
- `packages/subagent/subagent/src/index.ts`
- `packages/subagent/subagent/src/manager.ts`
- `packages/subagent/subagent/src/activation.ts`
- `packages/subagent/subagent/src/lifecycle.ts`
- `packages/subagent/subagent/src/depth.ts`
- `packages/subagent/subagent/src/names.ts`
- `packages/subagent/subagent/src/catalog.ts`
- `packages/subagent/subagent/src/descriptor.ts`
- `packages/subagent/subagent/src/list-children.ts`
- `packages/subagent/subagent/src/control.ts`
- `packages/subagent/subagent/src/control-types.ts`
- `packages/subagent/subagent/src/continuation-messages.ts`
- `packages/subagent/subagent/src/child-agent.ts`
- `packages/subagent/subagent/src/out-of-process.ts`
- `packages/subagent/subagent/src/error.ts`
- `packages/subagent/subagent/src/assistant-output.ts`
- `packages/subagent/subagent/src/structured.ts`
- `packages/subagent/subagent/src/projection.ts`
- `packages/subagent/tool-subagent/src/index.ts`
- `packages/subagent/tool-subagent-control/src/index.ts`
- `packages/subagent/tool-subagent-control/src/list-agents.ts`
- `packages/subagent/tool-subagent-control/src/wait-agent.ts`
- `packages/subagent/subagent-spawn-in-process/src/index.ts`
- `packages/subagent/subagent-fork-in-process/src/index.ts`
