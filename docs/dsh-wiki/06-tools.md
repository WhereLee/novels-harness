# 06 · 工具运行时：registry、pipeline、batch

> 本页回答：DSH 的工具如何注册、按 scope 解析和限制，如何把一次模型工具调用变成可审计、可取消、可重放的结果，以及 batch 调度如何同时满足并行、独占屏障和模型顺序。
>
> 范围：`packages/core/tools`、`tool-registry-native`、`tool-registry-ptc`、`agent-tool-presentation`、`guard/timeout-policy`。不展开具体业务工具的实现。
>
> 依赖页面：[05-agent-loop](05-agent-loop.md)、[03-session](03-session.md)、[12-llm-streaming](12-llm-streaming.md)。

## 1. 结论摘要

| # | 结论 | 证据 |
|---|---|---|
| 1 | `ToolRegistry` 只是“可直接调用条目”的集合；批量执行属于 `ctx.tools.execute()`，registry 本身不拥有 batch。 | `packages/core/tools/src/registry.ts:17-30` |
| 2 | `ctx.tools` 按 scope 链解析贡献：近层 shadow 远层，restriction 只过滤继承条目，自身贡献豁免。 | `packages/core/tools/src/index.ts:305-321` |
| 3 | `ToolStep` 在模型步骤开始时按对象身份快照声明；同名的“新定义”不会在同一 step 内被接受。 | `packages/core/tools/src/step.ts:30-32` |
| 4 | 工具输出契约是强制的：成功值先通过 `output.schema`，再经纯 `render`/`presentationMeta` 投影。 | `packages/core/tools/src/pipeline.ts:671-682` |
| 5 | 参数在进入任何 policy 之前被无损 JSON 快照并深冻结；不可无损序列化的参数直接失败。 | `packages/core/tools/src/pipeline.ts:204-217` |
| 6 | 执行分为 `prepare`、`dispatch`、`complete`；三个 policy waterfall 分别环绕对应阶段。 | `packages/core/tools/src/pipeline.ts:305-317` |
| 7 | 并行分类 fail-closed：只有 `isConcurrencySafe(args) === true` 才是 `parallel`。 | `packages/core/tools/src/pipeline.ts:170-180` |
| 8 | batch 允许 dispatch 重叠，但 policy、结果和结果上下文按模型调用顺序提交；独占调用是屏障。 | `packages/core/tools/src/batch.ts:139-150` |
| 9 | 取消不会抛弃已启动的 body；先 drain 到 quiescence，再按 `bodyInvoked` 选择 `ABORTED` 或 `ABORTED_BEFORE_DISPATCH`。 | `packages/core/tools/src/pipeline.ts:382-398` |
| 10 | `timeoutMs` 是宿主侧协作式预算，由 `tools/execute` wrapper 实现，永不进入模型 schema。 | `packages/core/tools/src/contracts.ts:93-100` |
| 11 | PTC root 只暴露一个 `run_code` 条目；其余工具是 program binding，模型直接调用会在 policy 之前被拒绝。 | `packages/core/tool-registry-ptc/src/index.ts:103-109` |
| 12 | `agent-tool-presentation` 不是展示引擎，只是已弃用的 native/PTC 模式选择 shim。 | `packages/core/agent-tool-presentation/src/index.ts:1-5` |

## 2. Registry、scope 与 restriction

### 2.1 `ToolRegistry` 契约

`ToolRegistry` 的最小契约是 `register` / `include` / `get` / `getAll`。`include` 不是复制：源 registry 保留定义所有权，后续增删在下一次查询可见。

**Evidence** `packages/core/tools/src/registry.ts:17-30`

```ts
export interface ToolRegistry {
  /**
   * Add one tool. A registry without scopes ignores the caller's scope.
   * @param tool - validated definition; duplicate names in the same place fail.
   * @returns the disposer that removes exactly this registration.
   */
  register(tool: ToolDefinition): () => void
  /**
   * Read another registry's entries at every query. The source keeps ownership
   * of its definitions; its later additions and removals appear in the next query.
   * @param registry - source whose `get()` and `getAll()` entries this registry includes.
   * @returns the disposer that removes exactly this inclusion.
   */
  include(registry: Pick<ToolRegistry, 'get' | 'getAll'>): () => void
```

【判断】`ToolRegistry` 故意不包含 `execute`，因此 native/PTC root 可以共享同一个 batch/pipeline 执行器，而不用各自实现调度。

### 2.2 scope 解析、shadow 与 restriction

`ToolsService` 把每个 scope 的注册、inclusion 和 restriction 放在 `ToolLayer` 中。解析时从 global layer 和祖先链收集候选，近层覆盖远层；restriction 对继承条目逐层取交集，但本层自己的贡献最后覆盖，不受本层 restriction 影响。

**Evidence** `packages/core/tools/src/index.ts:305-321`

```ts
  private visible(scope: ScopeKey | undefined): Map<string, ToolCandidate> {
    return this.read(() => {
      const layers = this.layers.chainLayers(scope)
      const own = this.layers.peek(scope)
      const inherited = this.layers.global.candidates(scope)
      for (const layer of layers) {
        if (layer === own) continue
        for (const [name, candidate] of layer.candidates(scope)) inherited.set(name, candidate)
      }
      const visible = new Map<string, ToolCandidate>()
      for (const [name, candidate] of inherited) {
        if (layers.every(layer => layer.admits(name))) visible.set(name, candidate)
      }
      for (const [name, candidate] of own?.candidates(scope) ?? []) visible.set(name, candidate)
      return visible
    })
  }
```

restriction 的 `allow` 必须命中一个“可继承”的名字；`deny` 可以提前拒绝一个尚未被任何 registry 提供的名字。restriction 不能命名保留的 `run_code`。

**Evidence** `packages/core/tools/src/index.ts:283-295`

```ts
    const compiled: CompiledToolRestriction = {
      ...allow !== undefined ? { allow: new Set(allow) } : {},
      ...deny !== undefined ? { deny: new Set(deny) } : {},
    }
    if ([...allow ?? [], ...deny ?? []].includes(RUN_CODE_NAME)) {
      throw new Error(`tools.restrict() cannot name reserved PTC program entry "${RUN_CODE_NAME}"; restrict the tools programs call instead`)
    }
    const known = this.names(scope).restrictable
    const unknown = (allow ?? []).filter(name => !known.has(name))
    if (unknown.length > 0) {
      throw new Error(`tools.restrict() names unknown inherited tool${unknown.length > 1 ? 's' : ''} ${unknown.map(n => `"${n}"`).join(', ')}; known inherited tools: ${[...known].sort().join(', ') || '(none)'}`)
    }
    return this.layers.effect(this.ctx, layer => layer.restrictions.append(compiled), { label: 'tools.restrict()' })
```

**Evidence** `packages/core/tools/src/contracts.ts:502-507`

```ts
export interface ToolRestriction {
  /** Inherited tool names that stay visible; every other inherited tool is removed. */
  readonly allow?: readonly string[]
  /** Inherited tool names removed from visibility; a name nothing offers is accepted. */
  readonly deny?: readonly string[]
}
```

### 2.3 root 选择与卸载

每个 scope 选择一个 root；`selectBaseRoot` 沿 scope 链找最近的 selection，再落到 unscoped selection。找不到或 root 已卸载都抛 `ToolRegistryUnavailableError`，不会 fallback 到别的 root。

