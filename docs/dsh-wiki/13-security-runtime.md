# 13 · 运行时安全、权限与资源边界

> 本页回答：DSH 靠什么限制 Agent 的文件/进程副作用；approval 在什么位置生效；preset、skill、MCP 的作用域是不是安全边界；identity/account 能否支撑多租户。
> 范围：`packages/sandbox/*`、`packages/fs/fs-sandbox`、`packages/interaction/user-approval`、`packages/core/tools` 的 approval gate、`packages/interaction/permission-presets`、`packages/preset/*`、`packages/skill/*`、`packages/mcp/mcp-client`、`packages/identity/*`、`packages/account/*`，以及它们与 Gateway/RemoteAccess 的接缝。
> 依赖：[06-tools](06-tools.md)、[11-api-client](11-api-client.md)。

## 1. 结论摘要

| # | 结论 | 证据 |
|---|---|---|
| SEC-01 | 进程沙箱是 per-call policy：`read-only` / `workspace-write` / `danger-full-access`；provider 必须返回可执行的 confine argv，或 fail closed | `packages/sandbox/sandbox/src/index.ts:34-43`, `src/index.ts:209-227` |
| SEC-02 | 策略解析优先级是 explicit approved mode > session 最后一次 `sandbox/mode` > deployment default；`workspace-write` 的根是 Session 当前工作目录 | `packages/sandbox/sandbox-policy/src/index.ts:211-224` |
| SEC-03 | 文件工具的 sandbox 是 trusted-code 的 policy fence（containment），不是 kernel boundary；真正隔离不可信代码的是 `ctx.shell` 的进程沙箱 | `packages/fs/fs-sandbox/src/index.ts:10-24` |
| SEC-04 | 升级只允许严格更宽的一档，且必须先经用户 approval；grant 只对本次调用有效 | `packages/sandbox/sandbox/src/escalation.ts:64-77`, `src/escalation.ts:223-258` |
| SEC-05 | approval 在 answerer 之前先应用 session policy：`never` 确定性拒绝；`ask` 才进入 waterfall；缺失/抛错的 answerer、非法返回值都归一为 `unavailable` | `packages/interaction/user-approval/src/index.ts:294-319` |
| SEC-06 | 工具调用在 `tools/pre-execute` 得到 `ask` 后必须经 `ctx.approval`；没有 approval service、没有 agent、拒绝、取消都产生不同 code 的 deny | `packages/core/tools/src/pipeline.ts:305-328`, `src/pipeline.ts:572-608` |
| SEC-07 | permission preset 把 sandbox mode 与 approval policy 打成一个 bundle；切换写 durable `permission/preset`；若 shell 不 confine 则拒绝加载 | `packages/interaction/permission-presets/src/index.ts:198-217`, `src/index.ts:239-247` |
| SEC-08 | agent preset 是「在 Host 进程内 mount 一棵 Cordis plugin 树」，不是 security sandbox；preset 的 YAML/plugin 可以执行 Host 代码 | `packages/preset/agent-preset-registry/src/mount.ts:204-216` |
| SEC-09 | skill registry 按 scope 分层：global 与 viewing scope 的链合并，最近层同名覆盖；model/user invocation policy 在 tool 边界强制 | `packages/skill/skill/src/index.ts:354-364`, `packages/skill/tool-skill/src/index.ts:150-168` |
| SEC-10 | MCP 的 `serverName` 是 scope-local 命名空间；MCP tool 只是普通 `ToolDefinition`；stdio MCP server 由 SDK 直接 spawn，不经 `ctx.sandbox` | `packages/mcp/mcp-client/src/index.ts:163-178`, `src/transport.ts:33-50` |
| SEC-11 | 稳定产品只有一个 caller identity：`owner`。所有通过 cookie/QR/pairing 的浏览器共享同一个 owner Peer；没有 per-user principal 或 tenant 隔离 | `packages/client/remote-connection/src/index.ts:105-111`, `packages/typert/protocol/src/types.ts:450-461` |
| SEC-12 | account token 是 Host-local、绑定 `inferenceOrigin` 的 grant；credential key 只有 `<scope>/<id>`，不含用户/租户维度 | `packages/account/deepseek-account/src/index.ts:455-471`, `packages/credentials/credentials/src/types.ts:16-29` |
| SEC-13 | `guard/` 是 loop hygiene（重复调用提醒、tool timeout），不是权限执行点 | `packages/guard/repeat-tool-reminder/src/index.ts:1-7`, `packages/guard/timeout-policy/src/index.ts:55-60` |

## 2. 进程沙箱（`ctx.sandbox`）

### 2.1 三种 file-effect mode

【实现事实】`SandboxMode` 只有三种。`read-only` 只允许 `/dev/null` 等必要 sink；`workspace-write` 额外允许 workspace、显式 extra roots 与 backend temp；`danger-full-access` 完全绕过 confinement。network 与 process visibility 不在这个 vocabulary 内。

**Evidence** `packages/sandbox/sandbox/src/index.ts:34-43`

```ts
/**
 * File-effect policy for confined processes. `read-only` permits only required
 * sinks such as `/dev/null`; `workspace-write` also permits the workspace,
 * explicit extra roots where supported, and backend-defined temp areas; `danger-full-access` bypasses confinement. Network
 * and process visibility are outside this vocabulary.
 */
export type SandboxMode = 'read-only' | 'workspace-write' | 'danger-full-access'

/** A confining (non-`danger-full-access`) mode — the modes a {@link SandboxPolicy} can carry. */
export type ConfinedSandboxMode = Exclude<SandboxMode, 'danger-full-access'>
```

【实现事实】per-call policy 除了 mode 还携带 `workspaceRoot`、`additionalWritableRoots` 与可选 `sessionId`；注释说明 policy 是 per call 而非 provider 固定。

**Evidence** `packages/sandbox/sandbox/src/index.ts:50-62`

```ts
export interface SandboxExecutionPolicy {
  /** The file-effect mode this execution runs under. */
  mode: SandboxMode
  /** Absolute root directory `workspace-write` may write under. */
  workspaceRoot: string
  /**
   * Extra physical absolute directories `workspace-write` may also write under.
   * Absence means none. The enforcing host rejects missing, non-directory, and
   * symlinked entries on each call. Remote paths are checked on the remote host.
   * Windows process confinement ignores these; harness filesystem operations honor them.
   * These grant nothing under `read-only` or `danger-full-access`.
   */
  additionalWritableRoots?: readonly string[]
```

### 2.2 fail closed 的 `confine`

【实现事实】抽象 provider 的 `confine` 必须返回 enforcing argv 或 fail closed；注释明确禁止 silent unconfined passthrough。

**Evidence** `packages/sandbox/sandbox/src/index.ts:209-227`

```ts
export abstract class SandboxProvider extends Service {
  /* v8 ignore next -- abstract service construction is covered through concrete provider packages. */
  constructor(ctx: Context) {
    super(ctx, 'sandbox')
  }

  /**
   * Wrap `argv` so it executes confined under `policy` on this host; the
   * caller spawns the returned argv in place of its own.
   * @param argv - the exact argv the caller is about to spawn (program plus
   *   arguments), NOT a shell string — a shell-shaped consumer passes
   *   `['bash', '-c', command]`.
   * @param policy - the file-effect policy this execution runs under,
   *   carried per call (see {@link SandboxPolicy}).
   * @param signal - cancellation while the provider resolves the policy and runner.
   * @returns the argv to spawn instead, plus the enforcement completeness
   *   the selected backend achieves for it.
   */
  abstract confine(argv: readonly string[], policy: SandboxPolicy, signal?: AbortSignal): Promise<ConfinedArgv>
}
```

【实现事实】`SandboxUnavailableError` 的 message 明确要求「refusing to run the command unconfined」，并给出各平台可选 backend。

**Evidence** `packages/sandbox/sandbox/src/index.ts:150-163`

```ts
export class SandboxUnavailableError extends HarnessError {
  constructor(mode: ConfinedSandboxMode, detail?: string) {
    super(
      `sandbox mode "${mode}" is requested but no sandbox backend is usable on this host; `
      + 'refusing to run the command unconfined. Install bubblewrap or run a Landlock-enforcing '
      + 'kernel (Linux), ensure sandbox-exec is usable (macOS), or ensure the ACL '
      + 'restricted-token runner can start (Windows) — otherwise switch the consumer to '
      + 'danger-full-access.'
      + (detail === undefined ? '' : ` Runner failure: ${detail}`),
      SANDBOX_UNAVAILABLE,
    )
    this.name = 'SandboxUnavailableError'
  }
}
```

