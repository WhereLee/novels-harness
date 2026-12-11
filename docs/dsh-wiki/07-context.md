# 07 · Context：prompt 装配、动态上下文与 token 预算

> 本页回答：system prompt 的 section/context/tool/variable 如何进入一次请求；system message 的增量 admission 与 compaction 后的 rebuild 如何工作；runtime context 与外部 context 插件如何注入消息；token-meter 如何给上下文定价，以及真正的预算阈值在哪里。AgentLoop 的 turn/step 与请求流程见 [05-agent-loop](05-agent-loop.md)，压缩事务见 [08-compaction](08-compaction.md)。

## 1. 结论摘要

| # | 结论 | 正文证据 |
|---|---|---|
| 1 | System prompt 不是一段静态字符串，而是 scoped 的有序 section 注册表；assembly 合并 global 与当前 scope，靠 `order` 与 name 排序，`complete` section 会覆盖 waterfall 之后的全部内容。 | §2.1、§2.4 |
| 2 | 一次 assembly 同时产出 sections、contexts、variables 和 tools；tool schemas 由独立的 provider 提供并做 canonical order，不写入 system prompt 文本。 | §2.3 |
| 3 | system prompt 的变更以 `system/message` 增量 admission 写入；committed sections 由 Session 投影折叠，compaction 后置 `needsRebuild`，下一次 assembly 写完整 reset。 | §3 |
| 4 | `PromptContext` 是动态 runtime context，最终物化为 durable user-role snapshot；loop 在 step 内只刷新 contexts，section/tool/variable 保留已接受的 assembly。 | §4.1、§4.3 |
| 5 | `agent-instructions`、`time-context`、`session-reference` 不注册 system section，而是通过 `agent/pre-step` 注入带自身 `source.kind` 的 user message；它们与 loop 拥有的 `runtime-context` snapshot 是两条不同通道。 | §4.4 |
| 6 | `tokenMeter.measure()` 用 provider usage 作 anchor，否则用固定 4 chars/token 的启发式完整估价；`contextPressure()` 只是展示值，不是 gating 输入。 | §5.1、§5.2 |
| 7 | 真正的 context budget 策略在 `compaction-basic`：`thresholdTokens = min(window*ratio, window - reservedCompletion - headroom)`，并按保留比例选择可压缩的最近尾部；prompt assembly 本身不做截断。 | §5.4 |

## 2. Prompt assembly：sections、contexts、tools、variables

### 2.1 Section 注册表与顺序

`PromptSection` 是一个命名的、带 `order` 的贡献。注册通过 `ctx.systemPrompt.section()` 完成；同一个 name 在最近 scope、该 scope 内最新注册的定义获胜。`complete: true` 表示“这是完整 system prompt”，assembly 仍会跑 waterfall 以解析 tools/contexts/variables，但最后会把这个 section 恢复为唯一 section。

**Evidence** `packages/core/system-prompt/src/index.ts:84-100`

```ts
  /**
   * Treat this contribution as the complete system prompt. Assembly still
   * runs the cooperative waterfall so tools, contexts, and variables can be
   * resolved, then restores this exact section as the sole prompt section.
   * Admission appends prospective supersession notices on entry, changes,
   * and exit; earlier messages retain their positions until compaction.
   * More than one effective complete section makes assembly fail.
   */
  readonly complete?: boolean
  /** Optional trimmed notice before changed text; blank text suppresses this notice. */
  readonly replacement?: string
  /**
   * Literal notice, nonempty after trimming, sent when no visible registration remains
   * to Sessions that previously admitted this name. The last disposed definition captured
   * by the Session supplies the notice; omission uses a notice naming the section.
   * A remaining or newly registered definition is compared as ordinary source text.
   */
```

section 的顺序由集中常量分配。下面只是前几个位置；完整表覆盖 harness identity、persona、tool guidance、MCP、structured output 等，底部是 deployment persona suffix。数值越小越靠前，同 `order` 再按 name 的 code-unit 顺序。

**Evidence** `packages/core/system-prompt/src/index.ts:191-203`

```ts
const SECTION_ORDERS = {
  HARNESS_IDENTITY: -1000,
  DEPLOYMENT_PERSONA_PREFIX: 0,
  PLAN_POLICY: 500,
  TEAM_POLICY: 600,
  PTC_ONLY: 800,
  FILE_REFERENCE: 900,
  TOOL_BASH: 1000,
  TOOL_PWSH: 1010,
  TOOL_READ: 1100,
  TOOL_WRITE: 1200,
  TOOL_EDIT: 1300,
  TOOL_APPLY_PATCH: 1350,
```

**Evidence** `packages/core/system-prompt/src/index.ts:305-308`

```ts
/** Order prompt sections by their explicit placement, then deterministically by name. */
function comparePromptSections(a: PromptSection, b: PromptSection): number {
  return a.order - b.order || compareNames(a.name, b.name)
}
```

`assemble()` 先抓取 committed 状态和 Session 的 retained source 表，然后按“global layer → 外层 scope → 内层 scope”的顺序遍历可见 layer。`visibleRegistrations` 把同名注册按继承顺序拼起来，`sectionByName` 则不断被后面的定义覆盖；因此最终生效的是最近 scope 的最新注册。

**Evidence** `packages/core/system-prompt/src/index.ts:696-715`

```ts
    // Committed names and provider values are captured before the waterfall can yield.
    const session = context.session
    const committed = session === undefined ? undefined : this.admission.stateOf(session)
    const retained = context.session === undefined
      ? new Map<string, SectionRegistration[]>()
      : this.sessionSources.get(context.session) ?? new Map<string, SectionRegistration[]>()
    if (context.session !== undefined) this.sessionSources.set(context.session, retained)

    // Outer scopes are visited first; later registrations replace the effective definition.
    const scopeLayers = this.layers.chainLayers(scope)
    const visibleLayers = [this.layers.global, ...scopeLayers]
    const sectionByName = new Map<string, PromptSection & { retire?: true }>()
    const visibleRegistrations = new Map<string, SectionRegistration[]>()
    for (const layer of visibleLayers) {
      for (const [name, registrations] of layer.sections) {
        const inherited = visibleRegistrations.get(name) ?? []
        visibleRegistrations.set(name, inherited.concat(registrations))
        for (const registration of registrations) sectionByName.set(name, registration.definition)
```

### 2.2 渲染：trim、空段丢弃、严格变量