**Evidence** `packages/core/tools/src/index.ts:481-485`

```ts
  private selectBaseRoot(scope?: ScopeKey): ToolRegistry {
    const record = [...scopeChainOf(scope), this.unscoped].map(key => this.roots.get(key)).find(found => found !== undefined)
    if (record?.registry === undefined) throw new ToolRegistryUnavailableError()
    return record.registry
  }
```

`setRoot` 时 root 会被要求 `include` 一份“当前 scope 可见注册”的视图；卸载时 selection 保留但 registry 置空，因此已接受的 batch 可以继续结算，新的 lookup 则失败。

**Evidence** `packages/core/tools/src/index.ts:460-472`

```ts
      yield () => {
        // Keep an unloaded selection so calls cannot fall through to a different root.
        if (committed) record.registry = undefined
        else {
          // A throwing observer failed the selection: restore the earlier state before notifying again.
          select(existing)
          undo?.()
        }
        this.notifyChange()
      }
      this.notifyChange()
      committed = true
      this.includedRoots.add(registry)
```

### 2.4 native、PTC 与 AgentToolRegistry

`NativeToolRegistry` 把所有注册和 inclusion 直接作为模型可调用条目。它没有额外逻辑，只是 `ToolEntries` 的薄包装。

**Evidence** `packages/core/tools/src/native-registry.ts:20-34`

```ts
  register(tool: ToolDefinition): () => void {
    return this.entries.register(tool)
  }

  include(registry: Pick<ToolRegistry, 'get' | 'getAll'>): () => void {
    return this.entries.include(registry)
  }

  get(name: string, scope?: ScopeKey): ToolDefinition | undefined {
    return this.entries.get(name, scope)
  }

  getAll(scope?: ScopeKey): readonly ToolDefinition[] {
    return this.entries.getAll(scope)
  }
```

`AgentToolRegistry` 在 native 基础上按 Agent 过滤：`set(agent, names)` 只改变该 Agent 的可见集合，未设置的 scope 在 `getAll` 中为空；unscoped 视图仍列出全部，因此 restriction / tool order 可以提前引用尚未对该 Agent 开放的条目。

**Evidence** `packages/core/tools/src/agent-tools.ts:16-33`

```ts
export class AgentToolRegistry extends NativeToolRegistry {
  private readonly added = new WeakMap<ScopeKey, ReadonlySet<string>>()

  constructor() {
    super('an Agent tool registry')
  }

  override get(name: string, scope?: ScopeKey): ToolDefinition | undefined {
    if (scope !== undefined && this.added.get(scope)?.has(name) !== true) return undefined
    return super.get(name, scope)
  }

  override getAll(scope?: ScopeKey): readonly ToolDefinition[] {
    const all = super.getAll(scope)
    if (scope === undefined) return all
    const names = this.added.get(scope)
    return names === undefined ? [] : all.filter(tool => names.has(tool.name))
  }
```

PTC root 则相反：`getAll()` 固定返回 `[run_code]`，其余注册和 inclusion 是 program bindings，不是模型直接条目。

**Evidence** `packages/core/tool-registry-ptc/src/index.ts:103-109`

```ts
  get(name: string): ToolDefinition | undefined {
    return name === this.entry.name ? this.entry : undefined
  }

  getAll(): readonly ToolDefinition[] {
    return [this.entry]
  }
```

### 2.5 `ToolStep`：一步之内的身份快照

模型 step 开始时，AgentLoop 用 `ToolStep.capture()` 捕获当前 root 的 `getAll(agent)`。step 内的直接调用和 PTC program 调用都只执行被声明的精确对象；`declares()` 用 `===` 比较，因此同名替换不会在同一 step 内生效。

**Evidence** `packages/core/tools/src/step.ts:30-32`

```ts
  static capture(tools: Pick<ToolRegistry, 'getAll'>, agent: Agent): ToolStep {
    return new ToolStep(agent, resolveToolList(tools.getAll(agent)))
  }
```

**Evidence** `packages/core/tools/src/step.ts:44-46`

```ts
  declares(definition: ToolDefinition): boolean {
    return this.entries.get(definition.name) === definition
  }
```

【判断】这是工具可用性“随 step 冻结”的核心：step 开始后新增或替换的工具不会改变正在生成中的模型可见 schema；被删除的已声明工具会让该 step 尚未开始的调用以 `UNKNOWN_TOOL` 失败。

## 3. 工具定义与输出契约

### 3.1 `ToolDefinition` 的边界

`ToolDefinition` 继承模型可见的 `ToolSchema`，再附加 host-only 字段：`output`、`execute`、`projectContent`、`finalizeContent`、`timeoutMs`、`environment`、`origin`、`resolveEnvironment`、`isConcurrencySafe`、`presentCall`、`presentResult`。模型请求只拿 allowlist 字段。

**Evidence** `packages/core/tools/src/contracts.ts:57-70`

```ts
export interface ToolDefinition extends ToolSchema {
  /** Mandatory canonical output declaration. */
  readonly output: ToolOutputDefinition
  /**
   * Run one accepted call and return only its canonical lossless-JSON value.
   * Async work must observe or forward `exec.signal` and settle only after its
   * owned work reaches quiescence. The executor preserves caller cancellation
   * through around-dispatch signal replacement and does not abandon this
   * promise, but it cannot hard-kill same-process code.
   * @param args - losslessly snapshotted, frozen model arguments.
   * @param exec - execution identity, cancellation signal, and context deferral.
   * @returns the canonical value declared by `output.schema`.
   */
  execute(args: unknown, exec: ToolRunContext): Promise<unknown>
```

**Evidence** `packages/core/tools/src/contracts.ts:18-26`

```ts
/** Tool-owned canonical output contract used after the body returns a JSON value. */
export interface ToolOutputDefinition {
  /** Raw supported JSON Schema enforced against every successful canonical value. */
  readonly schema: JsonSchemaNode
  /** Pure projection from validated arguments and value to Native/model content. */
  render(args: unknown, value: JsonValue): ContentBlock[]
  /** Pure replayable presentation projection for native and nested calls. */
  presentationMeta?(args: unknown, value: JsonValue): JsonValue
}
```

`projectToolSchema()` 是模型 schema 的唯一投影路径，只取 `name/description/parameters/deferLoading`。这就是 `execute`、`timeoutMs`、`isConcurrencySafe` 等绝不泄漏到 wire 的原因。

**Evidence** `packages/core/tools/src/schema.ts:647-652`

```ts
export function projectToolSchema(definition: ToolDefinition, detachParameters: boolean): ToolSchema {
  const { name, description, parameters, deferLoading } = definition
  const detached = detachParameters ? snapshotJsonValue(parameters) : parameters
  if (detached === undefined) throw new Error(`tool "${name}" parameters must be lossless JSON before schema projection`)
  return { name, description, parameters: detached, ...deferLoading === true ? { deferLoading } : {} }
}
```

注册时会验证 `output` 存在、`render` 是函数、`presentationMeta` 若存在也是函数、schema 属于受支持子集、`timeoutMs` 为正有限数，并拒绝保留名 `run_code`。

**Evidence** `packages/core/tools/src/entries.ts:40-58`