### 2.3 策略解析：session 覆盖 > deployment default

【实现事实】`resolve()` 的 mode 顺序是 `request.mode`（已批准的 escalation）→ `overrideOf(session)`（session log 最后一次 `sandbox/mode`）→ `defaultMode`。workspace root 由 `sessionWorkspaceRoot()` 解析；额外 roots 把 deployment 配置与 live session 注册合并。

**Evidence** `packages/sandbox/sandbox-policy/src/index.ts:211-224`

```ts
  resolve(request: SandboxPolicyRequest = {}): SandboxExecutionPolicy {
    const { session } = request
    const registrations = session === undefined ? undefined : this.writableRootRegistrations.get(session)
    const additionalWritableRoots = registrations === undefined
      ? this.additionalWritableRoots
      : resolveAdditionalWritableRoots([...(this.additionalWritableRoots ?? []), ...registrations.values()])
    return {
      mode: request.mode ?? (session === undefined ? undefined : this.overrideOf(session)) ?? this.defaultMode,
      workspaceRoot: this.sessionWorkspaceRoot(session),
      ...additionalWritableRoots === undefined ? {} : { additionalWritableRoots },
      ...session === undefined ? {} : { sessionId: session.id },
    }
  }
```

【实现事实】`registerWritableRoot()` 只给一个 exact live Session 增加额外可写目录；grant 是 runtime-only 的 Cordis effect，dispose 后只移除本次注册。

**Evidence** `packages/sandbox/sandbox-policy/src/index.ts:252-269`

```ts
  registerWritableRoot(session: Session, directory: string): () => void {
    resolveAdditionalWritableRoots([directory])
    const dispose = this.ctx.effect(() => {
      let registrations = this.writableRootRegistrations.get(session)
      if (registrations === undefined) {
        registrations = new Map()
        this.writableRootRegistrations.set(session, registrations)
      }
      const key = Symbol()
      registrations.set(key, directory)
      return () => {
        registrations.delete(key)
        if (registrations.size === 0) this.writableRootRegistrations.delete(session)
      }
    }, 'sandboxPolicy.registerWritableRoot()')
    // oxlint-disable-next-line typescript/no-misused-promises -- synchronous cleanup preserves the exact Cordis effect disposer
    return dispose
  }
```

【判断】这些 grant 不是持久化 ACL。Session resume/fork 后必须重新注册；进程重启后也不存在。对「同机、同 Session、短生命周期」是合理取舍，但对多进程/多节点 SaaS 意味着 extra roots 不能作为持久权限模型。

### 2.4 后端：完整/部分 enforcement 与 fail-closed 分类

【实现事实】Linux Landlock profile 在 `workspace-write` 时把 `/tmp` 与 workspace writable roots 加进 read-write 列表；`read-only` 只保留 `/dev/null`，`/` 始终 read-only。

**Evidence** `packages/sandbox/sandbox-local/src/profiles.ts:17-23`

```ts
export function landlockProfileArgs(policy: SandboxPolicy): string[] {
  const readWrite = ['/dev/null']
  if (policy.mode === 'workspace-write') {
    readWrite.push('/tmp', ...workspaceWritableRoots(policy))
  }
  return landlockGrantArgs({ readOnly: ['/'], readWrite })
}
```

【实现事实】`bash-sandbox` 在 `danger-full-access` 时直接走本地 executor；否则调用 `ctx.sandbox.confine(['bash','-c',command])`，并把 runner failure 与 denial 分开：runner failure 抛 `SandboxUnavailableError`，denial 只标记 `result.sandbox.denied`。

**Evidence** `packages/shell/bash-sandbox/src/index.ts:89-97`

```ts
  override async execute(spec: ShellExecSpec): Promise<ShellExecution> {
    const policy = spec.sandboxPolicy as SandboxExecutionPolicy
    const { mode } = policy
    if (mode === 'danger-full-access') {
      return SandboxBashExecutor.decorateResult(
        await super.execute(spec),
        result => ({ ...result, sandbox: { mode, denied: false } }),
      )
    }
```

**Evidence** `packages/shell/bash-sandbox/src/index.ts:98-114`

```ts
    let confined: ConfinedArgv | undefined
    const ex = await this.executeArgv(spec, async (signal) => {
      const prepared = await this.confine(spec.command, { ...policy, mode }, signal)
      signal.throwIfAborted()
      confined = prepared
      return prepared.argv
    }, (process) => {
      const facts = confined as ConfinedArgv
      this.processFacts.set(process, {
        mode,
        enforcement: facts.enforcement,
        denialSignatures: facts.denialSignatures,
        runnerFailureRules: facts.runnerFailureRules,
        runnerProgram: facts.argv[0],
        workdir: spec.workdir,
      })
    })
```

**Evidence** `packages/shell/bash-sandbox/src/index.ts:115-124`

```ts
    return SandboxBashExecutor.decorateResult(ex, (result) => {
      if (confined === undefined) return { ...result, sandbox: { mode, denied: false } }
      const { enforcement, denialSignatures, runnerFailureRules } = confined
      // Runner failure outranks denial because the command did not run. Carry
      // the matched fatal line, not an informational line that preceded it.
      const runnerFailure = classifyRunnerFailure(result.exitCode, result.stderr.text, runnerFailureRules)
      if (runnerFailure !== undefined) {
        throw new SandboxUnavailableError(mode, runnerFailure.detail)
      }
      return { ...result, sandbox: { mode, denied: classifyDenial(result, denialSignatures), enforcement } }
```

【判断】「denied」与「runner 坏了」被严格区分：前者是策略生效，后者是隔离不可用。对安全关键路径，`enforcement: 'partial'`（Windows ACL、旧 Landlock）仍然存在；调用方如果要求绝对边界，必须自己拒绝 `partial`。

### 2.5 文件工具：containment，不是 kernel boundary

【实现事实】`SandboxedFileSystem` 只在六个 mutation 上加 policy fence；reads 全部放行。注释明确：这是 trusted code 对 model-controlled path 的 policy check，不是 kernel boundary；kernel 级隔离留给 `ctx.shell`。

**Evidence** `packages/fs/fs-sandbox/src/index.ts:10-24`

```ts
 * The fence is a policy check in TRUSTED code over a MODEL-CONTROLLED path,
 * NOT a kernel boundary — the operations are the seam's own (open, rename),
 * and only the target path is untrusted, so canonicalize-then-contain is the
 * complete answer to this surface. This is containment, not a security
 * boundary; kernel-grade isolation of untrusted CODE stays `ctx.shell`'s job
 * (`@deepseek-ai/dsh-bash-sandbox`). The residual
 * TOCTOU (an ancestor symlink swapped between the containment re-check and the
 * syscall) is narrowed by re-canonicalizing immediately before delegating and
 * is accepted for this threat model.
 *
 * Per-call policy: `read-only` denies every mutation; `workspace-write` allows
 * a mutation only when the target canonicalizes under the policy's workspace
 * root, an explicit additional writable root, or a platform temp area from the
 * shared `writableRoots` policy; `danger-full-access` delegates unfenced. A
 * denial throws the structured `FS_SANDBOX_DENIED`.
```

### 2.6 默认策略：workspace-write + ask

【实现事实】shipped CLI base bundle 默认 `sandbox-policy.mode = DSH_PERMISSION_MODE ?? 'workspace-write'`，approval 默认在非 `danger-full-access` 时为 `ask`。

**Evidence** `packages/bundle/base/cordis.patch.yml:253-278`

```yaml
    # Every shipped CLI mode starts with the same file-effect boundary.
    # The environment remains an explicit deployment override; otherwise fresh
    # sessions pin workspace-write + ask through the permission service below.
    - id: sandbox
      name: '@deepseek-ai/dsh-sandbox-local'

    - id: sandbox-policy
      name: '@deepseek-ai/dsh-sandbox-policy'
      config:
        mode: !!js process.env.DSH_PERMISSION_MODE ?? 'workspace-write'
        workspaceRoot: !!js process.cwd()

    - id: bash-sandbox
      name: '@deepseek-ai/dsh-bash-sandbox'
      disabled: !!js process.platform === 'win32'
      config:
        timeoutMs: 60000

    - id: pwsh-sandbox
      name: '@deepseek-ai/dsh-pwsh-sandbox'
      disabled: !!js process.platform !== 'win32'

    - id: approval
      name: '@deepseek-ai/dsh-user-approval'
      config:
        policy: !!js "(process.env.DSH_PERMISSION_MODE ?? 'workspace-write') === 'danger-full-access' ? 'never' : 'ask'"
```