`renderPrompt()` 过滤掉 retire section，对每个 section 做变量插值（除非 `interpolate === false`），trim，丢弃空文本，再用两个换行连接。这样 system prompt 的“空白 section”不会产生空行噪声，空 section 也可以在 admission 中作为“撤回指令”的信号。

**Evidence** `packages/core/system-prompt/src/index.ts:350-356`

```ts
export function renderPrompt(assembly: PromptAssembly): string {
  return assembly.sections.filter(section => !section.retire)
    .map(section => section.interpolate === false ? section.text : interpolate(section, assembly.variables, 'section'))
    .map(text => text.trim())
    .filter(text => text.length > 0)
    .join('\n\n')
}
```

变量插值是严格的：`{{name}}` 必须匹配 `[a-z][a-z0-9_]*`，必须已在 assembly 的 `variables` 中注册，且值不能是 `undefined`；否则抛错。`interpolate: false` 的 section/context 保留字面文本（仍然 trim）。

**Evidence** `packages/core/system-prompt/src/index.ts:421-434`

```ts
    const name = group[0].slice(2, -2)
    if (!VARIABLE_NAME.test(name)) {
      throw new Error(`malformed prompt variable reference "{{${name}}}" in ${kind} "${input.name}" (variable names match ${String(VARIABLE_NAME)})`)
    }
    // Do not resolve unregistered names through Object.prototype.
    if (!Object.hasOwn(variables, name)) {
      const known = Object.keys(variables)
      throw new Error(`unknown prompt variable "{{${name}}}" in ${kind} "${input.name}"; registered variables: ${known.length > 0 ? known.join(', ') : '(none)'}`)
    }
    const value = variables[name]
    if (value === undefined) {
      throw new Error(`prompt variable "{{${name}}}" has no value for this assembly (${kind} "${input.name}")`)
    }
    result += text.slice(last, open) + value
```

### 2.3 Tool schemas：独立于 system prompt 文本

Tool schema 由 `systemPrompt.tools()` provider 提供。ToolsService 在构造时注册一个 provider：它从 `toolStep.declarations` 或当前 scope 的 `getAll(scope)` 取定义，`projectToolSchema` 生成线格式，并同时返回 `knownNames`（含被 restriction 隐藏但已知的名字，用于 `toolOrder` 校验）。

**Evidence** `packages/core/tools/src/index.ts:143-153`

```ts
  constructor(ctx: Context) {
    super(ctx, 'tools')
    ctx.systemPrompt.tools(({ scope, toolStep }) => {
      const declared = toolStep !== undefined && toolStep.agent === scope
        ? toolStep.declarations
        : this.getAll(scope)
      return {
        schemas: declared.map(definition => projectToolSchema(definition, false)),
        knownNames: [...new Set([...declared.map(definition => definition.name), ...this.names(scope).known])],
      }
    })
  }
```

`assemble()` 对每个 provider 的结果做结构化 clone（`parameters` 必须深拷贝），收集 `knownNames`，再用 `orderTools()` 排序。配置了 `toolOrder` 时，未列出的工具按名字插到 `<unlisted-tools>` 位置；未配置则全字典序。

**Evidence** `packages/core/system-prompt/src/index.ts:759-774`

```ts
    // Keep all declared names for order validation, including tools restricted from this step.
    const providers = visibleLayers.flatMap(layer => [...layer.toolProviders.values()])
    const collected: ToolSchema[] = []
    const knownNames = new Set<string>()
    for (const provider of providers) {
      const result = provider(context)
      const schemas = result.schemas.map(({ name, description, parameters, deferLoading }): ToolSchema => ({
        name,
        description,
        parameters: structuredClone(parameters),
        ...deferLoading === true ? { deferLoading } : {},
      }))
      collected.push(...schemas)
      const acceptedKnownNames = result.knownNames ?? schemas.map(tool => tool.name)
      for (const name of acceptedKnownNames) knownNames.add(name)
    }
```

**Evidence** `packages/core/system-prompt/src/index.ts:284-298`

```ts
function orderTools(tools: ToolSchema[], toolOrder: string[] | undefined, knownNames: ReadonlySet<string>): ToolSchema[] {
  const reserved = tools.find(tool => tool.name === TOOL_ORDER_REST)
  if (reserved !== undefined) {
    throw new Error(`tool provider returned reserved tool name "${TOOL_ORDER_REST}" (reserved for toolOrder's rest entry)`)
  }
  if (toolOrder === undefined) return tools.sort(compareToolNames)
  const unknown = toolOrder.filter(name => name !== TOOL_ORDER_REST && !knownNames.has(name))
  if (unknown.length > 0) {
    throw new Error(`toolOrder lists unregistered tool${unknown.length > 1 ? 's' : ''} ${unknown.map(name => `"${name}"`).join(', ')}; known tools: ${[...knownNames].sort().join(', ') || '(none)'}`)
  }
  const listed = new Set(toolOrder)
  const rest = tools.filter(tool => !listed.has(tool.name)).sort(compareToolNames)
  return toolOrder.flatMap(name =>
    name === TOOL_ORDER_REST ? rest : tools.filter(tool => tool.name === name))
}
```

### 2.4 Waterfall 与 complete section 的最终裁决

`assemble()` 先构造 `PromptPresentation`（sections/contexts/variables），调用 `system-prompt/assemble` waterfall，再对返回的 sections 重新排序。若存在 `complete` section，waterfall 之后强制把 `presentation.sections` 设为 `[completeSection]`，即“注册的 complete prompt 不能被中间件增删或改写”。若 runtime context 被 suppress，则只保留 `required` context。

**Evidence** `packages/core/system-prompt/src/index.ts:799-815`

```ts
    const transformed = await this.ctx.waterfall(
      scopeTarget(this, scope), 'system-prompt/assemble', assembly, context,
      () => Promise.resolve(assembly),
    )

    const presentation: PromptPresentation = {
      ...transformed,
      sections: [...transformed.sections].sort(comparePromptSections),
    }
    if (completeSection !== undefined) {
      // A registered complete prompt cannot be altered or supplemented by middleware.
      presentation.sections = [completeSection]
    }
    if (runtimeContextSuppressed) {
      const requiredNames = new Set([...contextByName.values()].filter(entry => entry.required === true).map(entry => entry.name))
      presentation.contexts = transformed.contexts.filter(entry => requiredNames.has(entry.name))
    }
```

没有 Session 的 assembly（诊断、纯 registry 查询）返回 `systemUpdates: () => []`，不会写任何事件。

**Evidence** `packages/core/system-prompt/src/index.ts:817-819`

```ts
    if (session === undefined) {
      return { ...presentation, tools, systemUpdates: () => [] }
    }