```ts
export function assertToolDefinition(definition: ToolDefinition): void {
  const name = definition.name
  const output = (definition as Partial<ToolDefinition>).output
  if (output === undefined || typeof output !== 'object'
    || typeof output.render !== 'function'
    || (output.presentationMeta !== undefined && typeof output.presentationMeta !== 'function')) {
    throw new TypeError(`tool "${name}" must declare output { schema, render, presentationMeta? }`)
  }
  assertSupportedJsonSchema(output.schema)
  const timeoutMs = definition.timeoutMs
  if (timeoutMs !== undefined && (!Number.isFinite(timeoutMs) || timeoutMs <= 0)) {
    throw new TypeError(`tool "${name}" timeoutMs must be a positive finite number`)
  }
  // Reserved unconditionally: any Agent may select a PTC root for itself, so a
  // name free under the deployment default would collide once a preset mounted one.
  if (name === RUN_CODE_NAME) {
    throw new Error(`tool name "${RUN_CODE_NAME}" is reserved for the PTC program entry and cannot be registered or shadowed`)
  }
}
```

### 3.2 `defineTool`：硬校验与软展示

`defineTool` 把 author-facing `ParameterSchemaSpec` / `ValueSchemaSpec` 编译成 raw JSON Schema，并让 `execute` 的入参、`render`/`presentationMeta` 的 value 获得 TypeScript 推断。执行路径对参数做硬校验：违规抛 `ToolArgsError('INVALID_ARGS')`。

**Evidence** `packages/core/tools/src/schema.ts:604-608`

```ts
    async execute(args: unknown, exec: ToolRunContext): Promise<JsonValue> {
      const violations = validate(args)
      if (violations.length > 0) throw new ToolArgsError(violations)
      return userExecute(args as InferArgs<S>, exec) as Promise<JsonValue>
    },
```

presenter 的校验是“软”的：因为 presenter 可能在 live streaming 和 session replay 中用旧 schema 的参数调用，参数不匹配时返回 `undefined` 走通用展示，而不是抛错。

**Evidence** `packages/core/tools/src/schema.ts:620-630`

```ts
  if (userPresentCall) {
    tool.presentCall = (args: unknown): ToolCallView | undefined => {
      if (validate(args).length > 0) return undefined
      return userPresentCall(args as InferArgs<S>)
    }
  }
  if (userPresentResult) {
    tool.presentResult = (args: unknown, result: ToolResult): ToolResultView | undefined => {
      if (validate(args).length > 0) return undefined
      return userPresentResult(args as InferArgs<S>, result)
    }
  }
```

【判断】`defineTool` 把“执行必须严格”和“展示必须容错”分成两条校验路径，这是 replay 能在 schema 演进后继续工作的关键。

## 4. Pipeline：阶段、policy 与结果

### 4.1 `prepare`

`prepare()` 的顺序是固定的：生成 execution、快照参数、解析 environment、`tools/pre-execute`、可选 approval、guards、再次检查取消、进入 dispatch。

**Evidence** `packages/core/tools/src/pipeline.ts:305-317`

```ts
  async prepare(input: ToolExecutionInput): Promise<ScheduledToolPreparation> {
    const created = this.createExecution(input)
    if (created.kind !== 'ready') return created
    const exec = created.exec
    if (this.callerCancelled(exec)) {
      return { kind: 'final-result', exec, result: toolAbortedBeforeDispatchResult() }
    }
    try {
      const carrier = scopeTarget(this.tools, exec.agent)
      const gate = await this.ctx.waterfall(
        carrier, 'tools/pre-execute', exec,
        () => Promise.resolve<PreToolDecision>({ kind: 'allow' }),
      )
```

guard 在任何 pre-execute allow 之后运行；guard 只能拒绝，不能把拒绝重新变成允许。

**Evidence** `packages/core/tools/src/pipeline.ts:328-344`

```ts
      const denial = decision.kind === 'allow' ? this.tools.checkGuards(exec) : decision
      if (denial !== undefined) {
        const { reason: denialReason, info: denialInfo } = denial
        return {
          kind: 'post-result',
          exec,
          result: this.materializeFinalResult({
            content: [{ type: 'text', text: `Error: ${denialReason}` }],
            isError: true,
            error: { message: denialReason, ...denialInfo === undefined ? {} : { info: denialInfo } },
          }),
        }
      }
      if (this.callerCancelled(exec)) {
        return { kind: 'post-result', exec, result: toolAbortedBeforeDispatchResult() }
      }
      return { kind: 'dispatch', exec }
```

**Evidence** `packages/core/tools/src/contracts.ts:509-517`

```ts
/**
 * A monotonic execution guard evaluated after every `tools/pre-execute`
 * listener and before the tool body. Returning a reason denies the call;
 * returning `undefined` leaves it unchanged. Because guards have no allow
 * result, listener ordering cannot turn a denial back into permission.
 * @param execution - the identity-protected call after extensible pre-execute policy completed.
 * @returns a final denial reason, a denial with structured error identity, or `undefined` to leave the call allowed.
 */
export type ToolGuard = (execution: Readonly<ToolExecution>) => string | ToolGuardDenial | undefined
```

`prepare` 的错误路径也重要：pre-execute 自身抛错会变成 `final-result`，即不经过 `tools/post-execute`；而 guard denial 和 approval denial 是 `post-result`，会进入 post-execute。

**Evidence** `packages/core/tools/src/pipeline.ts:345-347`

```ts
    } catch (error: unknown) {
      return { kind: 'final-result', exec, result: toolErrorResult(error) }
    }
```

### 4.2 参数快照

`createExecution()` 在任何 policy 之前完成参数快照。它先捕获 `finalizeContent` / `projectContent` 回调，再用 `snapshotJsonValue(exec.arguments)` 做一次无损 JSON detach，然后 `deepFreeze`。失败时参数为 `undefined`，直接返回 `final-result`，不进入 policy。

**Evidence** `packages/core/tools/src/pipeline.ts:204-217`

```ts
    // Capture callbacks before argument getters run; a refused call carries no definition, so none of its callbacks run.
    if (refusal !== undefined) visible = undefined
    let capturedFinalizer = visible?.finalizeContent?.bind(visible)
    const capturedProjector = visible?.projectContent?.bind(visible)
    let args: { readonly value: unknown } | { readonly error: unknown }
    try {
      const detached = snapshotJsonValue(exec.arguments)
      if (detached === undefined) {
        throw new TypeError('tool execution arguments must be losslessly JSON-serializable')
      }
      args = { value: deepFreeze(detached) }
    } catch (error: unknown) {
      args = { error }
    }
```

**Evidence** `packages/core/tools/src/pipeline.ts:253-257`

```ts
    if ('error' in args) {
      const execution: MutableToolRunContext = { ...base, arguments: undefined }
      this.contentFinalizers.set(execution, capturedFinalizer)
      return { kind: 'final-result', exec: execution, result: toolErrorResult(args.error) }
    }
```

【判断】这条边界保证 history、audit、UI、execution 看到的是同一份参数：参数 getter 只运行一次，之后任何 mutation 都不会影响已记录的调用。

batch 入口先把模型给的 raw JSON string 解析为对象；空串变成 `{}`，非法 JSON 原样保留为字符串，交给工具自己的参数诊断。

**Evidence** `packages/core/tools/src/batch.ts:98-106`

```ts
/** Parse model arguments, preserving invalid JSON as text and mapping empty input to `{}`. */
function parseArguments(raw: string): unknown {
  try {
    return raw ? JSON.parse(raw) : {}
  } catch (_error: unknown) {
    // Preserve malformed model input for tool-owned argument diagnostics.
    return raw
  }
}
```