## 3. 沙箱升级（escalation）

### 3.1 严格更宽的封闭阶梯

【实现事实】`WIDER_MODES` 只允许 `read-only → workspace-write/danger-full-access`、`workspace-write → danger-full-access`。schema 的 enum 是封闭的 `ESCALATION_TARGETS`，但真正的「是否更宽」在 execution 时对 effective mode 检查。

**Evidence** `packages/sandbox/sandbox/src/escalation.ts:64-77`

```ts
export const WIDER_MODES: Record<string, readonly SandboxMode[]> = {
  'read-only': ['workspace-write', 'danger-full-access'],
  'workspace-write': ['danger-full-access'],
}

/**
 * The closed escalation-target vocabulary — every mode a call could ever
 * escalate TO (`read-only` is the floor; nothing escalates to it). Advertised
 * whenever the mounted capability confines: cutting the enum down to the modes
 * wider than the composition's DEFAULT would strand a session whose effective
 * mode sits below it (a `danger-full-access` default would advertise nothing
 * while a narrower-switched session stays confined with no lever).
 */
export const ESCALATION_TARGETS: readonly SandboxMode[] = ['workspace-write', 'danger-full-access']
```

### 3.2 先 approval，后执行；grant 只对本次调用有效

【实现事实】`approveEscalation()` 先判断 target 是否是 effective mode 或更弱（no-op），再判断是否严格更宽；然后要求 approver 与 agent 都存在，向 `approval.request()` 发请求。只有 `allowed-once` 返回 target mode。

**Evidence** `packages/sandbox/sandbox/src/escalation.ts:223-258`

```ts
export async function approveEscalation<A, C>(request: EscalationRequest, approval: EscalationApproval<A, C>): Promise<SandboxMode> {
  const { requestedMode: mode, effectiveMode, justification, subject, environment } = request
  if (mode === effectiveMode || (WIDER_MODES[mode] ?? []).includes(effectiveMode)) return effectiveMode
  // Widening is an EXECUTION check against the call's effective mode —
  // deliberately not a schema constraint (the enum is the closed target
  // vocabulary; the effective mode is per-call truth).
  if (!(WIDER_MODES[effectiveMode] ?? []).includes(mode as SandboxMode)) {
    throw new SandboxEscalationError(
      `unsupported sandbox escalation from "${effectiveMode}" to "${mode}"`,
      'SANDBOX_ESCALATION_INVALID_ARGUMENT',
    )
  }
  if (approval.approver === undefined) {
    throw new SandboxEscalationError(
      `sandbox escalation to "${mode}" requires approval, but no approval service is composed`,
      'SANDBOX_ESCALATION_UNAVAILABLE',
    )
  }
  if (approval.agent === undefined) {
    throw new SandboxEscalationError(
      `sandbox escalation to "${mode}" requires approval, but the call has no agent to route it through`,
      'SANDBOX_ESCALATION_UNAVAILABLE',
    )
  }
  // Self-contained for the audit trail: approval/asked stores this reason,
  // and the target mode is part of the grant's identity.
  const outcome = await approval.approver.request({
    agent: approval.agent,
    toolName: approval.toolName,
    callId: approval.callId,
    reason: environment === undefined
      ? `escalate sandbox to ${mode}: ${justification}`
      : `escalate sandbox to ${mode} on ${environment.name} in ${environment.directory}: ${justification}`,
    displayReason: escalationDisplayReason(mode, justification, environment),
    ...approval.signal ? { signal: approval.signal } : {},
  })
```

**Evidence** `packages/sandbox/sandbox/src/escalation.ts:259-278`

```ts
  switch (outcome) {
    // The schema enum already pinned `mode` to the closed target vocabulary;
    // the check above proved it is strictly wider.
    case 'allowed-once': return mode as SandboxMode
    case 'rejected':
      throw new SandboxEscalationError(
        `the user rejected escalating this ${subject} to "${mode}"; it stays denied, so stop and explain instead of working around it`,
        'SANDBOX_ESCALATION_REJECTED',
      )
    case 'cancelled':
      // A cancelled call keeps its own cancellation so the registry records it as aborted.
      approval.signal?.throwIfAborted()
      throw new SandboxEscalationError(`approval for escalating to "${mode}" was cancelled`, 'SANDBOX_ESCALATION_CANCELLED')
    case 'unavailable':
      throw new SandboxEscalationError(
        `sandbox escalation to "${mode}" requires approval, but no approval channel is available`,
        'SANDBOX_ESCALATION_UNAVAILABLE',
      )
    default: return assertNever(outcome, 'EscalationOutcome')
  }
```

【实现事实】`bash` tool 在真正 spawn 之前调用 `approveEscalation`，把 standing policy 的 mode 作为 `effectiveMode`，并把工具名、call id、agent、signal 交给共享逻辑；返回的 mode 只覆盖这一次 `resolved` policy。

**Evidence** `packages/shell/tool-bash/src/index.ts:299-317`

```ts
  const approveBashEscalation = (
    mode: string,
    justification: string,
    exec: ToolExecution,
    standingPolicy: SandboxExecutionPolicy | undefined,
    environment?: EscalationEnvironment,
  ): Promise<SandboxMode> => {
    const effectiveMode = (standingPolicy as SandboxExecutionPolicy).mode
    return approveEscalation(
      { requestedMode: mode, justification, effectiveMode, subject: 'command', ...environment === undefined ? {} : { environment } },
      {
        approver: ctx.get('approval'),
        agent: exec.agent,
        callId: exec.callId,
        toolName: 'bash',
        signal: exec.signal,
      },
    )
  }
```

## 4. Approval：服务级 gate + durable audit

### 4.1 session policy 在 answerer 之前

【实现事实】`ApprovalPolicy` 只有 `ask` 与 `never`。`never` 在 dispatch 之前直接返回 `rejected`，不依赖 listener 注册顺序；`ask` 的 answerer 链没有 answerer 时落到 `unavailable`。

**Evidence** `packages/interaction/user-approval/src/index.ts:59-72`

```ts
/**
 * A session's approval policy — what happens to an {@link ApprovalService}
 * ask BEFORE any interactive answerer sees it:
 *
 * - `'ask'` (the default) — delegate to the composed answerers; with none
 *   composed the chain falls through to the fail-closed `'unavailable'`.
 * - `'never'` — never prompt anyone: every ask resolves `'rejected'`
 *   deterministically. The strict headless stance (CI, unattended runs) and
 *   the policy whose outcome is knowable without asking.
 */
export type ApprovalPolicy = 'ask' | 'never'
```

### 4.2 审计对必须是 turn-enclosed

【实现事实】`request()` 要求 Session 的 `turnOpen` 为 true；否则抛错且不 append。打开时先 append `approval/asked`，等待 decision 后再 append `approval/decided`。

**Evidence** `packages/interaction/user-approval/src/index.ts:243-262`

```ts
  async request(req: ApprovalRequest): Promise<ApprovalOutcome> {
    const session = req.agent.session
    if (!this.approvalStateOf(session).turnOpen) {
      throw new Error(
        'approval.request() outside an open turn: the approval/asked + approval/decided audit pair '
        + 'must be turn-enclosed (a bare event between turns is crash-tail garbage on reload). '
        + 'Ask from inside the turn that needs the decision.',
      )
    }
    const id = brandString<ApprovalRequestId>(randomUUID())
    session.append('approval/asked', {
      id,
      toolName: req.toolName,
      ...req.callId !== undefined ? { callId: req.callId } : {},
      ...req.reason !== undefined ? { reason: req.reason } : {},
    })
    const outcome = await this.decide(req, session)
    session.append('approval/decided', { id, outcome })
    return outcome
  }
```

### 4.3 fail-closed 的 `decide`

【实现事实】`decide()` 先检查 signal 已 abort → `cancelled`；`never` 在 dispatch 前 → `rejected`；否则把 waterfall 调用包进 `Promise.resolve().then(...)`，把同步 throw 和异步 reject 都归一为 `unavailable`，并把 rogue 返回值也归一为 `unavailable`。

**Evidence** `packages/interaction/user-approval/src/index.ts:294-319`