```

## 3. System message admission：增量还是 rebuild

### 3.1 committed sections 的折叠

Session 的 system 指令状态并不直接保存完整文本，而是从 `system/message` 的 `source.sections` 折叠：每个 section 有 `contentIndex`，指向 message.content 中的 text block；`retired` 删除该 name；`reset` 清空旧 map；`complete` 记录完整 prompt 标记。若消息没有 `source.sections`（旧版本、import、迁移），或者收到 `compaction/summary`，则 `needsRebuild = true`。

**Evidence** `packages/core/system-prompt/src/projection.ts:41-49`

```ts
  if (eventType === 'compaction/summary') {
    return state.needsRebuild ? state : { ...state, needsRebuild: true }
  }
  if (event.type !== 'system/message') return state

  const message = event.data.message
  const source = message.source
  // Earlier releases, format migrations, and importers write whole prompts or placeholders without sections.
  if (source.sections === undefined) return { sections: [], complete: false, needsRebuild: true }
```

**Evidence** `packages/core/system-prompt/src/projection.ts:51-63`

```ts
  const sections = new Map((source.reset ? [] : state.sections).map(section => [section.name, section]))
  for (const section of source.sections) {
    if (section.state === 'retired') sections.delete(section.name)
    else {
      sections.set(section.name, { name: section.name, order: section.order, text: textAt(message, section.contentIndex) })
    }
  }
  return {
    sections: [...sections.values()],
    complete: source.complete === true,
    // Only the reset that ends a rebuild is written while one is pending.
    needsRebuild: source.reset ? false : state.needsRebuild,
  }
```

### 3.2 admission diff

`assembleSystemAdmission(state, sections)` 把 committed sections 与本次 assembly 的 rendered sections 比较：

- `state.needsRebuild`：直接生成 rebuild message。
- `complete` 标记变化：生成一个替换整个 prompt 的 message。
- 普通情况：只为新 section、text/order 变化、retired section 生成 delta；完全一致则返回空 messages。

**Evidence** `packages/core/system-prompt/src/admission.ts:102-119`

```ts
  const updates: RenderedSection[] = []
  for (const section of eligibleSections) {
    const committed = previous.get(section.name)
    if (section.kind === 'retired') {
      updates.push(section)
      continue
    }
    if (committed === undefined) {
      if (complete || section.text.length > 0) updates.push(section)
      continue
    }
    if (committed.text !== section.text || committed.order !== section.order) updates.push(section)
  }
  if (updates.length === 0) return { kind: 'append', messages: [] }

  if (complete) {
    return { kind: 'append', messages: [replaceSystemPrompt(state, sections, updates)] }
  }
```

### 3.3 变更通知与整体替换

普通 delta 会为每个变化 section 生成一个 text block；如果 section 已提交且文本变化，默认加一条 notice：“以下内容替换之前来自 X 的指令”。空文本则用“之前的指令不再适用”。retirement 单独生成 notice block。最后把所有 blocks 包成一条 `role: 'system'` 的 message，`source.sections` 记录每个 block 的 index。

**Evidence** `packages/core/system-prompt/src/admission.ts:121-140`

```ts
  const result = parts()
  for (const section of updates) {
    if (section.kind === 'retired') {
      appendRetirement(result, section)
      continue
    }
    const committed = previous.get(section.name)
    if (committed === undefined || committed.text === section.text) {
      // New sections and order-only updates need no replacement notice.
      appendSection(result, section)
      continue
    }

    let notice = section.replacement
    if (notice === undefined) {
      notice = section.text.length === 0
        ? `The earlier instructions from ${section.name} no longer apply.`
        : `The following replaces the earlier instructions from ${section.name}.`
    }
    appendSection(result, section, notice)
  }
```

**Evidence** `packages/core/system-prompt/src/admission.ts:142-146`

```ts
  return { kind: 'append', messages: [createMessage({
    role: 'system',
    content: result.content,
    source: { kind: 'system-prompt', sections: result.sections },
  })] }