### 4.3 `dispatch`

`dispatch()` 运行 `tools/execute` waterfall。wrapper 可以替换 `exec.signal`，但不能移除 caller signal；pipeline 在进入 body 前重新 fuse 回原始 caller signal。

**Evidence** `packages/core/tools/src/pipeline.ts:421-428`

```ts
  async dispatch(exec: ToolRunContext): Promise<ScheduledToolDispatch> {
    try {
      const mutableExec = exec as MutableToolRunContext
      const carrier = scopeTarget(this.tools, exec.agent)
      const result = await this.ctx.waterfall(
        carrier, 'tools/execute', mutableExec,
        () => this.dispatchToolBody(mutableExec),
      )
```

body 启动前再次确认：prepare 捕获的 definition 仍是 source 当前解析到的同一个对象；否则 `UNKNOWN_TOOL`。真正调用 body 时把 `state.bodyInvoked` 置 true，并在 body 返回后检查信号：如果已取消，即使 body 成功也转成 `ABORTED`。

**Evidence** `packages/core/tools/src/pipeline.ts:382-398`

```ts
    const wrapperSignal = exec.signal
    const fused = fuseToolSignals(state.callerSignal, wrapperSignal)
    const signal = fused.signal

    if (isAborted(signal)) {
      fused.dispose()
      return toolAbortedBeforeDispatchResult()
    }
    exec.signal = signal
    try {
      const tool = this.capturedDefinition(exec)
      state.bodyInvoked = true
      const returned = await tool.execute(exec.arguments, exec)
      const result = this.createSuccessResult(exec, tool, returned)
      return isAborted(signal)
        ? toolAbortedResult(result)
        : result
```

**Evidence** `packages/core/tools/src/pipeline.ts:130-145`

```ts
  private capturedDefinition(exec: ToolExecution): ToolDefinition {
    const definition = this.dispatchedDefinition(exec)
    if (this.lookup(exec, () => this.resolveExecution(exec)) !== definition) throw new ToolNotFoundError(exec.name)
    return definition
  }

  /**
   * The definition whose output contract a dispatched call's result follows. A
   * call that started keeps it even if its source withdraws the tool meanwhile.
   * @throws ToolNotFoundError when prepare captured no definition.
   */
  private dispatchedDefinition(exec: ToolExecution): ToolDefinition {
    const definition = exec.definition
    if (definition === undefined) throw new ToolNotFoundError(exec.name)
    return definition
  }
```

### 4.4 `complete` 与 post-execute

`complete()` 对 `post-result` 依次执行：`projectContent`（进入 post-execute 之前）→ `tools/post-execute` → 取消归一化 → `finish()`。`final-result` 跳过 post-execute，但仍会走 `finish()` 的 finalization。

**Evidence** `packages/core/tools/src/pipeline.ts:481-495`

```ts
    const { result } = outcome
    try {
      const project = this.contentProjectors.get(exec)
      this.contentProjectors.delete(exec)
      const content = project?.(exec, result)
      const projected = content === undefined
        ? result
        : this.markCanonical(exec, this.materializeFinalResult({ ...result, content }))
      const postResult = await this.postExecute(exec, projected)
      return this.finish(
        exec,
        this.callerCancelled(exec) && !postResult.isError
          ? this.cancellationResult(exec, postResult)
          : postResult,
      )
```

`post-execute` 的决策有三种：`accept` 保留结果（可换 content 或 value），`block` 把 corrective feedback 变成 `isError`。`value` 替换会重新走 `createSuccessResult`，因此重新验证 schema、重新 render；`content` 替换只改展示，不改 canonical value。

**Evidence** `packages/core/tools/src/pipeline.ts:622-639`

```ts
  private async postExecute(exec: ToolExecution, result: ToolExecutionResult): Promise<ToolExecutionResult> {
    const decision = await this.ctx.waterfall(
      scopeTarget(this.tools, exec.agent), 'tools/post-execute', exec, result,
      () => Promise.resolve<PostToolDecision>({ kind: 'accept' }),
    )
    const decisionContexts = decision.additionalContexts ?? []
    if (decision.kind === 'block') {
      const message = failureMessageFromContent(decision.feedback)
      return this.markCanonical(exec, {
        content: decision.feedback,
        isError: true,
        error: { message, ...decision.info === undefined ? {} : { info: decision.info } },
        ...decisionContexts.length > 0 ? { additionalContexts: decisionContexts } : {},
      })
    }
    if (Object.hasOwn(decision, 'content') && Object.hasOwn(decision, 'value')) {
      throw new TypeError('tools/post-execute accept decision cannot replace both value and content')
    }
```

【判断】`content` 替换被明确视为展示策略，不是保密策略：要隐藏 programmatic value 必须 `block` 或替换 `value`。

`finish()` 的 materialization 顺序是：候选结果 → JSON-safe 校验 → `finalizeContent` → 再 materialize → freeze → `notifyResult`。任何一步失败都会降级成 `isError` 结果，但仍会调用 finalizer。

**Evidence** `packages/core/tools/src/pipeline.ts:509-524`

```ts
  private finish(exec: ToolRunContext, result: ToolExecutionResult): ToolExecutionResult {
    let materializedResult: ToolExecutionResult
    try {
      materializedResult = this.materializeFinalResult(result)
    } catch (error: unknown) {
      materializedResult = this.materializeFinalResult(toolErrorResult(error))
    }
    let finalResult: ToolExecutionResult
    try {
      finalResult = this.materializeFinalResult(this.applyFinalContent(exec, materializedResult))
    } catch (error: unknown) {
      finalResult = this.materializeFinalResult(toolErrorResult(error))
    }
    this.notifyResult(exec, finalResult)
    return finalResult
  }
```

`notifyResult` 冻结 execution，分发给 `tools/result` observer，并把 observer 的同步异常或异步 rejection 都降级为 warning。observer 不能改变结果。

**Evidence** `packages/core/tools/src/pipeline.ts:535-545`

```ts
  private notifyResult(exec: ToolExecution, result: ToolExecutionResult): void {
    // Freeze the registry's live object before observers receive its readonly
    // WeakMap-keyable view.
    Object.freeze(exec)
    const { name: toolName, callId } = exec
    const reportFailure = (error: unknown): void => {
      this.ctx.logger.warn(`tool "${toolName}" (${callId}): tools/result observer failed: ${errorMessage(error)}`)
    }
    const callbacks = this.ctx.events.dispatch('emit', [
      scopeTarget(this.tools, exec.agent), 'tools/result', exec, result,
    ])
```

### 4.5 结果与错误

结果是一个 discriminated union：成功带 `value` 和 `content`，失败带 `error` 且绝不带成功 value。

**Evidence** `packages/core/tools/src/contracts.ts:445-456`

```ts
/** Successful canonical tool execution, including its Native/model projection. */
export interface ToolExecutionSuccess {
  readonly isError: false
  /** Execution-local canonical value; deliberately omitted from durable events. */
  readonly value: JsonValue
  readonly content: ContentBlock[]
  readonly error?: never
  readonly meta?: JsonValue
  readonly additionalContexts?: UserMessage[]
  /** The agent loop stops after committing this successful result batch. */
  readonly concludesTurn?: true
}
```

**Evidence** `packages/core/tools/src/contracts.ts:458-470`