```ts
  private async decide(req: ApprovalRequest, session: Session): Promise<ApprovalOutcome> {
    const signal = req.signal
    if (signal?.aborted) return 'cancelled'
    // The 'never' policy is decided HERE, before any dispatch: a listener
    // registered with `prepend: true` after this service mounts would sit
    // ahead of any gate LISTENER, so a listener-shaped gate cannot keep the
    // documented promise that 'never' rejects deterministically regardless
    // of registration order — only the service's own request path can.
    if (this.effectivePolicy(session) === 'never') return 'rejected'
    // Enter the promise chain BEFORE dispatching: a listener that throws
    // SYNCHRONOUSLY (before its first await) must land in the same rejection
    // path as an async one — `Promise.resolve(call())` would let it escape
    // the containment into the caller.
    const answer: Promise<ApprovalOutcome> = Promise.resolve().then(
      () => this.ctx.waterfall(
        scopeTarget(req.agent, req.agent), 'approval/request', req,
        () => Promise.resolve<ApprovalOutcome>('unavailable'),
      ),
    ).then(
      // Normalize a rogue (non-vocabulary) answerer return to the fail-closed
      // outcome instead of leaking it into callers' closed-union switches.
      outcome => OUTCOMES.includes(outcome) ? outcome : 'unavailable',
      // A throwing answerer must fail the QUESTION closed, not the caller's
      // tool call open — the seam contains its callbacks.
      () => 'unavailable',
    )
```

【实现事实】请求 signal abort 时 race 掉 answer，立刻 resolve `cancelled`；late answer 被丢弃。

**Evidence** `packages/interaction/user-approval/src/index.ts:320-333`

```ts
    if (signal === undefined) return answer
    return await new Promise<ApprovalOutcome>((resolve) => {
      const onAbort = () => {
        signal.removeEventListener('abort', onAbort)
        resolve('cancelled')
      }
      signal.addEventListener('abort', onAbort, { once: true })
      void answer.then((outcome) => {
        signal.removeEventListener('abort', onAbort)
        // After an abort won the race this resolve is a settled-promise no-op:
        // the late answer is discarded by construction.
        resolve(outcome)
      })
    })
```

### 4.4 通用工具 approval gate

【实现事实】每个 tool call 先跑 `tools/pre-execute` waterfall；返回值是 `ask` 时进入 `serviceAsk`，`allow` 才继续 `checkGuards`。approval 在 tool body 与 guards 之前。

**Evidence** `packages/core/tools/src/pipeline.ts:305-328`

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
      const askResolution = gate.kind === 'ask'
        ? await this.serviceAsk(exec, gate)
        : { decision: gate, approvalCancelled: false }
      const { decision } = askResolution
      if (this.callerCancelled(exec) && askResolution.approvalCancelled) {
        return { kind: 'post-result', exec, result: toolAbortedBeforeDispatchResult() }
      }
      if (decision.kind === 'cancel') {
        return { kind: 'post-result', exec, result: toolAbortedBeforeDispatchResult() }
      }
      const denial = decision.kind === 'allow' ? this.tools.checkGuards(exec) : decision
```

【实现事实】`serviceAsk()` 对「没有 approval service」「没有 agent」「rejected」「cancelled」「unavailable」分别产生不同的 `ApprovalError` code；只有 `allowed-once` 转成 `{kind:'allow'}`。

**Evidence** `packages/core/tools/src/pipeline.ts:572-608`

```ts
    const approval = this.ctx.get('approval')
    if (approval === undefined) {
      return {
        decision: approvalDenial(ask.reason ?? `tool "${exec.name}" requires approval (not yet supported)`, APPROVAL_UNAVAILABLE),
        approvalCancelled: false,
      }
    }
    if (exec.agent === undefined) {
      return {
        decision: approvalDenial(`tool "${exec.name}" requires approval, but the call has no agent to route it through`, APPROVAL_UNAVAILABLE),
        approvalCancelled: false,
      }
    }
    const outcome = await approval.request({
      agent: exec.agent,
      toolName: exec.name,
      callId: exec.callId,
      ...ask.reason !== undefined ? { reason: ask.reason } : {},
      ...ask.displayReason !== undefined ? { displayReason: ask.displayReason } : {},
      signal: exec.signal,
    })
    switch (outcome) {
      case 'allowed-once': return { decision: { kind: 'allow' }, approvalCancelled: false }
      case 'rejected': return {
        decision: approvalDenial(`the user rejected tool "${exec.name}"`, APPROVAL_REJECTED),
        approvalCancelled: false,
      }
      case 'cancelled': return {
        decision: approvalDenial(`approval for tool "${exec.name}" was cancelled`, APPROVAL_CANCELLED),
        approvalCancelled: true,
      }
      case 'unavailable': return {
        decision: approvalDenial(`tool "${exec.name}" requires approval, but no approval channel is available`, APPROVAL_UNAVAILABLE),
        approvalCancelled: false,
      }
      default: return assertNever(outcome, 'ApprovalOutcome')
    }