```

`replaceSystemPrompt()` 用于 complete prompt 切换或 complete 状态变化：它先根据旧 committed sections 决定是否写 supersession notice，再把当前 presentation 的 sections 写成一个 `source.reset: true` 的 message。`complete` 为真时还带 `source.complete: true`。

**Evidence** `packages/core/system-prompt/src/admission.ts:153-170`

```ts
function replaceSystemPrompt(
  state: SectionAdmissions,
  presentation: readonly RenderedSection[],
  contributions: readonly RenderedSection[],
): SystemMessage {
  const result = parts()
  const complete = presentation.some(section => section.complete)
  if (state.sections.length > 0) {
    appendText(result, supersession(complete, presentation.some(section => section.kind === 'active' && section.text.length > 0)))
  }

  for (const section of contributions) {
    if (section.kind === 'retired') {
      appendRetirement(result, section)
      continue
    }
    if (complete || section.text.length > 0) appendSection(result, section)
  }
```

### 3.4 从零 rebuild

`rebuildSystemPrompt()` 不写 notice，只把当前 effective instructions 重新写成完整 content；它用于 compaction 之后或旧格式 recovery。`systemUpdates()` 在 `state.needsRebuild` 时先为每个非空旧 system addition 写一个空的 replacement（清掉旧节点），最后再写 head reset。这样即便中途失败，清理仍是 pending，下一次可以继续。

**Evidence** `packages/core/system-prompt/src/admission.ts:180-194`

```ts
function rebuildSystemPrompt(
  previous: ReadonlyMap<string, CommittedSection>,
  eligibleSections: readonly RenderedSection[],
  complete: boolean,
): SystemMessage {
  const result = parts()
  for (const section of eligibleSections) {
    if (section.kind === 'retired') continue
    if (complete || section.text.length > 0 || previous.has(section.name)) appendSection(result, section)
  }
  return createMessage({
    role: 'system', content: result.content,
    source: { kind: 'system-prompt', sections: result.sections, reset: true, ...complete ? { complete: true } : {} },
  })
}
```

**Evidence** `packages/core/system-prompt/src/index.ts:835-846`

```ts
  /** Writes that bring a Session's committed sections to one assembly's captured sections. */
  private systemUpdates(session: Session, sections: readonly RenderedSection[], retry: boolean): SystemUpdate[] {
    const state = this.admission.stateOf(session)
    // System changes that another writer logs between attempts wait for the next assembly.
    if (retry && !state.needsRebuild) return []
    const admission = assembleSystemAdmission(state, sections)
    if (admission.kind === 'append') {
      // The first commitment reserves a system head even without instructions.
      const messages = admission.messages.length === 0 && session.surface.nodes.length === 0
        ? [createMessage({ role: 'system', content: [], source: { kind: 'system-prompt', sections: [] } })]
        : admission.messages
      return messages.map(message => ({ message, intent: { surfaceOp: 'append' } }))
    }
```

**Evidence** `packages/core/system-prompt/src/index.ts:847-861`

```ts
    const [head, ...additions] = session.surface.systemNodes
    const updates: SystemUpdate[] = []
    for (const { seq, isEmpty } of additions) {
      if (isEmpty) continue
      const message = createMessage({
        role: 'system', content: [], source: { kind: 'system-prompt', sections: [] },
      })
      updates.push({ message, intent: { surfaceOp: { op: 'replace', startSeq: seq, endSeq: seq }, sourceEventSeqs: [seq] } })
    }
    // A head reset completes recovery; write it last so interrupted cleanup stays pending.
    updates.push({ message: admission.message, intent: head === undefined
      ? { surfaceOp: 'append' }
      : { surfaceOp: { op: 'replace', startSeq: head.seq, endSeq: head.seq }, sourceEventSeqs: [head.seq] } })
    return updates
```

### 3.5 空 system node 仍占据 surface

第一个 commitment 即使没有 instructions，也会写一个 `role: 'system', content: []` 的 node 作为 head，后续 system admission 用 replace 更新它。空 system/developer/assistant message 在 `deriveEventMessage()` 中返回 `null`，因此它们占 surface 位置但不产生 wire message。

**Evidence** `packages/core/session/src/surface.ts:136-143`

```ts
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

## 4. 动态 runtime context

### 4.1 `PromptContext` 与 `renderContextSections()`

`PromptContext` 是“动态模型上下文”，注释明确说它 materialize 为 durable user-role snapshot。它有 name、order、text provider，可选 `interpolate`；`required: true` 表示即使 runtime context 被关闭也保留。

**Evidence** `packages/core/system-prompt/src/index.ts:112-124`

```ts
/** Dynamic model context materialized as a durable user-role snapshot. */
export interface PromptContext {
  /** Unique name — a duplicate registration throws (see {@link SystemPrompt.context}). */
  readonly name: string
  /** Contexts are joined in ascending order. */
  readonly order: number
  /** Static text or a provider evaluated at assembly and admission refresh. Empty text contributes nothing. */
  readonly text: string | ((context: AssembleContext) => string)
  /** Whether to interpolate prompt variables. Defaults to true; false preserves literal text. */
  readonly interpolate?: boolean
  /** Keep this operational context when optional runtime context is disabled. */
  readonly required?: boolean
}
```

`renderContextSections()` 按 assembly 的 contexts 顺序求值/插值，只保留非空文本，返回带 name 的结构化 sections。它不拼成一个字符串，而是保留贡献者身份，供 runtime-context message 和 client 展示使用。

**Evidence** `packages/core/system-prompt/src/index.ts:391-398`

```ts
export function renderContextSections(assembly: PromptAssembly): ContextSnapshotSection[] {
  return assembly.contexts
    .map(context => ({
      name: context.name,
      text: context.interpolate === false ? context.text : interpolate(context, assembly.variables, 'context'),
    }))
    .filter(section => section.text.length > 0)
}
```

context 的排序常量与 section 分开；process-specific 的路径/端点放在这里，避免进入可缓存的 system prompt。

**Evidence** `packages/core/system-prompt/src/index.ts:233-242`

```ts
const CONTEXT_ORDERS = {
  WORKING_DIRECTORY: 100,
  SANDBOX_POLICY: 110,
  APPROVAL_POLICY: 115,
  SUBAGENT_DELEGATION: 120,
  // Process-specific paths and endpoints stay out of the cached system prompt.
  HARNESS_SOURCE: 200,
  WEB_SURFACE: 210,
  PLUGIN_CLIS: 220,
} as const
```

### 4.2 `RuntimeContextProjection`：只在变化时写 snapshot

`RuntimeContextProjection` 追踪当前 retained snapshot（seq + sections）。第一次 snapshot 的 intro 是“以下信息描述当前 session”；后续 snapshot 的 intro 明确“它替换早期版本，包括 conversation summaries 中保留的内容”。没有 sections 时写一条 `Current runtime context: none.` 的 CLEARED message；section 文本中的 `</system-reminder>` 会被转义，防止提前闭合标签。

**Evidence** `packages/core/agent-loop/src/runtime-context.ts:76-92`

```ts
  project(sections: readonly ContextSnapshotSection[]): UserMessage | undefined {
    const previous = this.retained?.sections
    if (this.retained === undefined && sections.length === 0) return
    if (previous !== undefined && deepEqualJson(previous, sections)) return
    const intro = this.retained === undefined
      ? 'The following information describes your current session:'
      : 'The following information describes your current session. It replaces earlier versions of this context, including any retained in conversation summaries.'
    const body = sections.map(section => section.text).join('\n\n')
      .replace(/<\/system-reminder\s*>/gi, tag => `<\\${tag.slice(1)}`)
    const snapshot = sections.length === 0
      ? CLEARED
      : `<system-reminder>\n${intro}\n\n${body}\n</system-reminder>`
    return createUserMessage({
      content: [{ type: 'text', text: snapshot }],
      source: { kind: SOURCE, form: 'snapshot', sections },
    })
  }
```

`retained` 的状态恢复不是简单扫描所有旧消息：它从最新事件反向找最后一条 `runtime-context`，并且只认仍在当前 surface 上的 seq；如果后续 replacement surface event 的 `sourceEventSeqs` 包含这个 seq，则把 `retained` 置为 null（snapshot 已被 compaction 等替换掉）。

**Evidence** `packages/core/agent-loop/src/runtime-context.ts:46-66`

```ts
  constructor(ctx: Context, session: Session) {
    const surface = new Set(session.surface.nodes)
    for (const event of eventsNewestFirst(session)) {
      if (event.type !== 'user/message' || !isOwned(event.data)) continue
      this.retained ??= null
      if (surface.has(event.seq)) {
        this.retained = { seq: event.seq, sections: sectionsOf(event.data) }
        break
      }
    }

    ctx.on('session/event', (subject, event) => {
      if (subject !== session) return
      if (event.type === 'user/message' && isOwned(event.data)) {
        this.retained = { seq: event.seq, sections: sectionsOf(event.data) }
      } else if (this.retained
        && isReplacementSurfaceEvent(event)
        && event.sourceEventSeqs?.includes(this.retained.seq) === true) {
        this.retained = null
      }
    })
  }
```

### 4.3 `refreshContext()` 只刷新 contexts

`refreshContext(assembly, context)` 每个 step 重新读取当前 scope 的 context providers，但只更新 `assembly.contexts`：

- 当前仍注册的 context 用 provider 重新求值。
- 被 suppression 排除且不是 `required` 的 context 删除。
- 已接受但 provider 缺失的 context 保留原值。
- 新出现且 `required` 的 context 按 order 插入。

sections、tools、variables 保持已接受的 assembly，因此一个 step 的 system prompt 不会因为某个 context provider 的副作用而被重写。

**Evidence** `packages/core/system-prompt/src/index.ts:661-680`

```ts
  refreshContext(assembly: PromptAssembly, context: AssembleContext = {}): PromptAssembly {
    const providers = this.layers.merge(context.scope, layer => layer.contexts)
    const suppressed = !this.layers.global.runtimeContextSuppressors.isEmpty()
      || this.layers.chainLayers(context.scope).some(layer => !layer.runtimeContextSuppressors.isEmpty())
    const required = new Map([...providers].filter(([, entry]) => entry.required === true))
    const contexts: AssembledContext[] = []
    for (const accepted of assembly.contexts) {
      const provider = providers.get(accepted.name)
      required.delete(accepted.name)
      if (suppressed && provider?.required !== true) continue
      contexts.push(provider === undefined ? accepted : resolveContext(provider, context))
    }
    for (const provider of required.values()) {
      const index = contexts.findIndex((entry) => {
        const next = providers.get(entry.name)
        return next !== undefined && next.order > provider.order
      })
      contexts.splice(index < 0 ? contexts.length : index, 0, resolveContext(provider, context))
    }
    return { ...assembly, contexts }
  }
```

Loop 的 `preStep()` 先用 `assembly` 生成一次 runtime context 占位消息；`step()` 再刷新 context，并在写入 user messages 时用刷新后的 `context` 替换占位消息。因此同一个 step 内最多只有一条 runtime snapshot，且它是 step 开始前的最新值。

**Evidence** `packages/core/agent-loop/src/agent.ts:445-459`

```ts
      if (firstAttempt) {
        for (const message of decision.messages) {
          if (message.source.kind === 'runtime-context') {
            if (context !== undefined && !contextAdmitted) {
              this.session.append('user/message', context, { surfaceOp: 'append' })
              contextAdmitted = true
            }
          } else {
            this.session.append('user/message', message, { surfaceOp: 'append' })
          }
        }
      }
      if (context !== undefined && !contextAdmitted) {
        this.session.append('user/message', context, { surfaceOp: 'append' })
      }
```

### 4.4 三类外部 context 插件：都走 `agent/pre-step`

这些插件不注册 `PromptContext`，而是在 `agent/pre-step` waterfall 中把带自身 source 的 user message 加入 `decision.messages`。它们的消息进入 Session surface，因此下一 step 的 `deriveMessages()` 会像普通用户输入一样包含它们。

#### `agent-instructions`

`agent-instructions` 在 pre-step 中等待未完成的 projection，重新 compose；若 step 被 reject 或第一步消息为空，就把期望的 instruction message 留在 `next-step`；否则删除 pending，并把 `desired` 插到 claimed batch 之后、runtime context 之前。

**Evidence** `packages/context/agent-instructions/src/index.ts:367-393`

```ts
  ctx.on('agent/pre-step', async (
    { agent, messages, step, signal },
    next,
  ): Promise<PreStepDecision> => {
    const decision = await next()
    await waitForProjections(agent)
    const pending = agent.inbox.nextStep.filter(isAgentInstructionsMessage)
    const desired = await compose(agent, signal, messages, pending)
    signal.throwIfAborted()
    // An empty first entry owns a no-step turn; keep context pending instead
    // of turning it into a standalone request. Later entries may be tool continuations.
    if (decision.kind === 'reject' || (step === 1 && decision.messages.length === 0)) {
      syncInbox(agent, messages, desired)
      return decision
    }
    // A proceeding step settles the pending context: it either enters below as
    // `desired`, or its payload is already covered by the batch, so nothing stays pending.
    for (const message of pending) agent.inbox.remove(message.id)
    if (desired === undefined || decision.messages.some(message => sameContextPayload(message, desired))) {
      return decision
    }
    // Fold the context right after the claimed batch, so the direct prompt
    // precedes it and the driver-appended runtime context follows it.
    const lastClaimedIndex = decision.messages.findLastIndex(message => messages.includes(message))
    const entered = decision.messages.toSpliced(lastClaimedIndex + 1, 0, desired)
    return { ...decision, messages: entered }
  })
```

#### `time-context`

`time-context` 在 pre-step 后按 `refreshIntervalMs`（默认 600000ms）决定是否注入。它用上一个 model-visible message 或上一个 turn 内 injection 的时间计算 elapsed，生成 `<system-reminder>` 文本，source 是 `{ kind: 'time-context', form: 'snapshot', sections: [...] }`。它是一条普通 user message，不会被 loop 的 runtime-context 刷新逻辑替换。

**Evidence** `packages/context/time-context/src/index.ts:214-225`

```ts
    return {
      ...decision,
      messages: [
        ...decision.messages,
        createUserMessage({
          // Every interpolated value is a number or canonical zone name, so the body cannot close the frame.
          content: [{ type: 'text', text: `<system-reminder>\n${text}\n</system-reminder>` }],
          source: { kind: name, form: 'snapshot', sections: [{ name, text }] },
        }),
      ],
    }
```

#### `session-reference`

`session-reference` 在 pre-step 中把 direct user message 里的 canonical mention 解析掉，读取被引用 session 的 surface snapshot，再把一段带 `referenced-sessions` 的 JSON 作为 `additionalContext` 插到原消息后面。它的 source 是 `session-reference` / `form: 'recall'`，并记录每个被引用 session 的 captured seq、stats、inputIndex。

**Evidence** `packages/context/session-reference/src/index.ts:183-192`

```ts
      if (references.length === 0) return [message]
      const resolved = await this.prepare(agent, content, references, route, signal)
      const direct = freezeMessage({ ...message, content: resolved.content })
      /* v8 ignore if -- a parsed canonical mention always leaves one normalized reference */
      if (resolved.additionalContext === undefined) {
        throw new Error('session-reference preparation omitted context for a canonical mention')
      }
      return [direct, resolved.additionalContext]
```

它的大小预算优先使用显式 `maxReferenceBytes`；否则读取 route 的 `contextWindow`，按 `contextWindow * 4 * referenceContextFraction`（默认 fraction 0.2）估算，再与 64 KiB 取较大值。这里 4 bytes/token 是 sizing heuristic，不是精确 tokenizer。

**Evidence** `packages/context/session-reference/src/index.ts:396-412`

```ts
  private async referenceBudget(route: Readonly<Pick<LlmCallConfig, 'provider' | 'model'>>, signal: AbortSignal | undefined): Promise<number> {
    if (this.config.maxReferenceBytes !== undefined) return this.config.maxReferenceBytes
    const { provider, model } = route
    const llm = this.ctx.get('llm')
    if (llm === undefined) return DEFAULT_MAX_REFERENCE_BYTES
    let info: LlmResolvedModelInfo
    try {
      info = await settleWithCancellation(llm.resolveModelInfo(provider, model, signal), signal)
    } catch (error: unknown) {
      // Stream middleware can serve routes without a registered adapter.
      if (!(error instanceof LlmError) || error.code !== 'NO_ADAPTER') throw error
      return DEFAULT_MAX_REFERENCE_BYTES
    }
    if (info.context === undefined) return DEFAULT_MAX_REFERENCE_BYTES
    // Context capacity is in tokens; four bytes/token is a sizing heuristic, not token counting.
    return Math.max(DEFAULT_MAX_REFERENCE_BYTES, Math.floor(info.context.contextWindow * 4 * this.config.referenceContextFraction))
  }
```

## 5. Token metering 与 context budget

### 5.1 固定启发式

token-meter 不调用 provider tokenizer；它使用固定密度 `CHARS_PER_TOKEN = 4`，每个 block 加 `BLOCK_OVERHEAD = 4` 的结构开销，每条 message 再加 `ROLE_OVERHEAD = 4`。文本/推理按 `ceil(text.length / 4) + 4`，tool-call 按 name + arguments 分别计价。

**Evidence** `packages/llm/token-meter/src/estimate.ts:12-19`

```ts
/** Fixed text-density estimate used until exact tokenization is needed. */
const CHARS_PER_TOKEN = 4

/** Per-block structural overhead for JSON framing and type tags. */
const BLOCK_OVERHEAD = 4

/** Role-field framing overhead added to every priced message. */
export const ROLE_OVERHEAD = 4
```

**Evidence** `packages/llm/token-meter/src/estimate.ts:42-53`

```ts
export function estimateContent(blocks: readonly ContentBlock[]): number {
  let tokens = 0
  for (const block of blocks) {
    switch (block.type) {
      case 'text':
      case 'reasoning':
        tokens += Math.ceil(block.text.length / CHARS_PER_TOKEN) + BLOCK_OVERHEAD
        break
      case 'tool-call':
        tokens += Math.ceil(block.name.length / CHARS_PER_TOKEN)
          + Math.ceil(block.arguments.length / CHARS_PER_TOKEN)
          + BLOCK_OVERHEAD
        break
```

tool schema 单独按 `JSON.stringify(tools).length / 4 + BLOCK_OVERHEAD` 计价；system message 按 text block 拼接后的字符数计价，空 system prompt 为 0。

**Evidence** `packages/llm/token-meter/src/estimate.ts:95-104`

```ts
/**
 * Price the tool-schema part of a canonical request envelope — the envelope's
 * only priced field, since the system prompt is a surface node.
 * @param header - canonical envelope, or undefined before any request.
 * @returns heuristic tool-schema tokens; 0 when absent or empty.
 */
export function estimateToolsTokens(header: EpochHeader | undefined): number {
  if (header?.tools === undefined || header.tools.length === 0) return 0
  return Math.ceil(JSON.stringify(header.tools).length / CHARS_PER_TOKEN) + BLOCK_OVERHEAD
}
```

### 5.2 `measure()`：provider usage anchor 与 signed surface delta

`measure(session, requestHeader?)` 会同步 fold 到当前 durable tail。它可以用传入的 `requestHeader` 替换 latest logged envelope（用于模型切换前的 proposed route 定价）。如果存在 anchor 且 anchor 的 header 与当前 header canonical 相等，则把 anchor 的 surface + assistant tokens 作为基线：

- 若 anchor 的 provider usage 总量不低于完整启发式价格，baseline 用 `usage`。
- 否则 baseline 用 `estimated`。
- `surfaceDeltaTokens = 当前 surfaceTokens - anchorSurfaceTokens`，允许负数（压缩后变小）。

**Evidence** `packages/llm/token-meter/src/index.ts:162-175`

```ts
    if (anchor !== null && optionalHeaderEquals(this._cachedHeader(state, anchor.headerSeq), header)) {
      // Matching headers share one route, so the anchored snapshot reprices
      // under the same pricing as the current surface, and the signed delta
      // compares like with like.
      const anchorSurfaceTokens = priceSurface(state.anchorNodes, pricing, fileText).surfaceTokens
        + anchor.assistantTokens
      const estimatedAnchorTokens = estimateToolsTokens(header) + anchorSurfaceTokens
      const usage = anchor.usage
      // Signed heuristic deltas remain conservative only from an anchor
      // that is at least as large as the matching full heuristic price.
      baseline = usage !== null && usageTokens(usage) >= estimatedAnchorTokens
        ? { kind: 'usage', tokens: usageTokens(usage), usage }
        : { kind: 'estimated', tokens: estimatedAnchorTokens }
      surfaceDeltaTokens = surface.surfaceTokens - anchorSurfaceTokens
```

如果没有 anchor，或者 header 不匹配，baseline 就是 `estimateToolsTokens(header) + surface.surfaceTokens`，delta 为 0；没有 header 且 surface 为 0 时 baseline 是 `none`。最后返回 `totalTokens = max(0, baseline.tokens + delta)`、`surfaceTokens` 和每个节点的价格。

**Evidence** `packages/llm/token-meter/src/index.ts:187-195`

```ts
    return deepFreeze(structuredClone({
      logRevision: state.consumedEvents,
      baseline,
      surfaceDeltaTokens,
      totalTokens: Math.max(0, baseline.tokens + surfaceDeltaTokens),
      surfaceTokens: surface.surfaceTokens,
      nodes: surface.nodes,
    }))
```

### 5.3 `contextPressure()`：展示值，不是预算 gate

`contextPressure(session)` 读取 projection 的 `pressureTokens` 与 `contextWindow`，不做新的请求定价。projection 的注释明确说这些字段“deliberately NOT one atomic request observation”，每个字段是不同时刻的 last-wins 记录，可能把新 model 的 capacity 和旧 route 的 pressure 配在一起；它只是 user-facing reference，不是 billing 或 gating input。

**Evidence** `packages/llm/token-meter/src/projection.ts:22-31`

```ts
/**
 * Approximate context occupancy for a status display.
 *
 * The fields, when present, are deliberately NOT one atomic request
 * observation: each is a last-wins record of a different moment. Switching
 * models can therefore pair a fresh capacity with the previous route's
 * pressure until the next request reports usage. This is an intentional trade
 * — the value is a user-facing reference, not a billing or gating input. See
 * the token-meter README for the full rationale.
 */
```

`projectedTokens` 则是“下一次请求的 prompt 估价”：provider 的 `pressureTokens` 加上 surface 自采样以来的 signed movement。因为 compaction 本身不报告 usage，只有 `pressureTokens` 无法看到压缩；`projectedTokens` 通过 surface fold 的 shadow price 能看到替换后的下降。

**Evidence** `packages/llm/token-meter/src/usage-projection.ts:186-200`

```ts
    const usage = usageOf(event)
    if (usage !== undefined) {
      const pressureTokens = pressureFrom(usage)
      if (pressureTokens !== next.pressureTokens || next.sampledSurfaceTokens !== next.surfaceTokens) {
        next = { ...next, pressureTokens, sampledSurfaceTokens: next.surfaceTokens }
      }
    }
    if (fold.deltaTokens !== 0) {
      next = { ...next, surfaceTokens: next.surfaceTokens + fold.deltaTokens }
    }
    // A defined fold.claim is always freshly built, so presence decides claim
    // bookkeeping: no claim before or after this event leaves `next` as is.
    if (state.claim === undefined && fold.claim === undefined) return next
    const { claim: _expired, ...withoutClaim } = next
    return fold.claim === undefined ? withoutClaim : { ...withoutClaim, claim: fold.claim }
```

### 5.4 预算策略在 compaction-basic

`resolveCompactSpec()` 把 route 的 `contextWindow`、预留输出 token、headroom 和保留比例换算成具体预算：

```text
messageBudget   = contextWindow - reservedCompletionTokens
pressureBudget  = messageBudget - headroomTokens
thresholdTokens = floor(min(contextWindow * thresholdRatio, pressureBudget))
retainTokens    = floor(messageBudget * retainRatio)   // 或显式 retainTokens
```

**Evidence** `packages/compaction/compaction-basic/src/config.ts:172-181`

```ts
  const messageBudgetTokens = contextWindow - reservedCompletionTokens
  if (messageBudgetTokens <= 0) {
    throw new TargetPressureConfigError(
      targetKey,
      `compaction-basic: ${targetKey} reserves ${reservedCompletionTokens} completion tokens `
      + `of its ${contextWindow}-token context window, leaving no message budget; configure `
      + "the adapter model's contextWindow above the effective request maxTokens",
    )
  }
  const pressureBudgetTokens = messageBudgetTokens - policy.headroomTokens
```

**Evidence** `packages/compaction/compaction-basic/src/config.ts:191-204`

```ts
  const thresholdTokens = Math.floor(Math.min(
    contextWindow * policy.thresholdRatio,
    pressureBudgetTokens,
  ))
  const retainTokens = policy.retainTokens === undefined
    ? Math.floor(messageBudgetTokens * policy.retainRatio)
    : policy.retainTokens
  if (retainTokens >= thresholdTokens) {
    throw new TargetPressureConfigError(
      targetKey,
      `BasicCompactionConfig: ${policy.target.provider}/${policy.target.model} retainTokens `
      + `(${retainTokens}) must be less than threshold tokens ${thresholdTokens}`,
    )
  }
```

默认值：threshold ratio 0.8、retain ratio 0.16、headroom 65536（`maxTokens` 默认取 headroom），`compactionRetries` 和 `maxOverflowRetries` 默认都是 1，`auto` 默认 true。

**Evidence** `packages/compaction/compaction-basic/src/config.ts:19-23`

```ts
/** Default request-pressure fraction for every routed model. */
const DEFAULT_THRESHOLD_RATIO = 0.8

/** Default verbatim-tail fraction for every routed model. */
const DEFAULT_RETAIN_RATIO = 0.16
```

**Evidence** `packages/compaction/compaction-basic/src/config.ts:75-79`

```ts
  const headroomTokens = config.headroomTokens ?? 65_536
  const maxTokens = config.maxTokens ?? headroomTokens
  assertPositiveInteger('BasicCompactionConfig.maxTokens (explicit or from headroomTokens)', maxTokens)
  const thresholdRatio = config.thresholdRatio ?? DEFAULT_THRESHOLD_RATIO
  const retention = resolveRetention(config, { retainRatio: DEFAULT_RETAIN_RATIO })
```

【判断】因此“context budget”不是 prompt assembly 的一个参数，而是 compaction 的 policy：prompt assembly 只负责把已接受的 sections/contexts/tools 渲染成请求；是否压缩、保留多少最近尾部、何时在 overflow 后重试，由 `compaction-basic` 根据 `tokenMeter.measure()` 的结果决定。`tokenMeter.contextPressure()` 更适合 UI，而不是用来触发压缩（源码中的 trigger 读取 `measure()`，见 [08-compaction](08-compaction.md)）。

## 6. 与其他子系统的连接

| 方向 | 机制 | 证据 |
|---|---|---|
| AgentLoop → SystemPrompt | `preStep()` 调用 `systemPrompt.assemble({ agent, session, scope, signal, modelSelection, toolStep })` | `packages/core/agent-loop/src/agent.ts:295-296` |
| SystemPrompt → Session | `systemUpdates()` 产出 `system/message` + surface intent，由 loop append | `packages/core/system-prompt/src/index.ts:835-846` |
| Session → LLM | `session.deriveMessages()` 按 surface 投影完整历史，loop 冻结后放进 request | `packages/core/agent-loop/src/agent.ts:710-721` |
| Context plugins → Session | 各插件在 `agent/pre-step` 中把 user message 放入 `decision.messages`，loop 随后 append | `packages/context/agent-instructions/src/index.ts:367-393` |
| Session → TokenMeter | meter 从 `session/event`（及 projection）fold surface 价格，`measure()` 读取当前 tail | `packages/llm/token-meter/src/index.ts:111-113` |
| TokenMeter → Compaction | `compaction-basic` 用 `measure()` 的 `totalTokens` 与 `resolveCompactSpec()` 阈值比较 | `packages/compaction/compaction-basic/src/index.ts:354-372` |
| Compaction → SystemPrompt | `compaction/summary` 在 `sectionAdmissions` 中置 `needsRebuild`，下次 assembly 写 reset | `packages/core/system-prompt/src/projection.ts:41-43` |

`tokenMeter` 的急切同步：注册后监听 `session/event`，只有已经存在 state 的 Session 才 `_sync`；未读过的 Session 在第一次 `measure()` 时冷重放。这意味着 meter 不会为没人读的 Session 建立状态，但第一次读取可能扫描完整 log。

**Evidence** `packages/llm/token-meter/src/index.ts:109-113`

```ts
    // Readers catch up independently, while eager observation bounds ordinary
    // read latency without creating state for sessions no consumer has read.
    ctx.on('session/event', (session) => {
      if (this.states.has(session)) this._sync(session)
    })
```

## 7. 边界与未决问题

### 7.1 估算不是 tokenizer

固定 4 chars/token 对 CJK、JSON schema 会系统性偏差；token-meter 的 `ContextBreakdownProjection` 注释也明确说这些组成数字“不会等于 provider-anchored 的 projectedTokens”，只能作为 composition approximation，不能当总量。压缩决策一旦有 provider usage anchor 会优先使用 usage，但阈值比较仍然可能受启发式 anchor 影响。

**Evidence** `packages/llm/token-meter/src/projection.ts:52-68`

```ts
/**
 * Heuristic composition of the next request's context: what the prompt is
 * made of, not what it costs. All three figures use the meter's fixed
 * density estimate, so they will not sum to the provider-anchored
 * `projectedTokens`: the estimator systematically underprices CJK text and
 * JSON schemas, which is exactly the error the anchoring in
 * {@link ContextPressureProjection.projectedTokens} keeps out of the occupancy
 * figure. Present these as approximations of composition, never as a total.
 */
export interface ContextBreakdownProjection {
  /** Heuristic tokens of all nonempty surviving system messages; 0 when none exists. */
  systemTokens: number
  /** Heuristic tokens of the newest request envelope's tool schemas; 0 before any request. */
  toolsTokens: number
  /** Heuristic tokens of every other visible surface node. */
  messageTokens: number
}
```

### 7.2 section admission 是 append-only 的，直到 compaction 才 reset

普通 system section 变化不会删除旧 system node；它追加一条新的 `system/message`，通过 notice 说明“以下替换之前的内容”。旧 node 仍在 surface 上，直到 compaction 触发 `needsRebuild`，下一次 assembly 才写 reset 并清空旧 additions。这是“history is append-only / surface replacement only when explicitly recorded”的必然结果。

**Evidence** `packages/core/system-prompt/src/index.ts:836-845`

```ts
    const state = this.admission.stateOf(session)
    // System changes that another writer logs between attempts wait for the next assembly.
    if (retry && !state.needsRebuild) return []
    const admission = assembleSystemAdmission(state, sections)
    if (admission.kind === 'append') {
      // The first commitment reserves a system head even without instructions.
      const messages = admission.messages.length === 0 && session.surface.nodes.length === 0
        ? [createMessage({ role: 'system', content: [], source: { kind: 'system-prompt', sections: [] } })]
        : admission.messages
      return messages.map(message => ({ message, intent: { surfaceOp: 'append' } }))
    }
```

### 7.3 `refreshContext()` 不会重新跑 waterfall

如果某个 `system-prompt/assemble` 监听者在 waterfall 中向 `presentation.contexts` 添加了 context（没有对应 registry provider），`refreshContext()` 会因为没有 provider 而保留 accepted 值，不会重新执行该监听者。需要每 step 重新计算的 context 应该注册为 `PromptContext` provider，而不是只在 waterfall 中临时添加。

**Evidence** `packages/core/system-prompt/src/index.ts:667-671`

```ts
    for (const accepted of assembly.contexts) {
      const provider = providers.get(accepted.name)
      required.delete(accepted.name)
      if (suppressed && provider?.required !== true) continue
      contexts.push(provider === undefined ? accepted : resolveContext(provider, context))
    }
```

### 7.4 runtime context 的 source 是 loop 私有协议

`runtime-context` 的 `source` 结构由 `@deepseek-ai/dsh-agent-loop/runtime-context` 扩展 `MessageSourceMap` 定义；其它 context 插件使用自己的 `source.kind`（`agent-instructions`、`time-context`、`session-reference`）。消费者如果要识别“这是可刷新的 runtime snapshot”，应检查 `source.kind === 'runtime-context'`，不要把所有 user-role context 都当成同一种消息。

**Evidence** `packages/core/agent-loop/src/runtime-context.ts:12-19`

```ts
declare module '@deepseek-ai/dsh-llm' {
  interface MessageSourceMap {
    'runtime-context': { kind: 'runtime-context' } & ContextFormed
  }
}

const SOURCE = 'runtime-context'
const CLEARED = '<system-reminder>\nCurrent runtime context: none. Earlier runtime-context snapshots no longer apply.\n</system-reminder>'
```

## Files read

- `packages/core/system-prompt/src/index.ts`
- `packages/core/system-prompt/src/admission.ts`
- `packages/core/system-prompt/src/projection.ts`
- `packages/core/agent-loop/src/agent.ts`
- `packages/core/agent-loop/src/runtime-context.ts`
- `packages/core/agent/src/runtime-types.ts`
- `packages/core/agent/src/dispatch.ts`
- `packages/core/session/src/surface.ts`
- `packages/core/session/src/session.ts`
- `packages/core/tools/src/index.ts`
- `packages/core/tools/src/step.ts`
- `packages/llm/token-meter/src/index.ts`
- `packages/llm/token-meter/src/types.ts`
- `packages/llm/token-meter/src/estimate.ts`
- `packages/llm/token-meter/src/usage-projection.ts`
- `packages/llm/token-meter/src/projection.ts`
- `packages/llm/token-meter/src/surface-fold.ts`
- `packages/context/agent-instructions/src/index.ts`
- `packages/context/time-context/src/index.ts`
- `packages/context/session-reference/src/index.ts`
- `packages/compaction/compaction-basic/src/config.ts`
- `packages/compaction/compaction-basic/src/index.ts`
- `packages/llm/llm/src/types.ts`
- `packages/llm/llm/src/index.ts`
- `docs/subsystems/core.md`
- `docs/subsystems/token-meter.md`
- `docs/subsystems/compaction.md`