```ts
/** Failed canonical tool execution; failures never carry a successful value. */
export interface ToolExecutionFailure {
  readonly isError: true
  readonly error: ToolFailure
  readonly value?: never
  readonly content: ContentBlock[]
  readonly meta?: JsonValue
  readonly additionalContexts?: UserMessage[]
  readonly concludesTurn?: never
}

/** The discriminated, execution-local outcome of one tool call. */
export type ToolExecutionResult = ToolExecutionSuccess | ToolExecutionFailure
```

成功结果在 `createSuccessResult()` 中完成：快照 body value → 验证 `output.schema` → freeze → `render` → snapshot content → 可选 `presentationMeta`。

**Evidence** `packages/core/tools/src/pipeline.ts:671-682`

```ts
  private createSuccessResult(exec: ToolExecution, tool: ToolDefinition, candidate: unknown): ToolExecutionSuccess {
    const detached = snapshotToolValue(tool.name, candidate)
    const violations = validateJsonSchemaValue(tool.output.schema, detached, 'value')
    if (violations.length > 0) throw new ToolOutputError(tool.name, violations)
    const value = deepFreeze(detached)
    let rendered: ContentBlock[]
    try {
      rendered = tool.output.render(exec.arguments, value)
    } catch (error: unknown) {
      throw projectionError(tool.name, 'render', error)
    }
    const content = snapshotProjection(tool.name, 'render', rendered)
```

错误身份只从 `HarnessError` 的 `name`/`code` 提取；其他 thrown value 只有 message，没有 `info`。

**Evidence** `packages/core/tools/src/pipeline.ts:789-796`

```ts
/** Structured `{ name, code }` for a thrown HarnessError, else undefined. */
function errorInfo(error: unknown): ToolErrorInfo | undefined {
  try {
    return error instanceof HarnessError ? { name: error.name, code: error.code } : undefined
  } catch {
    return undefined
  }
}
```

### 4.6 timeout 与取消

`timeoutMs` 是协作式预算。`timeout-policy` 作为 `tools/execute` wrapper 读取 `exec.definition.timeoutMs`，替换 `exec.signal` 为带 deadline 的派生信号，委托 `next()`，然后只在本插件自己的 deadline 触发时把结果替换为 `TOOL_TIMEOUT`。

**Evidence** `packages/guard/timeout-policy/src/index.ts:56-75`

```ts
  ctx.on('tools/execute', async (exec, next): Promise<ToolExecutionResult> => {
    const timeoutMs = exec.definition?.timeoutMs
    // A tool that declares no budget: no deadline, delegate unchanged.
    if (timeoutMs === undefined) return next()

    using d = deadline(exec.signal, timeoutMs, TOOL_TIMEOUT)
    // Swap the derived deadline onto exec for dispatch, then restore the
    // caller's own signal so post-execute listeners never see this plugin's
    // (possibly already-aborted) timeout signal.
    const upstream = exec.signal
    exec.signal = d.signal
    try {
      const result = await next()
      // If OUR timer fired (scoped by code — a nested outer deadline reads as
      // undefined here), the tool/capability saw the abort and reached
      // quiescence; replace whatever it returned (its own abort result) with the
      // structured TOOL_TIMEOUT the model sees.
      if (timeoutOf(d.signal, TOOL_TIMEOUT) !== undefined) {
        return toolTimeoutResult(timeoutMs)
      }
```

`timeoutMs` 永不进入模型请求 schema；声明它等于承诺 body 会 forward `exec.signal` 并能在 abort 后到达 quiescence。

**Evidence** `packages/core/tools/src/contracts.ts:93-100`

```ts
  /**
   * Cooperative tool-call timeout budget in milliseconds. Omit for no deadline.
   * Enforced by `@deepseek-ai/dsh-tool-call-timeout-policy` (a `tools/execute` wrapper); it
   * is NEVER sent to the model — `projectToolSchema()` keeps only name/description/
   * parameters. Declaring it asserts this tool forwards `exec.signal` to a
   * cooperative implementation that can reach quiescence when the signal aborts.
   */
  timeoutMs?: number
```

取消语义在 `dispatchToolBody()` 中统一：caller signal 与 wrapper signal fuse；body 启动后即使 caller abort，也等 body 返回/抛错；然后按 `bodyInvoked` 选择 canonical result。

**Evidence** `packages/core/tools/src/pipeline.ts:358-366`

```ts
  /** Canonical cancellation outcome selected by whether the tool body started. */
  private cancellationResult(exec: ToolRunContext, prior?: ToolExecutionResult): ToolExecutionResult {
    const state = this.cancellationStates.get(exec)
    /* v8 ignore next -- only registry-minted executions reach the staged scheduler methods */
    if (state === undefined) throw new Error('tool registry scheduler invariant violated: missing cancellation state')
    return state.bodyInvoked
      ? toolAbortedResult(prior)
      : toolAbortedBeforeDispatchResult(prior)
  }
```

两个 canonical code：

**Evidence** `packages/core/tools/src/contracts.ts:369-373`

```ts
/** Canonical error code for cancellation after a tool body was invoked. */
export const TOOL_ABORTED = 'ABORTED'

/** Canonical error code for cancellation before a tool body was invoked. */
export const TOOL_ABORTED_BEFORE_DISPATCH = 'ABORTED_BEFORE_DISPATCH'
```

【判断】这不是“硬 kill”：同进程 JS 无法被强制终止。DSH 的保证是“不抛弃已启动的 promise”，先 drain，再标记结果；代价是取消可能等待一个不合作的工具。

## 5. Batch：并行、独占屏障与模型顺序

### 5.1 分类与分组

`executeToolBatch()` 把每个 `ToolCallBlock` 解析成 `ToolExecutionInput`，然后从头扫描：当前调用是 `parallel` 时把后续所有调用作为一个候选 group；是 `exclusive` 时 group 只有它自己。

**Evidence** `packages/core/tools/src/batch.ts:74-91`

```ts
    let next = 0
    let concluded = false
    while (next < planned.length) {
      // Commit before classifying again so registry changes affect unstarted calls.
      // oxlint-disable-next-line typescript/no-non-null-assertion -- bounded by the loop condition
      const first = planned[next]!
      const mode = pipeline.executionMode(first.exec).kind
      const group = mode === 'parallel' ? planned.slice(next) : [first]
      const outcome = await runGroup(
        pipeline, settlement, maxParallelToolCalls ?? DEFAULT_MAX_PARALLEL_TOOL_CALLS, group, mode, signal,
      )
      next += outcome.consumed
      concluded ||= outcome.concluded
      if (outcome.aborted) {
        for (const call of planned.slice(next)) settlement.skip(call.block)
        return settlement.result(concluded)
      }
    }
```

`executionMode()` 的 fail-closed 规则：lookup 失败、没有 `isConcurrencySafe`、返回非 exact `true`，全部 `exclusive`。

**Evidence** `packages/core/tools/src/pipeline.ts:170-180`

```ts
  executionMode(exec: ToolExecutionInput): ToolExecutionMode {
    try {
      const tool = this.resolveExecution(exec)
      if (!tool?.isConcurrencySafe) return { kind: 'exclusive' }
      const concurrencySafe: unknown = tool.isConcurrencySafe(exec.arguments)
      return concurrencySafe === true ? { kind: 'parallel' } : { kind: 'exclusive' }
    } catch {
      // Preparation repeats the lookup and settles the call with its failure.
      return { kind: 'exclusive' }
    }
  }
```