```

### 4.5 UI 侧：forwarded waterfall + HTTP result

【实现事实】Web UI 的 approval answerer 通过 `ctx.remote.$on('approval/request', ...)` 注册。Host 只转发 allowlist 中的 `approval/request` waterfall。

**Evidence** `packages/api/remotes/src/remote-events.ts:27-34`

```ts
export const API_REMOTE_FORWARDED_EVENTS = [
  { event: 'agent-preset/selected', mode: 'emit' },
  { event: 'approval/request', mode: 'waterfall' },
  { event: 'api-session/activity', mode: 'emit', resources: { session: (sessionId): SessionId => sessionId } },
  { event: 'api-session/added', mode: 'emit', resources: { session: (summary): SessionId => summary.sessionId } },
  { event: 'api-session/error', mode: 'emit', resources: { session: (sessionId): SessionId => sessionId } },
  { event: 'api-session/removed', mode: 'emit', resources: { session: (sessionId): SessionId => sessionId } },
  { event: 'api-session/status', mode: 'emit', resources: { session: (sessionId): SessionId => sessionId } },
```

**Evidence** `packages/client/ui-approval/src/client/index.ts:107-109`

```ts
  ctx.remote.$on('approval/request', function (request, next) {
    return answerApproval(ctx, this, request, next, registerPendingInteraction)
  })
```

【实现事实】`$events/result` 只接受 owner Peer 且 `interactions === 'answer'`；result 必须带 `clientId` 与 `eventId`，且 client 必须是当初接收该事件的 stream。

**Evidence** `packages/api/gateway/src/index.ts:474-493`

```ts
    if (endpoint === REMOTE_EVENT_RESULT_ENDPOINT) {
      try {
        assertPeerLive(peer, endpoint)
        requireInteractions(peer, endpoint)
        // oxlint-disable-next-line typescript/no-unnecessary-condition -- other packages merge non-owner kinds into PrincipalMap.
        if (peer.principal.kind !== 'owner') {
          throw new TypertGatewayError('gateway/invocation-unavailable', endpoint, 'only owner Peers answer forwarded Remote events')
        }
        const result = parseRemoteEventResultPayload(payload)
        const client = this.remoteEventClients.get(result.clientId)
        if (client === undefined) {
          throw new Error('typert gateway: Remote event result identifies no active event stream')
        }
        if (client.peer !== peer) {
          throw new TypertGatewayError(
            'gateway/interactions-forbidden', endpoint,
            'Remote event result belongs to another Peer',
          )
        }
        this.receiveRemoteEventResult(client, result)
```

【实现事实】passive 状态把 pending event 分类成 `approval` / `question` / `other`，来源是 `typertGateway.getPendingRemoteEvents()` 的事件名与 agentId。

**Evidence** `packages/api/session-controller/src/state/controller.ts:164-171`

```ts
  private pendingInput(sessionId: SessionId): readonly SessionPendingInput[] {
    const kinds = new Set<SessionPendingInput>()
    for (const { event, agentId } of this.ctx.typertGateway.getPendingRemoteEvents()) {
      if (String(agentId) !== sessionId) continue
      kinds.add(event === 'approval/request' ? 'approval' : event === 'user-questions/request' ? 'question' : 'other')
    }
    return [...kinds]
  }
```

## 5. Permission preset 与 Agent preset

### 5.1 permission preset：sandbox + approval 的 bundle

【实现事实】permission preset 的每个 entry 只包含 `sandbox`、`approval`、展示字段。默认表是 `workspace-write + ask` 与 `danger-full-access + never`；`custom`/`auto` 保留为派生状态。

**Evidence** `packages/interaction/permission-presets/src/index.ts:160-178`

```ts
export interface Config {
  /**
   * The preset table: name → knob bundle. Defaults to `workspace-write`
   * (workspace-write + ask) and `danger-full-access` (danger-full-access +
   * never). The names `custom` and `auto` are reserved for derived state and
   * the Auto review integration respectively.
   */
  presets: Record<string, PresetSpec>
  /**
   * Default for new sessions. When omitted, the preset matching the composed
   * sandbox and approval defaults is used.
   */
  defaultPreset: Volatile<string | undefined>
}
```

【实现事实】插件加载时要求 `ctx.shell.sandboxMode !== undefined`，即所挂 bash/pwsh executor 必须 confine；否则直接抛错。

**Evidence** `packages/interaction/permission-presets/src/index.ts:239-247`

```ts
    if (ctx.shell.sandboxMode === undefined) {
      throw new Error('permission: the mounted bash executor does not confine (no sandboxMode) — presets bundle a sandbox mode, so composing this plugin over an unconfined executor is a misconfiguration')
    }
    const inferredDefault = this.derive(EMPTY_KNOBS)
    const defaultPreset = config.defaultPreset.get() ?? inferredDefault
    if (defaultPreset === CUSTOM_PRESET) {
      throw new Error('permission: composed sandbox and approval defaults match no preset; configure defaultPreset explicitly')
    }
    this.resolve(defaultPreset)
```

【实现事实】写路径是 `/permission` command：`apply()` 分别调用 `setSandboxMode` 与 `ctx.approval.setPolicy`；listener veto 以 `AggregateError` 返回给调用方。

**Evidence** `packages/interaction/permission-presets/src/index.ts:287-304`

```ts
        handler: ({ agent, rawInput }) => {
          const name = rawInput.trim()
          if (name === '') {
            return { kind: 'success', text: `current preset ${this.current(agent.session)} (available: ${this.names.join(', ')})` }
          }
          if (!this.names.includes(name)) {
            return { kind: 'error', text: `unknown preset "${name}" (available: ${this.names.join(', ')})` }
          }
          try {
            this.apply(agent.session, name, (policy) => { this.ctx.approval.setPolicy(agent, policy) })
            return { kind: 'success', text: `preset ${name}` }
          } catch (error: unknown) {
            // The write path is a dispatch (`sandbox/mode`, `approval/policy`),
            // so a listener veto arrives as an AggregateError; surface the
            // veto reason instead of the aggregate message.
            return { kind: 'error', text: failureMessage(error) }
          }
        },
```

【实现事实】Session 只投影「当前值」，不投影整个 preset 表；catalog 是 process-level Remote。`permissions` key 缺失表示没有 permission service。

**Evidence** `packages/interaction/permission-presets/src/types.ts:66-77`

```ts
declare module '@deepseek-ai/dsh-session-projection/types' {
  interface SessionProjectionMap {
    /**
     * The session's current permission, folded from the three whole-value
     * knob events (`permission/preset`, `sandbox/mode`, `approval/policy`)
     * over the composition defaults. Selectable options come from the
     * process-level catalog Remote. Key absence means no permission service
     * is composed — clients hide the control.
     */
    permissions: PermissionSelection
  }
}
```

### 5.2 agent preset：composition，不是安全边界

【实现事实】`AgentPresetRegistry` 是 `TypertRemoteService`，按 preset id 注册并 eager load 一棵 plugin 树；每个 preset 有独立的 `Scope` 和 revision。

**Evidence** `packages/preset/agent-preset-registry/src/index.ts:53-58`

```ts
export class AgentPresetRegistry extends TypertRemoteService {
  static inject = ['loader', 'sessionProjections', 'agents']
  static Config = z.object({
    default: z.string(),
    selectedDefault: z.string().volatile(),
  })
```

【实现事实】`mountPreset()` 用 `prepareProfileEntries()` 把配置行转成 Loader entries，然后 `tree.root.update(...)` 在 Host 进程内激活整棵 plugin 树；失败或 root-realm service 泄漏会拒绝 mount，但不会限制 plugin 的能力。

**Evidence** `packages/preset/agent-preset-registry/src/mount.ts:204-216`

```ts
export async function mountPreset(ctx: Context, id: string, plugins: PresetDefinition['plugins']): Promise<PresetMount> {
  if (scopeOf(ctx) === undefined) throw new Error('agent-preset: mounting requires a scope')
  await ctx.fiber.await()
  const tree = new PresetTree(ctx)
  ctx.effect(() => () =>{  tree.root.stop() }, 'agent-preset.tree')
  await tree.root.update(prepareProfileEntries(ctx, plugins as EntryOptions[], ctx.baseUrl))
  const audit = await auditRows(tree)
  const leaked = leakedServices(ctx, ctx.fiber)
  if (audit.failed.length > 0) throw new Error(audit.failed.join('\n'))
  if (leaked.length > 0) throw new Error(`Preset services require isolate realms: ${leaked.join(', ')}`)
  const mount = { presetId: id, fiber: ctx.fiber, tree, key: scopeOf(ctx) }
  return mount
}
```

【判断】preset 的「隔离」是 Cordis scope/service 可见性隔离，不是权限隔离。`plugins` 行是任意 Host plugin，能读取 Host 环境、spawn 进程、访问文件系统。真正阻止模型获得额外能力的是 preset 选择了哪些 tool，而不是 preset 本身；如果用户能改 preset YAML/profile，就等于能执行 Host 代码。

## 6. Skill 与 MCP 的作用域

### 6.1 Skill：scope 分层 + invocation policy

【实现事实】skill registry 的分层规则是：registration 按 calling Context 的 scope 入层；read 合并 global 层与 viewing scope 的链；最近层同名直接胜出，rank 只在同一层内决定重复。

**Evidence** `packages/skill/skill/src/index.ts:354-364`

```ts
/**
 * Layered registry of skill providers, the host+per-scope shape the tools
 * registry established. A registration files into the layer of its calling
 * context's scope ({@link scopeOf}): host rows and repository plugins land in
 * the global layer, while a plugin mounted by an agent preset's standing
 * composition lands in that preset's layer. A read merges the global layer
 * with the viewing scope's chain — the nearest layer's entry wins a duplicate
 * name outright, and the rank order decides duplicates only within one layer.
 * It exposes sorted invocation-neutral summaries and loads full skill bodies
 * on demand.
 */
```

【实现事实】`tool-skill` 在模型加载 skill 时检查两次 `isModelInvocable`（catalog summary 与完整 definition）。

**Evidence** `packages/skill/tool-skill/src/index.ts:150-168`

```ts
    async execute(args, exec) {
      if (!isSkillName(args.name)) {
        throw new ToolArgsError([`invalid skill name "${args.name}"`])
      }
      const lookup = exec.agent === undefined ? { signal: exec.signal } : await lookupFor(exec.agent, exec.signal)
      const summary = (await ctx.skills.list(lookup)).find(skill => skill.name === args.name)
      if (!summary || excludedSkills.has(args.name)) {
        throw new SkillError(`skill "${args.name}" is unknown or no longer available`, 'SKILL_NOT_FOUND')
      }
      if (!isModelInvocable(summary)) {
        throw new SkillError(`skill "${args.name}" is not available for model invocation`, 'SKILL_NOT_MODEL_INVOCABLE')
      }
      const skill = await ctx.skills.get(args.name, lookup)
      if (!skill) {
        throw new SkillError(`skill "${args.name}" is unknown or no longer available`, 'SKILL_NOT_FOUND')
      }
      if (!isModelInvocable(skill)) {
        throw new SkillError(`skill "${args.name}" is not available for model invocation`, 'SKILL_NOT_MODEL_INVOCABLE')
      }
```

【实现事实】pre-step catalog 只保留 model-invocable、未被 `excludedSkills` 排除的 skill。

**Evidence** `packages/skill/tool-skill/src/index.ts:230-240`

```ts
  ctx.on('agent/pre-step', async (
    { agent, signal },
    next,
  ): Promise<PreStepDecision> => {
    const decision = await next()
    if (decision.kind === 'reject') return decision
    signal.throwIfAborted()
    const snapshot = await ctx.skills.snapshot(await lookupFor(agent, signal))
    signal.throwIfAborted()
    const skills = snapshot.skills.filter(skill => isModelInvocable(skill) && !excludedSkills.has(skill.name))
```

【判断】skill 是「instructions 注入」，不是 capability 授权。一个 skill 被加载后只是多了文本；它不能直接调用工具，仍要经过正常 tool pipeline 的 approval/sandbox。skill 的 scope 决定「谁能看到/加载」，不决定「加载后能做什么」。

### 6.2 MCP：namespace 是 scope-local，server 进程不在 sandbox 内

【实现事实】MCP client 用一个 WeakMap 以 `scopeOf(ctx) ?? root` 为 key 保存 `serverName` 集合；同一个 Agent scope 内重复 `serverName` 报错，不同 Agent 可复用同名。

**Evidence** `packages/mcp/mcp-client/src/index.ts:52-57`

```ts
/**
 * Live `serverName` reservations per registration scope. Agent-scoped MCP
 * servers may reuse a namespace in another Agent, while global instances and
 * duplicates inside one Agent remain mutually exclusive.
 */
const activeServerNames = new WeakMap<object, Set<string>>()
```

**Evidence** `packages/mcp/mcp-client/src/index.ts:163-178`

```ts
  // Namespace reservations are scope-local; status belongs to the actual
  // Fiber and survives its reloads and final disposal.
  let status!: ReturnType<typeof registerStatusCell>
  ctx.effect(() => {
    const owner = scopeOf(ctx) ?? ctx[Context.root]
    let names = activeServerNames.get(owner)
    if (!names) {
      names = new Set()
      activeServerNames.set(owner, names)
    }
    if (names.has(config.serverName)) {
      throw new Error(
        `mcp-client: serverName "${config.serverName}" is already in use by another mcp-client instance — pick a unique serverName in cordis.yml`,
      )
    }
    names.add(config.serverName)
```

【实现事实】MCP 的模型可见 tool name 是 `(serverName, rawName)` 的确定性函数；冲突时加 12-hex hash 后缀。

**Evidence** `packages/mcp/mcp-client/src/tools.ts:155-161`

```ts
export function publicToolName(serverName: string, rawName: string): string {
  const joined = `mcp__${serverName}__${rawName}`
  const normalized = joined.replace(INVALID_NAME_CHARS, '_')
  if (normalized === joined && normalized.length <= MAX_PUBLIC_NAME_LENGTH) return normalized
  const hash = createHash('sha256').update(`${serverName}\0${rawName}`).digest('hex').slice(0, HASH_LENGTH)
  return `${normalized.slice(0, MAX_PUBLIC_NAME_LENGTH - HASH_LENGTH - 1)}_${hash}`
}
```

【实现事实】桥接层把每个 MCP tool 作为普通 `ToolDefinition` 注册进 `opts.registrar.register`（或 on-demand loader）；调用时通过 SDK `client.callTool()` 发给 MCP server。

**Evidence** `packages/mcp/mcp-client/src/tools.ts:200-208`

```ts
  // Phase 1: fetch and build the next generation without touching the registry.
  const definitions = new Map<string, { rawName: string; definition: ToolDefinition }>()
  const sends = new Map<string, McpToolSend>()
  const response = client.getServerCapabilities()?.tools === undefined
    ? { tools: [] }
    : await client.listTools(undefined, { cacheMode: 'refresh', signal: opts.signal })
  const outputValidators = new AjvJsonSchemaValidator()
  for (const tool of response.tools) {
    const publicName = publicToolName(opts.serverName, tool.name)
```

**Evidence** `packages/mcp/mcp-client/src/tools.ts:282-289`

```ts
    if (opts.loader === undefined) {
      for (const [publicName, { definition }] of definitions) {
        disposers.set(publicName, opts.registrar.register(ctx, definition))
      }
    } else {
      const offered = new Map([...definitions.values()].map(({ rawName, definition }) => [rawName, definition]))
      disposers.set(opts.loader.name, opts.loader.publish(offered))
    }
```

【实现事实】stdio MCP transport 直接 `new StdioClientTransport({ command, args, env, cwd })`；它只做 ambient env scrub，不经过 `ctx.sandbox.confine`。MCP server 是 operator 声明的 trusted subprocess，不在模型的 workspace-write 沙箱内。

**Evidence** `packages/mcp/mcp-client/src/transport.ts:33-50`

```ts
export function createTransport(config: Config, fetch?: FetchLike, authProvider?: AuthProvider): Transport {
  switch (config.transport) {
    case 'stdio':
      return new StdioClientTransport({
        command: config.command,
        args: config.args,
        env: buildChildEnv(config.env),
        cwd: config.cwd,
      })
    case 'streamable-http':
      return new StreamableHTTPClientTransport(
        new URL(config.url),
        { requestInit: { headers: config.headers }, ...fetch === undefined ? {} : { fetch },
          ...authProvider === undefined ? {} : { authProvider, onInsufficientScope: 'throw' },
        },
      )
  }
}
```

**Evidence** `packages/mcp/mcp-client/src/transport.ts:15-23`

```ts
/**
 * The subprocess seam's scrubbed parent env (credential-shaped and stale
 * `DSH_*` names dropped), plus the spec's explicit env. The MCP SDK owns the
 * actual spawn, so this transport shares the scrub definition rather than the
 * spawn path.
 */
function buildChildEnv(extra: Record<string, string>): Record<string, string> {
  return { ...scrubbedParentEnv(), ...extra }
}
```

【判断】MCP 的威胁模型是「operator 信任 server 配置」，而不是「sandbox 不可信 server」。对 SaaS 这是明确边界：不能在多租户 Host 上让租户提供任意 `command`，否则等于任意 Host 代码执行。

## 7. Identity / Account 边界

### 7.1 稳定产品：单 owner

【实现事实】`remote-connection` 在启动时创建一个 `principal: {kind:'owner'}` 的 Peer；认证 provider 对任何通过浏览器 cookie 的请求都返回这同一个 Peer。

**Evidence** `packages/client/remote-connection/src/index.ts:105-111`

```ts
    const auth = await RemoteBrowserAuth.create(ctx.credentials, this.config.cookieMaxAgeDays)
    if (this.stopped) return
    const peer = ctx.connection.createPeer({ principal: { kind: 'owner' } })
    ctx.effect(function* (this: RemoteConnection) {
      yield ctx.connection.authentication.register({
        authenticate: request => !this.stopped && auth.isAuthenticated(request, ctx.webServer.protocol === 'https:') ? peer : undefined,
      })
```

【实现事实】Remote login 的 owner-only 方法（`status/create/cancel/loginUrl/pairingRequests/decidePairing`）都调用 `requireOwner()`；拒绝条件就是 `principal.kind !== 'owner'`。

**Evidence** `packages/client/remote-connection/src/index.ts:278-283`

```ts
  private requireOwner(): void {
    if (this.ctx.invocation?.peer.principal.kind !== 'owner') {
      throw new RemoteError('remote-connection/owner-required', 'Only an authenticated owner can authorize browser access.', {})
    }
    if (this.stopped) throw new RemoteError('remote-connection/disposed', 'Remote login is no longer available.', {})
  }
```

【实现事实】浏览器 session cookie 的 payload 只有 `version/authority/issuedAt/expiresAt`；没有 user id、role 或 tenant 字段。

**Evidence** `packages/client/remote-connection/src/remote-auth.ts:29-34`

```ts
interface CookiePayload {
  readonly version: typeof VERSION
  readonly authority: string
  readonly issuedAt: number
  readonly expiresAt: number
}
```

### 7.2 非 owner policy 是通用 seam，但内建产品没启用

【实现事实】`registerPolicy` 的类型参数显式排除 `owner`；每个非 owner kind 只能有一个 policy。`decide()` 对 owner 直接 allow。

**Evidence** `packages/api/remote-access/src/index.ts:153-166`

```ts
  registerPolicy<K extends Exclude<keyof PrincipalMap, 'owner'>>(kind: K, policy: RemoteAccessPolicy<PrincipalMap[K]>): () => void {
    const policies = this.policies
    if (policies.has(kind)) throw new Error(`remote access: principal kind ${JSON.stringify(kind)} already has a policy`)
    const entry: PolicyEntry = { kind, policy }
    const dispose = this.ctx.effect(() => {
      policies.set(kind, entry)
      this.invalidate()
      return () => {
        policies.delete(kind)
        this.invalidate()
      }
    }, `remoteAccess.registerPolicy(${JSON.stringify(kind)})`)
    return () => { void dispose() }
  }
```

【实现事实】`decide()` 的 owner 分支直接 allow；没有 policy 的非 owner 一律 `no-allow`。

**Evidence** `packages/api/remote-access/src/index.ts:199-206`

```ts
  decide(request: RemoteAccessRequest<Principal>): RemoteAccessDecision {
    const { principal, action } = request
    // oxlint-disable-next-line typescript/no-unnecessary-condition -- other packages merge non-owner kinds into PrincipalMap.
    if (principal.kind === 'owner' || action === FOLLOW_ACTION) return ALLOW
    const entry = this.policies.get(principal.kind)
    if (entry === undefined) return NO_ALLOW
    const bindings = this.bindingsOf(entry, principal, action)
    if (bindings === undefined) return POLICY_FAILED
```

【实现事实】仓库内唯一注册非 owner policy 的稳定位置是 experimental LiveShare：`share-viewer` principal 与 `createViewerAccessPolicy`。

**Evidence** `packages/experimental/liveshare/src/host/share-host.ts:343-345`

```ts
  ctx.inject(['remoteAccess'], (scope) => {
    scope.remoteAccess.registerPolicy('share-viewer', createViewerAccessPolicy(accessFacts))
  })
```

**Evidence** `packages/experimental/liveshare/src/host/viewer-principal.ts:16-21`

```ts
declare module '@deepseek-ai/dsh-typert-protocol' {
  interface PrincipalMap {
    /** One reader of one LiveShare share, as the Relay asserted it. */
    'share-viewer': ShareViewerPrincipal
  }
}
```

【判断】DSH 已经有「一个 Host 多个 caller、按 resource 授权」的机制，但稳定产品的 identity 只有一个。SaaS 不能只启用 `remoteAccess`；还需要认证 provider、principal kind、resource 映射与 writer/lease 隔离。

### 7.3 Account：Host-local grant，不是用户目录

【实现事实】account grant 存在 credentials 的 `deepseek-account-platform/default` key；payload 是 `{version,token,issuer}`，issuer 必须匹配当前配置的 platform origin，否则删除记录。

**Evidence** `packages/account/deepseek-account/src/index.ts:33-35`

```ts
const KEY = credentialKey('deepseek-account-platform', 'default')
const DEVICE = credentialKey('deepseek-account-platform', 'device')
const grant = z.object({ version: z.literal(1), token: z.string().min(1), issuer: z.url() })
```

【实现事实】`resolveToken()` 只对配置的 `inferenceOrigin` 返回 token；其他 origin、带 username/password 的 URL、或 issuer 不匹配的 grant 都返回 `undefined`。

**Evidence** `packages/account/deepseek-account/src/index.ts:455-471`

```ts
  private async resolveToken(url: string): Promise<string | undefined> {
    if (this.closed || this.removing !== undefined) return undefined
    const destination = new URL(url)
    if (destination.origin !== this.inferenceOrigin || destination.username || destination.password) return undefined
    const record = await this.ctx.credentials.readRecord(KEY)
    if (record === undefined) return undefined
    if (record.kind !== 'grant') throw new PlatformAuthError('storage')
    const result = grant.safeParse(record.payload)
    if (!result.success) throw new PlatformAuthError('storage')
    // Development grants cannot authenticate production model or file requests.
    const issuer = new URL(result.data.issuer)
    if (result.data.token.startsWith('dsh_mock_')) return undefined
    if (this.inferenceOrigin === 'https://api.deepseek.com') {
      if (['localhost', '127.0.0.1', '[::1]'].includes(issuer.hostname)) return undefined
    } else if (issuer.origin !== this.origin) return undefined
    return result.data.token
  }
```

【实现事实】account token 只通过 Host-only 的 `AccountRequestCredential` 释放；`getPlatformSession()` 返回的 token 也是 Host service 方法，不是 `@Remote`。

**Evidence** `packages/account/deepseek-account/src/index.ts:424-436`

```ts
  async getPlatformSession(): Promise<PlatformSession | null> {
    const lifetime = this.detailsLifetime
    const stored = await this.readCurrentGrant(lifetime)
    if (stored === null || lifetime.signal.aborted) return null
    // Deployment headers only; the consuming client adds the identity of its own UI.
    const requestHeaders = { ...this.accountRequestHeaders }
    // Identity comes from the profile read for this same grant; an unknown ID requires disposable
    // browser storage. A replaced credential never publishes the account its predecessor named.
    return { origin: this.origin, token: stored.token,
      userId: this.lastProfile?.token === stored.token ? this.lastProfile.profile.value.id || null : null,
      ...(this.embeddedPageDist ? { embeddedPageDist: this.embeddedPageDist } : {}),
      requestHeaders }
  }
```

【实现事实】`platformHeaders()` 拒绝 `authorization`、`x-dsh-auth-token`、`host`、`content-length`、`transfer-encoding`、`connection`、`content-type` 等保留 header。

**Evidence** `packages/account/deepseek-account/src/protocol.ts:67-79`

```ts
export function platformHeaders(values: Record<string, string>): Record<string, string> {
  const headers = new Headers()
  const names = new Set<string>()
  for (const [name, value] of Object.entries(values)) {
    const key = name.toLowerCase()
    if (['authorization', ACCOUNT_TOKEN_HEADER, 'host', 'content-length', 'transfer-encoding', 'connection', 'content-type'].includes(key)
      || names.has(key)) throw new Error('account: requestHeaders contains a reserved or duplicate header')
    names.add(key)
    try { headers.set(name, value) }
    catch { throw new Error('account: requestHeaders contains an invalid header') }
  }
  return Object.fromEntries(headers)
}
```

### 7.4 `anonymous-user-id` 不是认证

【实现事实】telemetry/feedback 用的 anonymous id 是 `$DSH_HOME/.anonymous-user-id` 里的随机 UUID；它按 harness home 去重，不来自 hostname/IP/git remote，也不是凭证。

**Evidence** `packages/identity/anonymous-user-id/src/index.ts:1-17`

```ts
/**
 * Per-harness-home anonymous user id shared by telemetry and feedback.
 *
 * The id is a random UUID persisted as a bare line in `.anonymous-user-id` inside the
 * harness home resolved by {@link resolveDshHome} (`$DSH_HOME` > `~/.dsh`),
 * and never derived from the hostname, network address, git remote, or any
 * other identifying source. It is scoped to the harness home, not the
 * machine: every process sharing one `$DSH_HOME` reports the same id, and
 * deleting the file mints a fresh identity on the next launch.
 *
 * Reads and writes are synchronous so boot-time and command consumers can
 * use one API. The result is memoized per resolved file path: one process
 * touches the disk once, and a file deleted mid-run keeps the process's id
 * until the next launch.
 *
 * @module @deepseek-ai/dsh-anonymous-user-id
 */
```

【判断】因此当前 DSH 不存在「登录用户 A 与用户 B 的会话隔离」。Account sign-in 只解决「Host 代表 owner 去调用 DeepSeek Platform」，不解决「Host 上多个用户各自拥有 Session」。这是 SaaS 化最根本的边界缺口。

### 7.5 `guard/` 不是权限边界

【实现事实】`repeat-tool-reminder` 明确声明自己只 enrich post-execute decision，不 veto/rewrite。

**Evidence** `packages/guard/repeat-tool-reminder/src/index.ts:1-7`

```ts
/**
 * Advisory per-agent detector for model-direct repeat calls. It enriches post-execute decisions
 * with logged model context without vetoing or rewriting calls. Configuration
 * and chain semantics live in the package README; rationale lives in the
 * repeat-tool-reminder Agent Note.
 * @module @deepseek-ai/dsh-repeat-tool-reminder
 */
```

【实现事实】`timeout-policy` 只是给声明了 `timeoutMs` 的 tool 加 deadline，并把超时映射为 `TOOL_TIMEOUT`。

**Evidence** `packages/guard/timeout-policy/src/index.ts:55-60`

```ts
export function apply(ctx: Context): void {
  ctx.on('tools/execute', async (exec, next): Promise<ToolExecutionResult> => {
    const timeoutMs = exec.definition?.timeoutMs
    // A tool that declares no budget: no deadline, delegate unchanged.
    if (timeoutMs === undefined) return next()
```

## 8. 对 SaaS / 多进程的不变量与缺口

| # | 不变量/缺口 | 含义 | 证据 |
|---|---|---|---|
| INV-01 | 一个 Session 同时只有一个 writer | 多进程共享 Session 必须做 lease/路由 | `packages/session/session-persistence/src/index.ts:182-197` |
| INV-02 | 所有 Remote call 的 principal 由 Host 进程创建 Peer 时固定 | wire 无法伪造 principal；但没有「登录用户」概念 | `packages/typert/protocol/src/types.ts:463-483` |
| INV-03 | 稳定产品只有 `owner` principal | 多用户必须先加 principal kind + auth provider | `packages/typert/protocol/src/types.ts:450-461` |
| INV-04 | Session resource resolver 对所有 namespace 生效 | 新增 Session API 只要首参有 `sessionId/address` 就受 `session` resource 约束 | `packages/api/session-controller/src/session-resource.ts:11-22` |
| INV-05 | 非 owner 的 list/search/control 是结果级过滤 | 查询仍全局执行，存在成本与侧信道 | `packages/api/session-controller/src/index.ts:214-218` |
| INV-06 | 沙箱 policy 由 Session 决定，不由 caller 决定 | 同一 Host 上不同 Session 可以有不同 mode；没有 per-tenant 默认 | `packages/sandbox/sandbox-policy/src/index.ts:211-224` |
| INV-07 | escalation grant 只对一次调用有效 | 不能把「用户批准过一次」缓存成长期权限 | `packages/sandbox/sandbox/src/escalation.ts:259-278` |
| INV-08 | permission/sandbox/approval 都是 per-session knob | 多租户需要决定 tenant 默认值与 owner 覆盖关系 | `packages/interaction/permission-presets/src/index.ts:160-178` |
| INV-09 | MCP server 是 operator-trusted 子进程 | 多租户不能允许租户提供任意 `command` | `packages/mcp/mcp-client/src/transport.ts:33-50` |
| INV-10 | agent preset 可执行 Host plugin | preset 编辑权 = Host 代码执行权 | `packages/preset/agent-preset-registry/src/mount.ts:204-216` |
| INV-11 | account grant 是 Host-global、单 issuer | 多账号需要 per-tenant credential key 与 account service 分区 | `packages/account/deepseek-account/src/index.ts:33-35` |

## 9. 未决问题与限制

- **approval 的所有权不是租户感知的。** answerer 只按 agent/session 路由；`ApprovalService` 不知道 caller principal。若一个 Host 服务多个用户，审批必须按「谁拥有这个 Session/Agent」路由。

  **Evidence** `packages/interaction/user-approval/src/index.ts:129-150`

  ```ts
  export interface ApprovalRequest extends ApprovalRequestEvent {
    /**
     * The agent on whose behalf the question is asked. Routes the question (a
     * UI answerer only answers for agents it owns) and receives the audit
     * events on its session log.
     */
    readonly agent: Agent
    /** The tool the question is about (presentation and audit). */
    readonly toolName: string
    /**
     * The exact tool call being decided, when the asker has one — lets a UI
     * attach the prompt to the tool call it already streamed.
     */
    readonly callId?: ToolCallId
    /** The asker's human-readable explanation of WHY it is asking. */
    readonly reason?: string
    /**
     * Aborting withdraws the question: the request settles `'cancelled'`
     * immediately and a late answer from a still-pending answerer is discarded.
     */
    readonly signal?: AbortSignal
  }
  ```

- **`danger-full-access` + `approval: never` 是合法 preset。** base bundle 的 `danger-full-access` 条目就是这组值；一旦 Session 切到该 preset，所有 approval ask 都自动拒绝，而沙箱完全不限制。它不是漏洞（是显式选择），但 SaaS 不能在 tenant 可写配置里暴露这个组合。

  **Evidence** `packages/bundle/base/cordis.patch.yml:280-292`

  ```yaml
      - id: permission
        name: '@deepseek-ai/dsh-permission-presets'
        config:
          presets:
            read-only:
              sandbox: read-only
              approval: ask
            workspace-write:
              sandbox: workspace-write
              approval: ask
            danger-full-access:
              sandbox: danger-full-access
              approval: never
  ```

- **control stream 与 forwarded event queue 都没有 per-connection 上限。** `ControlQueue` 对每个 open stream 无界缓冲；forwarded event 的 `RemoteEventQueue` 也是无界 `Deque`。

  **Evidence** `packages/api/session-controller/src/control.ts:82-93`

  ```ts
  class ControlQueue {
    private readonly buffer = new Deque<SessionControlFrame>()
    private wake: (() => void) | undefined
    private done = false

    push(frame: SessionControlFrame): void {
      if (this.done) return
      this.buffer.pushBack(frame)
      const wake = this.wake
      this.wake = undefined
      wake?.()
    }
  }
  ```

- **技能/预设的「scope」不是安全边界。** scope 只控制 service/registration 的可见性；`mountPreset` 用 `leakedServices()` 拒绝 root-realm 泄漏，但这只是 composition 完整性检查，不是权限模型。

  **Evidence** `packages/preset/agent-preset-registry/src/mount.ts:69-83`

  ```ts
  export function leakedServices(ctx: Context, mount: Fiber): string[] {
    const store = ctx.reflect.store
    const rootIsolate = ctx[Context.root][Context.isolate]
    const leaked: string[] = []
    for (const key of Object.getOwnPropertySymbols(store)) {
      const impl = store[key]
      /* v8 ignore next -- cordis deletes a store slot on disposal rather than
         clearing it, so an own symbol always resolves; the guard exists only
         because the store's index signature is optional. */
      if (impl === undefined) continue
      if (!withinFiber(impl.ctx.fiber, mount)) continue
      if (rootIsolate[impl.name] === key) leaked.push(impl.name)
    }
    return leaked.sort((left, right) => left.localeCompare(right))
  }
  ```

- **MCP OAuth 与手写 Authorization 互斥**，但 MCP server 自身的权限（它能读什么、能写什么）不由 DSH 约束；DSH 只约束模型如何调用它。

  **Evidence** `packages/mcp/mcp-client/src/index.ts:151-157`

  ```ts
  export async function apply(ctx: Context, config: Config): Promise<void> {
    if (hasOAuthWithAuthorizationHeader(config)) {
      throw new Error('MCP OAuth and an Authorization header cannot be configured together')
    }
    const oauth = config.transport === 'streamable-http' && config.oauth !== undefined
      ? new McpOAuthCredentials(ctx, config.oauth)
      : undefined
  ```

## Files read

- `packages/sandbox/README.md`
- `packages/sandbox/sandbox/src/index.ts`
- `packages/sandbox/sandbox/src/escalation.ts`
- `packages/sandbox/sandbox/src/roots.ts`（README 引用）
- `packages/sandbox/sandbox-policy/src/index.ts`
- `packages/sandbox/sandbox-local/README.md`
- `packages/sandbox/sandbox-local/src/profiles.ts`
- `packages/shell/bash-sandbox/src/index.ts`
- `packages/shell/tool-bash/src/index.ts`（escalation/approval 部分）
- `packages/fs/fs-sandbox/src/index.ts`
- `packages/interaction/user-approval/src/index.ts`
- `packages/interaction/user-approval/src/types.ts`
- `packages/core/tools/src/pipeline.ts`
- `packages/core/tools/src/error-codes.ts`
- `packages/api/remotes/src/remote-events.ts`
- `packages/client/ui-approval/src/client/index.ts`
- `packages/api/gateway/src/index.ts`（forwarded event result 部分）
- `packages/api/session-controller/src/state/controller.ts`
- `packages/api/session-controller/src/session-resource.ts`
- `packages/interaction/permission-presets/src/index.ts`
- `packages/interaction/permission-presets/src/types.ts`
- `packages/preset/README.md`
- `packages/preset/agent-preset-registry/README.md`
- `packages/preset/agent-preset-registry/src/index.ts`
- `packages/preset/agent-preset-registry/src/mount.ts`
- `packages/skill/README.md`
- `packages/skill/skill/src/index.ts`
- `packages/skill/tool-skill/src/index.ts`
- `packages/mcp/mcp-client/src/index.ts`
- `packages/mcp/mcp-client/src/config.ts`
- `packages/mcp/mcp-client/src/transport.ts`
- `packages/mcp/mcp-client/src/tools.ts`
- `packages/mcp/mcp-client/src/host.ts`
- `packages/mcp/mcp-account/src/index.ts`
- `packages/typert/protocol/src/types.ts`
- `packages/credentials/credentials/src/index.ts`
- `packages/credentials/credentials/src/types.ts`
- `packages/account/deepseek-account/src/index.ts`
- `packages/account/deepseek-account/src/types.ts`
- `packages/account/deepseek-account/src/protocol.ts`
- `packages/account/deepseek-auth/src/index.ts`
- `packages/identity/anonymous-user-id/src/index.ts`
- `packages/client/remote-connection/src/index.ts`
- `packages/client/remote-connection/src/remote-auth.ts`
- `packages/api/remote-access/src/index.ts`
- `packages/api/remote-access/src/types.ts`
- `packages/api/remote-access/src/client/state.ts`
- `packages/experimental/liveshare/src/host/share-host.ts`
- `packages/experimental/liveshare/src/host/viewer-principal.ts`
- `packages/bundle/base/cordis.patch.yml`
- `packages/guard/README.md`
- `packages/guard/repeat-tool-reminder/src/index.ts`
- `packages/guard/timeout-policy/src/index.ts`