### 5.2 rolling pool、reclassification 与独占屏障

`runGroup()` 用 `maxParallelToolCalls` 限制同时在飞的并行调用数，默认 10。每次开始下一个调用之前，如果当前 group 是 parallel，会重新读一次 `executionMode()`；如果它已变成 exclusive，就停止填充，让当前池 drain，然后回到外层把它当成新的 barrier。

**Evidence** `packages/core/tools/src/batch.ts:186-201`

```ts
  const fillPool = async (): Promise<void> => {
    while (!aborted && nextToStart < group.length && inFlight.size < maxParallelToolCalls) {
      // Re-read later modes after ordered commits so registry changes can create a barrier.
      // oxlint-disable-next-line typescript/no-non-null-assertion -- bounded by the loop condition
      const nextCall = group[nextToStart]!
      if (nextToStart > 0 && mode === 'parallel'
        && pipeline.executionMode(nextCall.exec).kind !== 'parallel') break
      await startCall(nextToStart)
      nextToStart++
      throwSchedulerFailure()
      await commitReady()
      throwSchedulerFailure()
      // Abort may arrive while pre-execute awaits.
      if (signal.aborted) aborted = true
    }
  }
```

【判断】`maxParallelToolCalls` 只限制 concurrency-safe 调用；exclusive 调用永远单独运行，并且其 barrier 覆盖到 `complete()`（包括 post-execute）结束，而不只是 body 返回。

### 5.3 模型顺序提交

尽管 dispatch 可以重叠，`commitReady()` 只从 `committed` 这个连续游标开始提交；只有当前模型位置的 slot 已 settle，才调用 `pipeline.complete()` 并写入 settlement。因此 policy、结果、additionalContexts 都严格按模型调用顺序出现。

**Evidence** `packages/core/tools/src/batch.ts:139-150`

```ts
  const commitReady = async (): Promise<void> => {
    while (committed < group.length) {
      const slot = slots[committed]
      if (slot === undefined) break
      const call = group[committed]
      const result = await pipeline.complete(slot.exec, slot)
      // oxlint-disable-next-line typescript/no-non-null-assertion -- bounded index
      settlement.commit(call!.block, result, callSeqs[committed])
      concluded ||= result.concludesTurn === true
      committed++
    }
  }
```

### 5.4 abort 与 scheduler failure

abort 时，已经启动的调用先 drain 并提交；尚未启动的每个调用都会收到一个合成的 `ABORTED_BEFORE_DISPATCH` 结果，并按模型顺序写入 `tool/call`/`tool/result`，保证 replay 仍有配对记录。

**Evidence** `packages/core/tools/src/batch.ts:225-233`

```ts
  if (aborted) {
    // Started calls and accepted context settle first; every remaining model
    // call then receives an ordered synthetic result before the turn aborts.
    for (const call of group.slice(started)) settlement.skip(call.block)
    return { consumed: group.length, aborted: true, concluded }
  }
  /* v8 ignore next -- unreachable: a non-aborted group commits every started call */
  if (committed !== started) throw new Error('tool-call scheduler: uncommitted settled calls')
  return { consumed: started, aborted: false, concluded }
```

**Evidence** `packages/core/tools/src/batch.ts:271-280`

```ts
  skip(block: ToolCallBlock): void {
    this.commit(block, {
      content: [{ type: 'text', text: 'Error: tool call aborted before dispatch' }],
      isError: true,
      error: {
        message: 'tool call aborted before dispatch',
        info: { name: 'AbortError', code: TOOL_ABORTED_BEFORE_DISPATCH },
      },
    }, this.start(block))
  }
```

内部 scheduler failure 不同：`runGroup` 会停止新 dispatch，drain 已启动的 promise，然后抛出；`executeToolBatch` 包装成 `ToolBatchExecutionError`，只携带已经 commit 的 partial results/contexts。已 start 但未 commit 的调用可能留下 `tool/call` 而没有对应 `tool/result`，这是上层必须修复的边界。

**Evidence** `packages/core/tools/src/batch.ts:206-223`

```ts
  try {
    await fillPool()
    while (inFlight.size > 0) {
      const settledIndex = await Promise.race(inFlight.values())
      inFlight.delete(settledIndex)
      throwSchedulerFailure()
      await commitReady()
      throwSchedulerFailure()
      // Abort may arrive while a tool or ordered commit awaits.

      if (signal.aborted) aborted = true
      await fillPool()
    }
  } catch (error: unknown) {
    schedulerFailure ??= { error }
    await Promise.allSettled(inFlight.values())
    throw schedulerFailure.error
  }
```

**Evidence** `packages/core/tools/src/registry.ts:97-103`

```ts
/** A drained batch failed internally; only the included results are committed. */
export class ToolBatchExecutionError extends Error {
  constructor(cause: unknown, readonly partial: ToolBatchResult) {
    super('Tool batch execution failed', { cause })
    this.name = 'ToolBatchExecutionError'
  }
}
```

AgentLoop 对 `ToolBatchExecutionError` 的处理是：先把 partial 的 `additionalContexts` 放进下一步 inbox，再抛出 `error.cause`。它不会伪造缺失结果。

**Evidence** `packages/core/agent-loop/src/agent.ts:580-586`

```ts
        } catch (error: unknown) {
          if (!(error instanceof ToolBatchExecutionError)) throw error
          for (const context of error.partial.additionalContexts) {
            this.inbox.splice('next-step', this.inbox.nextStep.length, 0, [context])
          }
          throw error.cause
        }
```

## 6. PTC：一个 entry，多个 binding

### 6.1 可见性与 step pinning

PTC registry 对模型只暴露一个 program entry（root 使用 `run_code`）。`binding` 解析时会先看当前 binding 是否仍是该 `ToolStep` 首次查询时 pin 住的对象；不是则返回 undefined，最终表现为 `UNKNOWN_TOOL`。

**Evidence** `packages/core/tool-registry-ptc/src/index.ts:196-209`

```ts
  private binding(name: string, scope: ScopeKey | undefined, toolStep: ToolStep | undefined): ToolDefinition | undefined {
    const current = this.bindingEntries.get(name, scope)
    if (current === undefined || toolStep === undefined) return current
    return this.declaredBindings(toolStep).get(name) === current ? current : undefined
  }

  private declaredBindings(toolStep: ToolStep): ReadonlyMap<string, ToolDefinition> {
    let declared = this.stepBindings.get(toolStep)
    if (declared === undefined) {
      declared = new Map(this.bindingEntries.resolveAll(toolStep.agent).map(definition => [definition.name, definition]))
      this.stepBindings.set(toolStep, declared)
    }
    return declared
  }
```

模型直调 binding 会在 `ctx.tools.execute()` 的 `reject` 钩子被拒：`root.get(name)` 找不到，但 `registered(name)` 存在，于是抛 `ToolNotFoundError`，message 列出该 step 可直调的 entry。这个拒绝发生在 policy 之前。

**Evidence** `packages/core/tools/src/index.ts:563-573`

```ts
      reject: (exec) => {
        // Only a registered tool the root does not offer directly, such as a program binding, is refused.
        if (this.callRoot(() => root.get(exec.name, exec.agent)) !== undefined) return undefined
        if (this.registered(exec.name, exec.agent) === undefined) return undefined
        // A step's declarations count only while the batch's root still offers them,
        // so a root replaced during the step cannot name the refused tool.
        const callable = exec.toolStep === undefined
          ? this.callRoot(() => root.getAll(exec.agent))
          : exec.toolStep.declarations.filter(entry => this.callRoot(() => root.get(entry.name, exec.agent)) === entry)
        return new ToolNotFoundError(exec.name, [...new Set(callable.map(entry => entry.name))])
      },
```

### 6.2 嵌套调度的顺序契约

program 内的 tool call 走同一个 `ToolExecutionPipeline`，但由 PTC 自己的 driver lane 调度。源码注释明确它遵循 native loop 的顺序：所有有序阶段都在一条 lane 内串行；只有 around-dispatch/body 重叠；结果按 submission order commit。

**Evidence** `packages/core/tool-registry-ptc/src/ptc.ts:424-438`

```ts
        // The per-run scheduler uses the registry's staged interface and follows
        // the same concurrency rules as the native loop. It also follows the
        // native loop's SEQUENCING: every ordered stage (the dispatch-start
        // append, prepare = pre-execute/guards, complete = post-execute,
        // context deferral, the settle append) runs inside ONE driver lane, so
        // ordered policy stages never overlap each other and only the
        // around-dispatch/body stage runs concurrently. Starts are strictly
        // submission-ordered; results commit in submission order through the
        // head-of-line cursor. Consecutive parallel-classified calls overlap up
        // to maxParallel; an exclusive call waits for the pool to drain, runs
        // alone, and holds its barrier until its COMMIT (post-execute included)
        // completes, exactly like a native exclusive group. Classification is
        // re-read via executionMode() immediately before each start (a registry
        // mutation while queued can flip a call exclusive), matching the native
        // scheduler's lazy reclassification.
```

### 6.3 调用预算、参数双快照与 dispatch 日志

PTC 的调用预算是 timeout-based：`maxSubCalls = floor(timeoutMs / 60000 * maxSubCallsPerMinute)`；没有 timeout 时无限。计数发生在验证和排队之前，因此重复失败的调用也会消耗预算。

**Evidence** `packages/core/tool-registry-ptc/src/ptc.ts:552-558`

```ts
          // Count before validation and queuing so repeated failed calls also exhaust the allowance.
          const n = ++toolCallAttempts
          if (n > maxSubCalls) {
            const error = new ToolCallLimitExceededError(maxSubCalls, n, maxSubCallsPerMinute, toolName)
            runController.abort(error)
            throw error
          }
```

**Evidence** `packages/core/tool-registry-ptc/src/ptc.ts:782-783`

```ts
            maxSubCalls = spec.timeoutMs === null ? Infinity
              : Math.floor(spec.timeoutMs / 60_000 * maxSubCallsPerMinute)
```

参数进入 program 前做两次无损 JSON 快照：`dispatched` 给工具，`logged` 给 durable `tool/ptc-dispatch`。两者字节相同但是独立对象，工具 mutation 不会污染日志。

**Evidence** `packages/core/tool-registry-ptc/src/ptc.ts:143-159`

```ts
function jsonNormalizeArgs(value: unknown): { dispatched: unknown; logged: unknown } {
  let snapshot: JsonValue | undefined
  try {
    snapshot = snapshotJsonValue(value) as JsonValue | undefined
  } catch (error: unknown) {
    throw new Error(`tool arguments must be lossless JSON: ${error instanceof Error ? error.message : String(error)}`)
  }
  if (snapshot === undefined) {
    throw new Error('tool arguments must be lossless JSON (call the tool with an arguments object, e.g. `{}`)')
  }
  const logged = snapshotJsonValue(snapshot)
  /* v8 ignore next -- snapshot is already a detached lossless JSON value. */
  if (logged === undefined) {
    throw new Error('tool arguments could not be detached for durable logging')
  }
  return { dispatched: snapshot, logged }
}
```

嵌套调用使用 `parent: { token, environment }` 关联外层 execution，并继承外层 environment；`rootCallId` 一路传播。

**Evidence** `packages/core/tool-registry-ptc/src/ptc.ts:568-579`

```ts
          const input = {
            callId: subCallId,
            rootCallId: exec.rootCallId,
            name,
            schema,
            arguments: normalized.dispatched,
            ...exec.agent ? { agent: exec.agent } : {},
            ...exec.toolStep !== undefined ? { toolStep: exec.toolStep } : {},
            // The token keeps correlation; the target travels with it so the child inherits the parent's host and directory.
            parent: { token: exec.token, environment: exec.environment },
            signal: AbortSignal.any([toolSignal, controller.signal]),
          }
```

每个 settled sub-dispatch 写 `tool/ptc-dispatch`，包含 root/parent/sub call id、name、独立 logged 参数、isError、可选 error info、content 和 meta。`tools/ptc-dispatch-log` waterfall 只能改 durable content 副本，不能改 program 收到的 value 或模型可见的 outer result。

**Evidence** `packages/core/tool-registry-ptc/src/ptc.ts:610-623`

```ts
                agent.session.append('tool/ptc-dispatch', {
                  rootCallId: exec.rootCallId,
                  parentCallId: exec.callId,
                  subCallId,
                  name,
                  // The SIBLING parse of the dispatched value: byte-identical JSON,
                  // but a separate object — a tool mutating its args cannot desync
                  // this record from what it actually received.
                  arguments: normalized.logged,
                  isError: result.isError,
                  ...result.error?.info === undefined ? {} : { error: result.error.info },
                  content: logged,
                  ...result.meta === undefined ? {} : { meta: result.meta },
                })
```

## 7. Presentation 与 replay

### 7.1 展示词汇

`presentCall` / `presentResult` 返回 provider-neutral 的 `card`-tagged render intent。`ToolCallView` 有 generic / terminal / diff；`ToolResultView` 有 generic / terminal / diff / search / read / web。UI bridge 只 switch `card`，不按工具名特判。

**Evidence** `packages/core/tools/src/presentation.ts:42-46`

```ts
/**
 * Provider-neutral pending-call presentation. Tools declare one tagged intent;
 * UI bridges map it without special-casing tool names.
 */
export type ToolCallView = GenericCallView | TerminalCallView | DiffCallView
```

**Evidence** `packages/core/tools/src/presentation.ts:132-140`

```ts
/**
 * How a tool wants the COMPLETED call shown — the *result* state, after `execute`
 * returns. A `card`-tagged union mirroring {@link ToolCallView}: a UI switches on
 * `card`. Lets the tool reformat its result for a UI distinctly from the
 * model-facing text it returned from `execute`. Returned by
 * `ToolDefinition.presentResult`; omitting the method keeps the pending
 * title and renders the raw result content.
 */
export type ToolResultView = GenericResultView | TerminalResultView | DiffResultView | SearchResultView | ReadResultView | WebResultView
```

### 7.2 replay 的数据契约

presenter 必须纯、无副作用，因为同一个 presenter 既服务 live streaming，也服务 session-log replay；`presentCall` 只能依赖 `args`，`presentResult` 依赖 `args` 和 durable `ToolResult`。`ToolResult.meta` 是 `output.presentationMeta` 持久化后的私有展示 payload。

**Evidence** `packages/core/tools/src/contracts.ts:155-172`

```ts
  /**
   * Optional: how to present the PENDING state of one call in a UI, derived from
   * the call's `args` (parsed arguments, `unknown` — the tool validates/narrows
   * its own input). Returns a {@link ToolCallView} (a `card`-tagged render intent),
   * or `undefined` (or omit the method) to fall back to a generic presentation
   * (title = tool name, raw args as input). Pure and side-effect-free: a UI may
   * call it during live streaming AND a session-log replay, so it must depend
   * only on `args`.
   */
  presentCall?(args: unknown): ToolCallView | undefined
  /**
   * Optional: how to present the COMPLETED state, given the same `args` and the
   * durable result projection (`content`, failure state, and optional `meta`). Returns a
   * {@link ToolResultView}, or `undefined` (or omit the method) to keep the
   * pending title and render the raw result content. Pure and side-effect-free
   * for the same replay reason.
   */
  presentResult?(args: unknown, result: ToolResult): ToolResultView | undefined
```

**Evidence** `packages/core/tools/src/contracts.ts:193-205`

```ts
export interface ToolResult {
  /** The final model-facing content (or the rendered error text on failure). */
  content: ContentBlock[]
  /** Whether the call failed. */
  isError: boolean
  /**
   * The tool-private presentation payload projected by its output declaration.
   * It is persisted on `tool/result` or `tool/ptc-dispatch` for Host presenters
   * and Client renderers to narrow independently. Absent when the tool
   * declared no projector.
   */
  meta?: JsonValue
}
```

durable `tool/result` 只保存 content、错误身份和 meta；canonical `value` 不进事件。因此 replay 能重建展示，但不能重建工具的中间值。

**Evidence** `packages/core/session/src/types.ts:367-377`

```ts
  'tool/result': {
    turn: number
    step: number
    message: ToolResultMessage
    /**
     * Optional failure identity and raw user-facing reason, outside model content;
     * allowed only when the message has `isError: true`.
     */
    error?: { name: string; code: string; reason?: string }
    meta?: JsonValue
  }
```

### 7.3 `agent-tool-presentation` 的真实角色

这个包没有 presentation 逻辑。它只是兼容旧配置的 shim：`mode: 'native'` 挂 `NativeToolRegistry`，`mode: 'ptc'` 挂 `PtcToolRegistry`，并且整体标记为 deprecated。

**Evidence** `packages/core/agent-tool-presentation/src/index.ts:1-5`

```ts
/**
 * Select built-in tool execution for every Agent in the mounting scope.
 * @module
 * @deprecated Mount @deepseek-ai/dsh-tool-registry-native or @deepseek-ai/dsh-tool-registry-ptc directly.
 */
```

**Evidence** `packages/core/agent-tool-presentation/src/index.ts:52-54`

```ts
export function apply(ctx: Context, config: Config): void {
  ctx.plugin(config.mode === 'native' ? NativeToolRegistry : PtcToolRegistry)
}
```

【判断】把 `agent-tool-presentation` 当作“UI 展示层”会看错边界：真正的展示词汇在 `tools/presentation.ts` 和 `ToolDefinition.presentCall/presentResult`，而这个包只决定工具以 native 还是 PTC 形式呈现给模型。

## 8. Harness 依赖的不变量

1. **一次调用一个 result，按模型顺序。** 正常路径每个 input call 都有 result；abort 路径给未启动调用合成 `ABORTED_BEFORE_DISPATCH`；只有 scheduler failure 会留下需要上层修复的缺口。
2. **参数不可变。** 参数在 policy 之前无损 detach + freeze；policy/body/observer 共享同一份值。
3. **definition 身份固定。** prepare 捕获的 definition 是 dispatch 的目标；同名替换在 dispatch 时变成 `UNKNOWN_TOOL`。
4. **policy 顺序固定。** pre-execute → approval → guards → execute wrapper → body → post-execute → finalize → result observer。
5. **拒绝不进入 policy。** registry 的 `reject`（例如 PTC program-only binding）在 pre-execute 之前结算，且不运行 definition callbacks。
6. **并行 fail-closed。** 只有 exact `true` 才 parallel；未知和异常都 exclusive。
7. **独占 barrier 覆盖 commit。** 不仅是 body，还包括 post-execute 和结果提交。
8. **取消不抛弃已启动 body。** 先 drain 到 quiescence，再选择 `ABORTED` / `ABORTED_BEFORE_DISPATCH`。
9. **timeout 是协作式。** wrapper 只替换 signal 并映射自己的 deadline；不硬 kill，不误认外层 deadline。
10. **成功值必须满足 output schema。** body 返回值、post-execute 替换 value、wrapper 返回 success 都会重新验证和 render。
11. **结果可持久化。** 进入 `tools/result` 前 result 已 JSON-safe 且 deep-frozen；`value` 只留在 execution-local。
12. **replay 只依赖持久化数据。** `presentCall` 只看 args，`presentResult` 只看 args + content/isError/meta；presenter 不得有副作用或抛错。

## 9. 限制与未决问题

- 同进程工具无法被硬杀；不合作遵守 `exec.signal` 的工具会让取消等待到它自己结束。这是 `timeoutMs` 要求“cooperative implementation”的原因。
- scheduler failure 的 partial batch 不保证每个已 start 的调用都有 `tool/result`；`ToolBatchExecutionError` 把修复责任交给上层。
- `ToolRestriction` 只过滤继承条目；如果要在本层隐藏自己注册的工具，必须不注册或换 scope，而不是 `deny` 自己的名字。
- PTC 的 program 输出只有外层 `run_code` result 进入模型历史；嵌套 `tool/ptc-dispatch` 仅用于审计/回放。
- `defineTool` 的 presenter 软校验会让旧 schema 的 replay 参数退化为 generic card；这是有意的兼容性，不是 bug。

## Files read

- `packages/core/tools/src/registry.ts`
- `packages/core/tools/src/pipeline.ts`
- `packages/core/tools/src/batch.ts`
- `packages/core/tools/src/step.ts`
- `packages/core/tools/src/contracts.ts`
- `packages/core/tools/src/entries.ts`
- `packages/core/tools/src/native-registry.ts`
- `packages/core/tools/src/presentation.ts`
- `packages/core/tools/src/schema.ts`
- `packages/core/tools/src/json-schema.ts`
- `packages/core/tools/src/index.ts`
- `packages/core/tools/src/agent-tools.ts`
- `packages/core/tools/src/events.ts`
- `packages/core/tools/src/error-codes.ts`（仅用于确认 approval code，未单独引用）
- `packages/core/tool-registry-native/src/index.ts`
- `packages/core/tool-registry-ptc/src/index.ts`
- `packages/core/tool-registry-ptc/src/ptc.ts`
- `packages/core/tool-registry-ptc/src/ptc-calls.ts`
- `packages/core/tool-registry-ptc/src/config.ts`
- `packages/core/tool-registry-ptc/src/errors.ts`（未单独引用）
- `packages/core/tool-registry-ptc/src/types.ts`、`runtime-types.ts`（未单独引用）
- `packages/core/agent-tool-presentation/src/index.ts`
- `packages/core/scope/src/index.ts`（scope chain 语义）
- `packages/core/agent-loop/src/agent.ts`（batch error / retry 连接处）
- `packages/guard/timeout-policy/src/index.ts`
- `packages/util/values/src/index.ts`（`snapshotJsonValue` / `deepFreeze`）
- `packages/core/session/src/types.ts`（`tool/result` 持久化字段）
- `docs/subsystems/tools.md`（orientation）
