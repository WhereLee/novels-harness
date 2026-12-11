# 11 · API、传输与 Client 投影

> 本页回答四个问题：DSH 的 Host API 以什么物理载体暴露；`SessionController` 如何拥有 Session 与激活 Agent；投影/事件 frame 如何跨连接；Client 如何把 Host 投影还原成 UI 状态并跨断线恢复。
> 范围：`packages/api/gateway`、`packages/api/session-controller`、`packages/session/session-projection(-cache)`、`packages/client/connection` 与 `packages/client/ui-session` 的读模型，以及 `apps/web` 的入口 glue。不逐页分析 UI 组件。
> 依赖：[03-session](03-session.md)、[06-tools](06-tools.md)、[13-security-runtime](13-security-runtime.md)。

## 1. 结论摘要

| # | 结论 | 证据 |
|---|---|---|
| API-01 | Host API 有两条物理通道：unary 调用走 HTTP `POST /api/<namespace>/<method>`；所有 logical stream 走同一个 WebSocket `/api/remote.mux`，由 `open/item/end/cancel` 与 `item/error/end` frame 复用 | `packages/api/gateway/src/index.ts:255-261`, `packages/api/gateway/src/stream-protocol.ts:7-17` |
| API-02 | Gateway 在解析 lookup/Context、激活任何 Service 之前先做 `remoteAccess.decide()`；被拒绝的调用不会产生副作用 | `packages/api/gateway/src/index.ts:770-803` |
| API-03 | `SessionController` 是 `TypertRemoteService`（namespace `session`），是 Session 业务 API 的唯一 Remote owner；Agent 的创建/恢复集中在 `ApiSessionAgentController`，按 `SessionId` 单飞 | `packages/api/session-controller/src/index.ts:82-96`, `src/agent.ts:165-186` |
| API-04 | `follow` 是「snapshot + 连续 durable events + 可选 assistant-stream」；`control` 是「baseline + 每事件 projection delta」；`observeEvent/observeProjections/observeState` 是不带 baseline 的纯订阅 | `packages/api/session-controller/src/types.ts:488-500`, `src/types.ts:524-527`, `src/types.ts:594-605` |
| API-05 | 投影只在 Host 计算；Client 不做 domain folding。`ProjectionValueStore` 以 `seq` 做 higher-seq-wins，`cached` 行无 seq、永远让位给 `sequenced` 行 | `packages/api/session-controller/src/client/sessions/projection-store.ts:59-70`, `src/client/sessions/projection-store.ts:153-166` |
| API-06 | UI 通过 `useProjection(key)`/`faceOf(key)` 直接订阅 Host 已算好的 whole value；Session 标准属性绑定把 `projection` 映射到 `binding.session.projections.faceOf(key)` | `packages/client/ui-session/src/client/index.ts:255-268` |
| API-07 | 断线重连以 Connection generation 为单位：`RemoteStream` 只在 `gateway/carrier-lost` 上重开；`RemoteJournalStream` 用 seq 连续性和 repair page 修缺口；`RemoteSnapshotStream` 在新 baseline 被接受前保留旧值 | `packages/api/gateway/src/client/remote-stream.ts:136-147`, `src/client/journal-stream.ts:313-330`, `src/client/snapshot-stream.ts:67-84` |
| API-08 | 新 Host generation 到达时 Client 先清空所有 projection store 和列表 mutation，再重新拉 list/projections 并重启 control stream；assistant-stream revision 必须逐个连续 | `packages/api/session-controller/src/client/sessions/manager.ts:739-753`, `src/client/index.ts:137-149`, `src/client/transport.ts:241-249` |
| API-09 | 内建产品只有一个 caller identity：`owner`。`PrincipalMap` 只声明 `owner`；配对/远程浏览器最终都拿到同一个 `owner` Peer。非 owner 的 policy seam 只有实验性 LiveShare 在用 | `packages/typert/protocol/src/types.ts:450-461`, `packages/client/remote-connection/src/index.ts:105-111`, `packages/experimental/liveshare/src/host/share-host.ts:343-345` |
| API-10 | Session 是单 writer：持久化 `write` open 原子地取得 single-writer ownership，已存在 writer 时拒绝；因此当前 runtime 天然是「一个 Host 进程拥有一个 Session」 | `packages/session/session-persistence/src/index.ts:182-197`, `src/errors.ts:30-37` |

## 2. API 表面与物理载体

### 2.1 两层 RPC：unary HTTP 与 multiplexed WebSocket

【实现事实】Gateway 把 `/api` 注册为 Connection 的共享 RPC channel。Connection 只负责 envelope、认证、Peer；Gateway 负责 endpoint claim 与业务 dispatch。

**Evidence** `packages/api/gateway/src/index.ts:255-261`

```ts
    ctx.inject(['connection'], (connectionCtx) => {
      connectionCtx.connection.rpc.intercept(
        '/api',
        endpoint => this.claimsEndpoint(endpoint),
        (endpoint, payload, signal, peer) => this.dispatchRpc(endpoint, payload, signal, peer),
      )
    })
```

【实现事实】unary 的 wire envelope 是 `client-request` / `server-response`，携带 `rpcId`、`method` 与不透明的 `payload`；成功/失败统一为 `ok` union。

**Evidence** `packages/client/connection/src/rpc.ts:79-92`

```ts
/** Full request envelope carried by Connection RPC transports. */
export interface ClientRequest {
  readonly type: 'client-request'
  readonly rpcId: RpcId
  readonly method: string
  readonly payload: unknown
}

/** Full response envelope carried by Connection RPC transports. */
export interface ServerResponse {
  readonly type: 'server-response'
  readonly rpcId: RpcId
  readonly result: ConnectionRpcResult<unknown>
}
```

【实现事实】所有 logical stream 共用 `/api/remote.mux` 一个 upgrade route，且 route 要求 `auth: 'required'`。每个 stream 由 Client 生成 `streamId`，在 socket 内复用。

**Evidence** `packages/api/gateway/src/index.ts:275-286`

```ts
        webCtx.effect(function* () {
          yield async () => {
            await mux.close()
          }
          const route: WebUpgradeRoute = {
            path: REMOTE_STREAM_MUX_PATH,
            auth: 'required',
            handler: (req, socket, head, peer) => {
              mux.handleUpgrade(req, socket, head, peer as PeerScope)
            },
          }
          yield webCtx.webServer.registerUpgrade(route)
```

**Evidence** `packages/api/gateway/src/stream-protocol.ts:7-17`

```ts
/** Exact WebSocket route carrying every Typert Remote stream. */
export const REMOTE_STREAM_MUX_PATH = '/api/remote.mux'

/** Gateway-internal logical stream carrying application-selected Cordis events. */
export const REMOTE_EVENT_STREAM_ENDPOINT = '$events'

/** Gateway-internal unary endpoint returning one Client Remote Event outcome. */
export const REMOTE_EVENT_RESULT_ENDPOINT = '$events/result'

/** Empty standard Remote payload used to open the forwarded-event stream. */
export const REMOTE_EVENT_STREAM_PAYLOAD = { args: {} } as const
```

【实现事实】WebSocket 的 frame 是逻辑 stream 级别的最小协议：Client→Host 为 `open`/`item`/`end`/`cancel`，Host→Client 为 `item`/`error`/`end`。`error` 只带 `{code,message,details}`。

**Evidence** `packages/api/gateway/src/stream-protocol.ts:235-245`

```ts
export type RemoteStreamClientMessage =
  | {
    readonly type: 'open'
    readonly streamId: string
    readonly endpoint: string
    readonly payload: unknown
  }
  | { readonly type: 'item'; readonly streamId: string; readonly value?: unknown }
  | { readonly type: 'end'; readonly streamId: string }
  | { readonly type: 'cancel'; readonly streamId: string }
```

**Evidence** `packages/api/gateway/src/stream-protocol.ts:254-258`

```ts
export type RemoteStreamServerMessage =
  | { readonly type: 'item'; readonly streamId: string; readonly value?: unknown }
  | { readonly type: 'error'; readonly streamId: string; readonly error: RemoteStreamFailure }
  | { readonly type: 'end'; readonly streamId: string }
```

【实现事实】Host 的 socket 与 Peer 绑定：upgrade 时拿到的 `PeerScope` 被 `bindPeer()` 固定到 socket，Peer scope dispose 会关闭 socket；socket 上每个 stream 都继承同一 Peer。

**Evidence** `packages/api/gateway/src/stream-server.ts:98-109`

```ts
  handleUpgrade(req: IncomingMessage, socket: Duplex, head: Buffer, peer: PeerScope): void {
    this.server.handleUpgrade(req, socket, head, (websocket) => {
      const release = bindPeer(websocket, peer)
      if (release === undefined) return
      const alive = (): void => { this.missedHeartbeats.set(websocket, 0) }
      alive()
      this.startHeartbeat()
      const bound: BoundStreamOpener = (endpoint, payload, uplink, control, window) =>
        this.open(endpoint, payload, uplink, peer, control, window)
      const connection = new RemoteStreamMuxConnection(
        websocket, bound, this.failure, this.streamInboxBytes, this.streamOutboxBytes, this.compression, alive,
      )
```

【判断】这是一个「一个进程一个 Host、多条连接、多个 logical stream」的 carrier 设计；stream 不拥有独立 HTTP 连接，因此单个慢 socket 的 outbox 会同时暂停其上的多个 stream，而不是跨连接隔离。

### 2.2 dispatch 顺序：access → lookup → Service 激活

【实现事实】`prepareInvocation` 先校验 Peer 存活、解析 descriptor、校验参数；然后在非 owner 情况下解析 resources 并询问 `remoteAccess.decide()`。注释明确说明 access 先于 lookup resolution，因此拒绝不会激活任何东西。

**Evidence** `packages/api/gateway/src/index.ts:770-782`

```ts
  private async prepareInvocation(
    request: InvokeRemoteRequest,
    control: AbortController,
  ): Promise<PreparedInvocation> {
    const endpoint = endpointOf(request.namespace, request.method)
    assertPeerLive(request.peer, endpoint)
    const descriptor = this.resolveDescriptor(request.namespace, request.method, endpoint)
    assertExactArguments(request.args, descriptor, endpoint)
    const validated = validateArguments(descriptor, request.args, endpoint)
    // Access precedes lookup resolution, so a refused call activates nothing.
    // oxlint-disable-next-line typescript/no-unnecessary-condition -- other packages merge non-owner kinds into PrincipalMap.
    if (request.peer.principal.kind !== 'owner') {
```

**Evidence** `packages/api/gateway/src/index.ts:797-804`

```ts
      if (decision.kind === 'deny') {
        throw new RemoteError('remote-access/denied', `remote access: ${endpoint}: access denied (${decision.reason})`, {
          action: endpoint,
          reason: decision.reason,
        })
      }
    }
    const receiverContext = await this.resolveReceiverContext(descriptor, validated, endpoint)
```

【实现事实】非 owner 的 allowed 条件是：principal kind 有 policy；对请求列出的**每一个** resource，都存在一个 binding 同时满足 resource 相同、role.actions 包含该 action、且无 condition 或 condition 返回 allow；否则 deny。

**Evidence** `packages/api/remote-access/src/index.ts:199-221`

```ts
  decide(request: RemoteAccessRequest<Principal>): RemoteAccessDecision {
    const { principal, action } = request
    // oxlint-disable-next-line typescript/no-unnecessary-condition -- other packages merge non-owner kinds into PrincipalMap.
    if (principal.kind === 'owner' || action === FOLLOW_ACTION) return ALLOW
    const entry = this.policies.get(principal.kind)
    if (entry === undefined) return NO_ALLOW
    const bindings = this.bindingsOf(entry, principal, action)
    if (bindings === undefined) return POLICY_FAILED
    for (const resource of request.resources) {
      const evaluation = this.evaluate(entry, bindings, action, resource, request.args)
      switch (evaluation.kind) {
        case 'allow':
          continue
        case 'failed':
          return POLICY_FAILED
        case 'refuse':
          return evaluation.refusal ?? this.explain(entry, request)
        /* v8 ignore next -- closed union. */
        default:
          return assertNever(evaluation)
      }
    }
    return ALLOW
```

【实现事实】`PrincipalMap` 的稳定产品定义只有 `owner`；`PeerScope.principal` 由 Host 进程内代码在创建 Peer 时固定，wire 上没有任何字段能设置它。

**Evidence** `packages/typert/protocol/src/types.ts:450-477`

```ts
/**
 * Merge-extensible caller identities. Each driver declares its own entry.
 * Every entry is a JSON value with a unique literal `kind`, carries no
 * credential, and is safe to persist in a Session log.
 */
export interface PrincipalMap {
  /** The local user who owns this Host. */
  owner: { readonly kind: 'owner' }
}

/** One caller identity; the authorization layer reads only this. */
export type Principal = PrincipalMap[keyof PrincipalMap]

/**
 * One Peer's session on this Host. Its creator owns it: `ctx` is the Cordis
 * scope that owns connection-lifetime registrations and is disposed with the
 * Peer, and `principal` is the caller identity fixed when the Peer was created.
 */
export interface PeerScope {
  readonly id: PeerId
  /** Connection-lifetime registrations; disposed with the Peer. */
  readonly ctx: Context
  /** Caller identity fixed at creation by in-process Host code; no wire field can set it. */
  readonly principal: Principal
```

【判断】因此当前 API 的权限模型是「单一 owner + 可选的非 owner policy」。它不是「每个登录用户一个 principal」的多租户模型；要 SaaS 化，必须新增 principal kind、认证 provider 和按 tenant 的资源解析，而不能只改 Gateway。

## 3. Session Controller：所有权与激活

### 3.1 namespace 与方法面

【实现事实】`SessionController` 继承 `TypertRemoteService`，通过构造参数声明 `namespace: 'session'`，并在 `init` 中注册 `session` resource resolver。其 inject 列表说明它拥有 Session、Agent、projection、query、gateway 与 remoteAccess 的完整依赖。

**Evidence** `packages/api/session-controller/src/index.ts:82-96`

```ts
export class SessionController extends TypertRemoteService {
  static inject = [
    'agentDefaultModel',
    'agents',
    'attachments',
    'fileUploads',
    'llm',
    'remoteAccess',
    'sessions',
    'sessionProjections',
    'sessionQuery',
    'typert',
    'typertGateway',
    'workspaceRegistry',
  ]
```

**Evidence** `packages/api/session-controller/src/index.ts:118-126`

```ts
  constructor(ctx: Context, config: Config) {
    super(ctx, 'sessionController', { namespace: 'session' })
    this.listWorkSliceMs = SessionController.Config(config).listWorkSliceMs
  }

  protected async [Service.init](): Promise<void> {
    const ctx = this.ctx
    ctx.typert.resources.register('session', { resolve: resolveSessionResource })
```

【实现事实】对外方法集合可分为三类：
- 冷读/列表：`list`、`search`、`events`/`page`、`projections`；
- 显式激活/写入：`create`、`selectModel`、`rename`、`fork`、`prompt`、`updateQueue`、`cancel`、`attachment`；
- stream：`observeEvent`、`observeProjections`、`state`(unary)、`observeState`、`wait`(unary)、`follow`、`control`。

**Evidence** `packages/api/session-controller/src/index.ts:239-274`

```ts
  @Remote('create')
  create(request: SessionCreateRequest): Promise<SessionCreateValue> {
    return this.commands.create(request)
  }

  /**
   * Select one Session-local model after explicitly resuming the Session; save the default in the background.
   * @param request - Session identity and requested model selection.
   * @returns the normalized selection installed for the Session, without waiting for default persistence.
   */
  @Remote('selectModel')
  selectModel(request: SessionSelectModelRequest): Promise<SessionSelectModelValue> {
    return this.commands.selectModel(request)
  }

  /**
   * Rename one Session after explicitly resuming it.
   * @param request - Session identity and proposed title.
   * @returns the accepted title and durable event sequence.
   */
  @Remote('rename')
  rename(request: SessionRenameRequest): Promise<SessionRenameValue> {
    return this.commands.rename(request)
  }
```

**Evidence** `packages/api/session-controller/src/index.ts:368-438`

```ts
  @Remote({ mode: 'stream' })
  observeEvent(request: SessionObserveEventRequest, signal: AbortSignal): AsyncIterable<SessionEventFrame> {
    return this.historyController.observeEvent(request, signal)
  }

  /**
   * Subscribe to Session projection changes.
   * @param request - target Session.
   * @param signal - subscription cancellation.
   * @returns readiness followed by one projection change frame per committed event.
   */
  @Remote({ mode: 'stream' })
  observeProjections(request: SessionProjectionsRequest, signal: AbortSignal): AsyncIterable<SessionProjectionFrame> {
    return this.historyController.observeProjections(request, signal)
  }

  /**
   * Read passive Session state.
   * @param request - target Session.
   * @param signal - read cancellation.
   * @returns current passive state.
   */
  @Remote
  state(request: SessionStateRequest, signal: AbortSignal): Promise<SessionState> {
    return this.stateController.state(request, signal)
  }

  /**
   * Subscribe to complete Session state replacements.
   * @param request - target Session.
   * @param signal - subscription cancellation.
   * @returns complete passive state replacements.
   */
  @Remote({ mode: 'stream' })
  observeState(request: SessionStateRequest, signal: AbortSignal): AsyncIterable<SessionState> {
    return this.stateController.observeState(request, signal)
  }

  /**
   * Wait for Session quiescence or pending input with bounded assistant output.
   * @param request - Session, wait bounds and output window.
   * @param signal - caller cancellation.
   * @returns stopping state and bounded assistant output.
   */
  @Remote
  wait(request: SessionWaitRequest, signal: AbortSignal): Promise<SessionWaitValue> {
    return this.stateController.wait(request, signal)
  }

  /**
   * Follow one Session log from its opening or resume cursor.
   * @param request - durable address and last committed sequence already held by the caller.
   * @param signal - cancellation owned by the Remote stream carrier.
   * @returns a complete opening snapshot followed by gap-free durable event
   *   frames and optional cursorless assistant-stream frames.
   */
  @Remote({ mode: 'stream' })
  follow(request: SessionFollowRequest, signal: AbortSignal): AsyncIterable<SessionFollowFrame> {
    return this.webController.follow(request, signal)
  }

  /**
   * Read exact projections, returning cached hints only when migration is required.
   * @param request - Session whose current values are required.
   * @param signal - cancellation for the Session read.
   * @returns a sequenced baseline, cached hints when migration is deferred, or null when absent.
   */
  @Remote('projections')
  projections(request: SessionProjectionsRequest, signal: AbortSignal): Promise<SessionProjectionsValue> {
    return this.historyController.projections(request, signal)
  }
```

【实现事实】Host-wide 的 `list` 与 `search` 在返回前用 `remoteAccess.allows({kind:'session', id})` 过滤每一行；`control` 的 baseline 与 delta 也逐 Session 过滤。

**Evidence** `packages/api/session-controller/src/index.ts:214-218`

```ts
  @Remote('list')
  async list(_request: SessionListRequest, signal: AbortSignal): Promise<SessionListValue> {
    const items = await this.listState.list(signal)
    return { items: items.filter(item => this.ctx.remoteAccess.allows({ kind: 'session', id: item.sessionId })) }
  }
```

**Evidence** `packages/api/session-controller/src/index.ts:445-457`

```ts
  @Remote({ mode: 'stream' })
  async *control(signal: AbortSignal): AsyncIterable<SessionControlFrame> {
    for await (const frame of this.controlState.control(signal)) {
      switch (frame.type) {
        case 'baseline': {
          const projections = Object.fromEntries(Object.entries(frame.value.projections)
            .filter(([sessionId]) => this.ctx.remoteAccess.allows({ kind: 'session', id: sessionId as SessionId })))
          yield { type: 'baseline', value: { ...frame.value, projections } }
          break
        }
        case 'projection':
          if (this.ctx.remoteAccess.allows({ kind: 'session', id: frame.sessionId })) yield frame
          break
```

【判断】这是「结果级过滤」而不是「查询级分区」：Host 仍然计算全量 list/search/control，再按 principal 过滤。对小规模单用户 Host 足够；对多租户会暴露全局扫描成本与信息侧信道（时间、`hasMore`、错误形态）。

### 3.2 激活与所有权

【实现事实】`ApiSessionAgentController.resolve()` 先看 live Agent；再检查 attached Session 是否已被 subagent routing 拥有；否则用 `resumes` Map 对同一个 `SessionId` 做单飞 resume，并在多个 waiter 之间复用同一个 Promise。

**Evidence** `packages/api/session-controller/src/agent.ts:165-186`

```ts
  private async resolve(
    sessionId: SessionId,
    observation?: SessionObservation,
  ): Promise<ApiSessionAgentResult> {
    const live = this.liveAgent(sessionId)
    if (live !== undefined) return live
    const attached = this.ctx.sessions.get(sessionId)
    if (attached !== undefined && hasApiSessionSubagentOwner(attached)) {
      return { error: apiSessionSubagentOwnershipError(sessionId) }
    }

    let resume = this.resumes.get(sessionId)
    if (resume === undefined) {
      resume = this.resume(sessionId, observation).finally(() => { this.resumes.delete(sessionId) })
      this.resumes.set(sessionId, resume)
    }
    try {
      const agent = await resume
      // A shared resume can publish an identity that subagent routing adopts
      // before every waiter observes it; apply the live ownership policy again.
      const published = this.liveAgent(sessionId)
      return published ?? { agent }
```

【实现事实】`follow` 的 `activate` 默认不激活：只有请求显式 `activate: true`、不是 subagent、且 observation 来自 `prepared` 时，才把 retain 后的 observation 交给 `promote()` 做后台激活；否则 snapshot 读完即释放。

**Evidence** `packages/api/session-controller/src/web/controller.ts:59-76`

```ts
    // Increments come from the queue, so the opening ends this lease in every branch;
    // activation continues on its own retained lease. Promotion starts before the opening is
    // delivered, so a consumer that stops after the snapshot still gets the activation it asked for.
    if (request.activate === true && !signal.aborted
      && observation.header.origin !== 'subagent' && observation.source === 'prepared') {
      const promotion = observation.retain()
      observation[Symbol.dispose]()
      try {
        this.promote(promotion)
      } catch (error: unknown) {
        promotion[Symbol.dispose]()
        throw error
      }
    } else {
      observation[Symbol.dispose]()
    }
    yield opening
    yield* queue.items()
```

【判断】「读历史」与「激活 Agent」是两个显式分离的动作。`follow` 默认是冷读，`activate` 才把 Session 提升为 live Agent；这避免了「打开列表就启动所有 Agent」的副作用，也让多进程恢复策略可以只对需要运行的 Session 做 writer claim。

## 4. frame 与投影语义

### 4.1 `follow`：snapshot + 连续事件 + assistant stream

【实现事实】`SessionFollowFrame` 只有三种：`snapshot`（带 header、cursor、records、hasMore、projections、可选 assistantStream）、durable `event` entry、`assistant-stream` frame。

**Evidence** `packages/api/session-controller/src/types.ts:488-500`

```ts
export type SessionFollowFrame =
  | {
    readonly type: 'snapshot'
    readonly header: SessionWireHeader
    readonly cursor: number
    readonly records: readonly SessionHistoryRecord[]
    readonly hasMore: boolean
    readonly projections: SessionProjectionBaseline
    readonly assistantStream?: SessionAssistantStreamBaseline
  }
  | SessionEventEntry
  | { readonly type: 'assistant-stream'; readonly frame: SessionAssistantStreamFrame }
```

【实现事实】Host 先建立 `EventListener` 与可选 assistant listener，再把当前 observation 转成 snapshot；`listener.setCursor(opening.cursor)` 之后，只有 `nextExpectedSeq` 连续的事件才会被发布，跳号会抛 `gateway/internal`。

**Evidence** `packages/api/session-controller/src/history/listener.ts:106-116`

```ts
export function eventItem(item: EventItem, next?: number): {
  events: readonly SessionEvent[]
  next: number | undefined
} {
  if (item.type === 'event') {
    if (next !== undefined && item.event.seq < next) return { events: [], next }
    if (next !== undefined && item.event.seq !== next) {
      throw new RemoteError('gateway/internal', `session event stream skipped seq ${String(next)}`, {})
    }
    return { events: [item.event], next: item.event.seq + 1 }
  }
```

【判断】DSH 的 live follow 不是「尽量投递」，而是「要么连续、要么显式 repair」。这使 Client 可以安全地把 window 当作连续的 durable prefix，但也意味着任何 seq 缺口都必须通过一次 page 读取修复，不能静默跳过。

### 4.2 `control` 与 `observeProjections`：投影 delta

【实现事实】Host-wide control frame 只有 baseline 和 projection 两种；baseline 是 `Record<SessionId, SessionProjectionBaseline>`，delta 携带 `sessionId/seq/changes`。

**Evidence** `packages/api/session-controller/src/types.ts:524-527`

```ts
export type SessionControlFrame =
  | { readonly type: 'baseline'; readonly value: SessionControlBaseline }
  | ({ readonly type: 'projection' } & SessionProjectionUpdate)
```

【实现事实】`observeProjections` 只发 `{type:'ready'}`，随后每个 committed event 一条 `projection` change，不带 baseline；`SessionProjectionUpdate.changes` 只列该事件实际改变的 key。

**Evidence** `packages/api/session-controller/src/types.ts:594-605`

```ts
export type SessionEventFrame =
  | { readonly type: 'ready' }
  | SessionEventEntry

/** Projection changes caused by one committed event of the observed Session. */
export type SessionProjectionChange = { readonly type: 'projection' } & Omit<SessionProjectionUpdate, 'sessionId'>

/** Subscription readiness without a baseline, followed by one change frame per committed event. */
export type SessionProjectionFrame =
  | { readonly type: 'ready' }
  | SessionProjectionChange
```

【实现事实】`SessionControlController` 在构造时订阅 `sessionProjections.onEventChanged`，把每个 changed event 广播给所有 open 的 control stream；打开新 stream 时先 yield 一次全量 baseline。

**Evidence** `packages/api/session-controller/src/control.ts:22-30`

```ts
    ctx.sessionProjections.onEventChanged((session, changes, seq) => {
      this.broadcast({
        type: 'projection',
        sessionId: session.id,
        seq,
        // Every projection definition validates its value before change publication.
        changes: changes as SessionProjectionUpdate['changes'],
      })
    })
```

**Evidence** `packages/api/session-controller/src/control.ts:42-53`

```ts
  async *control(signal: AbortSignal): AsyncIterable<SessionControlFrame> {
    signal.throwIfAborted()
    const queue = new ControlQueue()
    this.streams.add(queue)
    try {
      yield { type: 'baseline', value: this.baseline() }
      yield* queue.iterate(signal)
    } finally {
      this.streams.delete(queue)
      queue.end()
    }
  }
```

【判断】control 是「Host-wide 投影总线」，不是「按 Session 订阅」。它适合首页列表/侧边栏这种需要所有 Session 标题与状态的消费者；单个打开的 Session 仍应使用 `follow` + `observeProjections`，避免每次事件都广播全局。

### 4.3 Host 端投影计算：eager drive + Object.is 发布

【实现事实】registry 只订阅一次 `session/event`；每个 committed event 依次驱动所有 registration 的 `apply`。只有 `state` 引用改变且 `wire.view(next)` 与上一 view 不同（`Object.is`）时才 push change，并在交给 listener 前用 `viewSchema.parse` 验证。

**Evidence** `packages/session/session-projection/src/index.ts:910-921`

```ts
  private drive(session: Session, event: SessionEvent): void {
    const observed = this.listeners.size > 0 || this.eventListeners.size > 0
    const changes: { key: Extract<keyof SessionProjectionMap, string>; val: unknown }[] = []
    const view = session.readonlyView()
    try {
      for (const registration of this.registrations.values()) {
        if (registration.refs === 0) continue
        let cell = registration.cells.get(view)
        if (cell !== undefined && cell.observedSeq >= event.seq) continue
        if (cell === undefined) {
```

**Evidence** `packages/session/session-projection/src/index.ts:937-955`

```ts
        const previousState = cell.state
        const next = registration.def.apply(previousState, event)
        const changed = !Object.is(next, previousState)
        cell.state = next
        cell.observedSeq = event.seq
        const wire = registration.def.wire
        if (changed && wire !== undefined) {
          const views = cell.views
          views[0] = views[1]
          if (observed) {
            views[1] = wire.view(next)
            if (!Object.is(views[0], views[1])) {
              const key = registration.def.key as Extract<keyof SessionProjectionMap, string>
              const value = wire.viewSchema.parse(views[1])
              changes.push({ key, val: value })
              for (const listener of this.listeners) {
                listener(session, key, value, event.seq)
              }
            }
```

【判断】投影不是「把事件转发给前端再算」，而是 Host 端纯 fold 的物化结果。这保证了同一 Session 的多个浏览器看到完全相同的 value，也把兼容成本放在 Host 的 `stateVersion`/`viewSchema` 上。

### 4.4 投影快照与持久化 cache

【实现事实】`snapshot()` 返回同一个 log cut 上的全部 client-visible 值，`asOfSeq` 是最后一个被所有值反映的 seq（空 log 为 -1）；每个值在离开 Host 前过 `viewSchema`。

**Evidence** `packages/session/session-projection/src/index.ts:535-549`

```ts
  snapshotData(
    data: ReadonlySessionData,
    keys?: ProjectionKeySelection,
  ): ProjectionSnapshot {
    const values: Record<string, unknown> = {}
    const selected = selectedKeys(keys)
    for (const registration of this.registrations.values()) {
      if (registration.refs === 0) continue
      if (registration.def.wire === undefined) continue
      if (selected !== undefined && !selected.has(registration.def.key)) continue
      const cell = this.cellFor(registration, data)
      values[registration.def.key] = this.viewCell(registration, cell)
    }
    return { asOfSeq: cursorBefore(data.seq), values }
  }
```

【实现事实】持久化 cache 的一个 record 是「一个 Session 的完整 checkpoint」：`identity` + `rows[key] = {ver, seq, val}`；domain 名为 `session_projcache`，`per-record` layout，当前 version 7。

**Evidence** `packages/session/session-projection-cache/src/spec.ts:20-34`

```ts
/**
 * One persisted checkpoint row (the RFC's `(sessionId, key, ver, seq, val)`
 * minus the two record keys). `val` is the unit's internal state — plain
 * JSON by the unit contract. Validation uses the same lossless JSON rules as
 * writes and preserves every state key without cloning. A row is never wrong,
 * only possibly stale: `seq` says exactly how stale, and a `ver` mismatch
 * against the live unit's `stateVersion`
 * discards it at read time (never a migration).
 */
export const checkpointRow = z.object({
  ver: z.number().int().nonnegative(),
  seq: z.number().int().gte(-1).transform((value): SessionSeqCursor =>
    value === -1 ? -1 : SessionSeq(value)),
  val: z.custom<JsonValue>(isJsonValue, { message: 'checkpoint state must be losslessly JSON-serializable' }),
})
```

**Evidence** `packages/session/session-projection-cache/src/spec.ts:100-107`

```ts
export const projectionCacheDomainSpec = defineDomain({
  name: 'session_projcache',
  version: 7,
  compatibleVersions: [3, 4, 5, 6],
  invalidRecords: 'backup-and-skip',
  layout: 'per-record',
  tables: { sessions: domainTable<SessionId, CheckpointRecord>(checkpointRecord) },
})
```

【实现事实】cache 的 zero-I/O listing 读只接受与 header lifecycle 匹配的 record，并以「被服务 rows 的最低 seq」作为 `asOfSeq`；这个 seq 只是记录自身水位，不能与后续 live log 的 seq 直接比较，因此列表把它标为 `cached`。

**Evidence** `packages/session/session-projection-cache/src/index.ts:202-213`

```ts
  private viewRecord(
    record: CheckpointRecord,
    keys?: ProjectionKeySelection,
  ): ProjectionSnapshot | undefined {
    const values = this.ctx.sessionProjections.viewCheckpoint(record.rows, keys)
    let asOfSeq: ProjectionSnapshot['asOfSeq'] | undefined
    for (const [key, row] of Object.entries(record.rows)) {
      if (!Object.hasOwn(values, key)) continue
      if (asOfSeq === undefined || row.seq < asOfSeq) asOfSeq = row.seq
    }
    return asOfSeq === undefined ? undefined : { asOfSeq, values }
  }
```

【实现事实】Session list 的 projection block 明确区分两种序列空间：live Session 用 `sequenced`（Host registry 当前 cut），cold row 用 `cached`（persisted checkpoint 自身水位）；类型注释要求 `asOfSeq` 不能跨 kind 比较。

**Evidence** `packages/api/session-controller/src/types.ts:31-52`

```ts
/**
 * Summary wire values a Session-list row carries. A `sequenced` block carries
 * every summary key computed at its `asOfSeq`; a `cached` block carries the
 * values the persisted cache holds and may omit keys or trail the Session.
 * The block omits the keys whose unit declares `summary: false`. `kind` and `asOfSeq` are independent facts: `kind` says
 * which sequence space `asOfSeq` belongs to, and therefore how a client may
 * merge the block; `asOfSeq` is the producer's watermark in that space.
 */
export interface SessionProjectionHints {
  /**
   * `sequenced`: the Host's live registry produced the block for an attached
   * Session, so `asOfSeq` is comparable with baselines and frames of the same
   * connection. `cached`: a header-only listing viewed the block from the
   * persisted projection cache, so `asOfSeq` is the stored record's own
   * watermark and must not be compared with the connected Session's values.
   */
  readonly kind: 'cached' | 'sequenced'
  /** Watermark of the block in the sequence space named by `kind`. */
  readonly asOfSeq: number
  /** Provider-validated summary values present in the block; omitted keys remain unknown. */
  readonly values: Partial<SessionProjectionSummaryValues>
}
```

## 5. Client 读模型

### 5.1 `ProjectionValueStore`：higher seq wins，cached 永远让位

【实现事实】store 的 row 只有两种：`cached`（无 seq）与 `sequenced`（带 seq）。注释明确：sequenced 之间 higher seq wins，重放的 frame 不能回退；cached 只填没有 sequenced 的 key，且 baseline `seed` 会先丢弃所有 cached row。

**Evidence** `packages/api/session-controller/src/client/sessions/projection-store.ts:59-70`

```ts
/**
 * One key's row. A `sequenced` row was computed by the Host for this Session
 * within the current connection generation and carries the seq it is
 * consistent with; seqs of sequenced rows are comparable with each other. A
 * `cached` row was viewed from the persisted projection checkpoint by a
 * header-only listing without a Session: its origin cannot vouch that its
 * stored seq is comparable with the log the client later opens, so it carries
 * none and yields to every sequenced write.
 */
type Row =
  | { kind: 'cached'; value: unknown }
  | { kind: 'sequenced'; value: unknown; seq: SessionSeqCursor }
```

**Evidence** `packages/api/session-controller/src/client/sessions/projection-store.ts:159-166`

```ts
  apply(key: string, value: unknown, seq: SessionSeqCursor): void {
    const row = this.rows.get(key)
    // higher seq wins among sequenced rows; replays and stale frames drop. A
    // cached row has no comparable seq and always yields.
    if (row?.kind === 'sequenced' && seq <= row.seq) return
    this.rows.set(key, { kind: 'sequenced', value, seq })
    this.changed(key)
  }
```

**Evidence** `packages/api/session-controller/src/client/sessions/projection-store.ts:194-212`

```ts
  seed(baseline: ProjectionsBaseline): void {
    for (const [key, row] of this.rows) {
      if (row.kind !== 'cached') continue
      this.rows.delete(key)
      this.changed(key)
    }
    // Erased walk: the framework crosses the open key space; per-key typing
    // is re-established at the consumer (useProjection's map lookup).
    const values = baseline.values as Record<string, unknown>
    for (const key of Object.keys(values)) this.apply(key, values[key], baseline.asOfSeq)
    for (const [key, row] of this.rows) {
      if (Object.hasOwn(values, key)) continue
      // Every cached row was deleted above; the kind test only narrows the
      // type so `row.seq` is readable.
      if (row.kind === 'sequenced' && row.seq > baseline.asOfSeq) continue
      this.rows.delete(key)
      this.changed(key)
    }
  }
```

### 5.2 Manager：control/list/follow 三个入口都落到同一个 store

【实现事实】`handleControlFrame` 对 baseline 用 `seed`，对 delta 逐 key `apply`；`applyListBlock` 按 `kind` 分派：`sequenced` 直接 `apply`，`cached` 走 `applyCached`。

**Evidence** `packages/api/session-controller/src/client/sessions/manager.ts:626-645`

```ts
  handleControlFrame(frame: SessionControlFrame): void {
    if (frame.type === 'baseline') {
      this.replaceControlBaseline(frame.value)
      return
    }
    const store = this.projectionStore(frame.sessionId)
    const seq = SessionSeq(frame.seq)
    for (const change of frame.changes) store.apply(change.key, change.val, seq)
    this.notifier.markDirty()
  }

  private replaceControlBaseline(baseline: SessionControlBaseline): void {

    for (const [sessionId, block] of Object.entries(baseline.projections)) {
      const store = this.projectionStore(sessionId as SessionId)
      const asOfSeq = sessionSeqCursor(block.asOfSeq)
      store.seed({ ...block, asOfSeq })
    }
    this.notifier.markDirty()
  }
```

**Evidence** `packages/api/session-controller/src/client/sessions/manager.ts:666-680`

```ts
  private applyListBlock(sessionId: SessionId, block: SessionProjectionHints): void {
    const store = this.projectionStore(sessionId)
    switch (block.kind) {
      case 'sequenced': {
        const seq = sessionSeqCursor(block.asOfSeq)
        for (const [key, value] of Object.entries(block.values)) store.apply(key, value, seq)
        return
      }
      case 'cached':
        store.applyCached(block.values)
        return
      default:
        assertNever(block.kind, 'session list projection block kind')
    }
  }
```

【实现事实】`follow` 的 opening page 也带 `projections` 与 `assistantStream`；`installWindow` 用 `projections.seed()` 更新 store，然后才替换 event window。

**Evidence** `packages/api/session-controller/src/client/sessions/session.ts:802-827`

```ts
  private installWindow(
    entries: readonly SessionEventLikeEntry[],
    hasMore: boolean,
    projections?: ProjectionsBaseline,
    assistantStream?: SessionAssistantStreamBaseline,
  ): void {
    // A durable gap-repair page has no assistant baseline. Clearing transient
    // attempts makes a held notification reopen follow once for an atomic
    // page/baseline pair instead of applying it to an unrelated repair cut.
    const visible = this.assistantStream.replace(entries, assistantStream)
    if (this.olderRequest !== null && this.loadingOlder && !this.olderRequest.recovering) {
      this.olderRequest.invalidated = true
      this.olderRequest.page = null
    } else this.clearOlderHistory()
    this.baseSeq = SessionLogOffset(entries[0]?.event.seq ?? 0)
    this.hasMore = hasMore
    this.historyWasPartial ||= hasMore
    if (this.pendingHistory !== null) {
      this.pendingHistory.beforeSeq = this.baseSeq
      this.pendingHistory.hasMore = hasMore
      this.pendingHistory.pages.length = 0
    }
    if (visible.some(entry => entry.event.type === 'turn/start')) this.firstPromptPendingTurn = false
    if (projections !== undefined) this.projections.seed(projections)
    this.eventSource.replace(visible, hasMore)
```

### 5.3 UI 直接读 projection key

【实现事实】`ui-session` 的内建 source 把 `projection` 这个 keyed hook 解析为 `binding.session.projections.faceOf(key)`；feature 组件通过标准 props 的 `useProjection` 读取，不接触 wire frame。

**Evidence** `packages/client/ui-session/src/client/index.ts:255-268`

```ts
const BUILTIN_SOURCE = {
  hooks: ['session'],
  keyedHooks: ['projection'],
  props: ['sessionId'],
  resolve: binding => ({
    hooks: { session: binding.session },
    keyedHooks: { projection: key => binding.session.projections.faceOf(key) },
    props: { sessionId: binding.sessionId },
  }),
} satisfies SessionSourceDescriptor<
  readonly ['session'],
  readonly ['projection'],
  readonly ['sessionId']
>
```

【实现事实】`faceOf(key)` 保证返回 identity-stable 的 `ObservableSnapshot`；absence 用 `undefined` 快照表示，而不是缺少 face。`getSnapshot()` 直接读 row，`subscribe` 走 per-key notifier。

**Evidence** `packages/api/session-controller/src/client/sessions/projection-store.ts:106-108`

```ts
  faceOf(key: string): ObservableSnapshot<unknown> {
    return this.channel(key).face
  }
```

**Evidence** `packages/api/session-controller/src/client/sessions/projection-store.ts:228-243`

```ts
  private channel(key: string): Channel {
    let channel = this.channels.get(key)
    if (channel === undefined) {
      // The notifier only batches (no snapshot cache to rebuild: faces read rows directly).
      const notifier = new Notifier(() => {})
      channel = {
        notifier,
        face: {
          getSnapshot: () => this.rows.get(key)?.value,
          subscribe: listener => notifier.subscribe(listener),
        },
      }
      this.channels.set(key, channel)
    }
    return channel
  }
```

【判断】UI 与 Host 之间没有「domain reducer」。新增一个 projection key 只需要 Host 注册 unit 与 client 类型合并；前端组件读 `useProjection('key')` 即可。这是 DSH 把「业务视图」集中到 Host 的核心收益，但也使 Host 必须承担所有 key 的 schema 版本与计算成本。

### 5.4 非 owner 的 UI access 判断

【实现事实】Client 的 `ClientAccessState` 对 `owner` 快照一律返回 true；对 `granted` 快照按 `(kind,id,action)` 查 grant；没有 baseline 或 stream 终态失败时一律 false。

**Evidence** `packages/api/remote-access/src/client/state.ts:178-192`

```ts
function answer(snapshot: AccessSnapshot, kind: string, id: string, action: string): boolean {
  switch (snapshot.kind) {
    case 'closed':
      return false
    case 'owner':
      return true
    case 'granted': {
      const allowed = kind === GLOBAL_KEY ? snapshot.global : snapshot.resources.get(kind)?.get(id)
      return allowed?.has(action) ?? false
    }
    /* v8 ignore next -- closed union. */
    default:
      return assertNever(snapshot)
  }
}
```

【实现事实】`ui-session` 的 `useSessionAccess`/`whenAccess` 复用同一判定：`whenResourceAccess('session', sessionId, action, callback)`。

**Evidence** `packages/client/ui-session/src/client/index.ts:345-361`

```ts
  /**
   * Keep `callback`'s effects installed while the current Peer may call
   * `action` on one Session resource, with the semantics of
   * `ctx.remoteAccess.whenAccess`: `useSessionAccess` answers the same
   * question during render.
   * @param sessionId - the Session resource the guarded effects depend on.
   * @param action - endpoint action the guarded effects depend on.
   * @param callback - creates one disposer or an iterable of disposers.
   * @returns idempotent disposer owned by the caller's Cordis fiber.
   */
  whenAccess(sessionId: SessionId, action: RemoteEndpoint, callback: () => AccessEffect): () => void {
    // `ctx.get` traces the service to the caller's Context, which then owns the controller.
    const access = this.ctx.get('remoteAccess')
    /* v8 ignore next -- this plugin injects remoteAccess, so the service is active while uiSession is reachable. */
    if (access === undefined) throw new Error('ui-session: whenAccess requires the remoteAccess service')
    return access.whenResourceAccess('session', sessionId, action, callback)
  }
```

## 6. 断线、重连与恢复

### 6.1 物理 carrier：`gateway/carrier-lost` 才重试

【实现事实】`RemoteStream` 把 `open` 的每次执行当作一个 generation。正常结束由 domain 的 `ended(accepted)` 分类；异常只有在 `isRemoteStreamCarrierFailure` 为 true 时才重试，其他异常作为 terminal failure 抛给消费者。

**Evidence** `packages/api/gateway/src/client/remote-stream.ts:118-147`

```ts
        try {
          for await (const value of this.options.open(signal)) {
            if (isAborted(this.lifetime.signal)) return
            if (revision !== this.revision) break
            yield {
              generation: generationId,
              value,
              signal,
              accept: () => {
                if (this.generationAbort !== generationAbort || revision !== this.revision) return
                accepted = true
                attempt = 0
              },
            }
          }
          if (isAborted(this.lifetime.signal)) return
          if (revision !== this.revision) continue
          throw this.options.ended(accepted)
        } catch (error) {
          if (isAborted(this.lifetime.signal)) return
          if (revision !== this.revision) continue
          if (!isRemoteStreamCarrierFailure(error)) throw terminalStreamFailure(error)
          this.options.carrierFailed?.(error)
          if (revision !== this.revision) continue
          // A socket loss spends no retry: every stream on the socket fails with it.
          if (!(error instanceof RemoteStreamSocketLostError)) attempt++
```

【实现事实】`RemoteStreamCarrierError` 的 code 固定为 `gateway/carrier-lost`；判定看 code 而不是 class。Host 返回的 `RemoteError` 即使 code 相同也不算 carrier loss，因为它来自 Host，属于 terminal。

**Evidence** `packages/api/gateway/src/client/stream-client.ts:14-24`

```ts
/**
 * Retryable physical Remote stream carrier failure. {@link RemoteStream} reconnects on any error whose `code` is
 * `gateway/carrier-lost`, so a domain `ended` callback may return a plain `Error` carrying that code. The code is
 * produced only inside this Client process; a `RemoteError` returned by the Host never counts as a carrier loss.
 */
export interface RemoteStreamCarrierFailure extends Error {
  /** Stable carrier-loss code; class identity is not part of the retry decision. */
  readonly code: 'gateway/carrier-lost'
}

const REMOTE_STREAM_CARRIER_CODE: RemoteStreamCarrierFailure['code'] = 'gateway/carrier-lost'
```

【判断】重试边界在「逻辑 stream」，而不是「整个页面」。一个 stream 失败只重开该 stream；已经 accepted 的数据由 domain 层保留，未 accepted 的 generation 数据在重试等待开始时就作废。

### 6.2 Journal：seq 缺口用 repair page 修复

【实现事实】`RemoteJournalStream` 对每条 entry 计算 `[first,last]`；如果新 entry 的 first 不紧接 last，就发起一次 `readPage` repair，把 page 与排队中的 entry 合并后再 publish 一个 `replace`。

**Evidence** `packages/api/gateway/src/client/journal-stream.ts:313-330`

```ts
  private async acceptEntry(
    entry: Entry,
    item: JournalStreamItem<Page, Entry, Cursor, Notification>,
    iterator: AsyncIterator<JournalStreamItem<Page, Entry, Cursor, Notification>>,
  ): Promise<void> {
    const { first, last: cursor } = this.entryRange(entry)
    const last = this.lastCursor as Cursor
    if (this.options.compare(cursor, last) <= 0) return
    if (this.options.compare(first, last) <= 0) {
      throw protocolViolation(`${this.options.name} emitted a partially overlapping entry`)
    }
    if (!this.options.follows(last, first)) {
      const request = this.repairPageRequest()
      const superseded = await this.replaceThrough(
```

【实现事实】generation 的 opening cursor 必须不早于已应用的最后 entry；否则视为 Host 协议错误，而不是接受一个更旧的 baseline。

**Evidence** `packages/api/gateway/src/client/journal-stream.ts:277-294`

```ts
  private opening(
    item: RemoteStreamItem<RemoteJournalFrame<Entry, Cursor, Page, Notification>>,
    resumed: boolean,
  ): { readonly cursor: Cursor; readonly page: Page } {
    if (item.value.type !== 'opened') {
      throw protocolViolation(`${resumed ? 'resumed ' : ''}${this.options.name} emitted an entry before its opening cursor`)
    }
    const cursor = item.value.cursor
    if (resumed && this.lastCursor !== undefined
      && this.options.compare(cursor, this.lastCursor) < 0) {
      throw protocolViolation(
        `${this.options.name} resumed at a cursor behind the last applied entry`,
      )
    }
    this.generation = item.generation
    item.accept()
    return { cursor, page: item.value.page }
  }
```

【判断】Session 的 `follow` 不是「从 lastSeq 继续」的增量 RPC，而是「重新打开一个完整 snapshot generation」。重连后 Client 可能收到一个从更晚 cut 开始的 snapshot，并整体替换 window；这比「追事件」简单，但代价是每次重连都可能重传一页历史。

### 6.3 Snapshot stream：旧 baseline 保留到新 baseline 被 accept

【实现事实】`RemoteSnapshotStream` 按 generation 检查：每个 generation 只能有一个 opening snapshot；在 `replace` 成功后才 `item.accept()`。update 在 snapshot 之前到达是协议错误。

**Evidence** `packages/api/gateway/src/client/snapshot-stream.ts:67-84`

```ts
  private async consume(): Promise<void> {
    let generation = 0
    let snapshotSeen = false
    try {
      for await (const item of this.stream) {
        if (item.generation !== generation) {
          generation = item.generation
          snapshotSeen = false
        }
        if (this.options.isSnapshot(item.value)) {
          if (snapshotSeen) {
            throw protocolViolation(`${this.options.name} emitted more than one opening snapshot`)
          }
          this.options.replace(item.value)
          snapshotSeen = true
          item.accept()
          continue
        }
```

【判断】这保证 control UI 不会在断线时清空既有值：旧 baseline 一直发布，直到新 generation 的完整 baseline 被 domain 接受。对用户来说，断线期间列表不会闪成空。

### 6.4 Host generation reset：清 store、重拉、重启 stream

【实现事实】Client 在 `connection.generation` 每次 ready 时调用 `sessions.handleConnected()`，然后 `control.restart()` + `control.start()`；即使 control baseline 先于 `connection/reset` 到达，也已处理。

**Evidence** `packages/api/session-controller/src/client/index.ts:137-149`

```ts
  const control = createSessionControlStream(remotes, {
    accept: (frame) => { sessions.handleControlFrame(frame) },
    failed: (error) => { console.error('[session-controller] control stream failed:', error) },
  })
  const connected = (): void => {
    if (connection.generation.getSnapshot() === undefined) return
    // A ready control baseline may arrive before Cordis delivers connection/reset.
    sessions.handleConnected()
    control.restart()
    control.start()
  }
  ctx.effect(() => connection.generation.subscribe(connected), 'session-controller.client.generation')
  connected()
```

【实现事实】`handleConnected()` 先 `clear()` 所有 projection store，再清 list mutation、重新 refreshList，并 abort/重启所有 projection 读取。

**Evidence** `packages/api/session-controller/src/client/sessions/manager.ts:739-753`

```ts
  handleConnected(): void {
    for (const store of this.projectionStores.values()) store.clear()
    this.listMutations = null
    this.listInflight = null
    void this.refreshList()
    const parents = new Set(this.projectionLoads.keys())
    for (const id of this.sessions.keys()) {
      const address = this.addresses.get(id)
      if (address !== undefined) parents.add(address.parentSessionId)
    }
    for (const { controller } of this.projectionInflight.values()) controller.abort()
    this.projectionInflight.clear()
    this.projectionLoads.clear()
    for (const parentSessionId of parents) void this.refreshProjections(parentSessionId)
  }
```

【实现事实】打开中的 Session 走独立的 `SessionEventStream`，其 `follow` 打开时总是请求 `assistantStream: true`；收到 assistant frame 时要求 `revision` 从 opening baseline 起逐个 +1，否则抛 `RemoteStreamCarrierError` 触发重开。

**Evidence** `packages/api/session-controller/src/client/transport.ts:213-218`

```ts
    for await (const frame of this.remote.session.follow({
      address: this.address,
      activate: true,
      assistantStream: true,
      ...this.repairRequest(request),
    }, signal)) {
```

**Evidence** `packages/api/session-controller/src/client/transport.ts:219-239`

```ts
      if (frame.type === 'snapshot') {
        for (const record of frame.records) assertSessionWireEvent(record.event)
        if (frame.assistantStream === undefined) {
          throw new RemoteError(
            'gateway/internal',
            'session assistant stream omitted its opted-in opening baseline',
            {},
          )
        }
        assistantRevision = frame.assistantStream.revision
        yield {
          type: 'opened',
          cursor: frame.cursor,
          page: {
            records: frame.records,
            hasMore: frame.hasMore,
            projections: frame.projections,
            assistantStream: frame.assistantStream,
          },
        }
        continue
      }
```

**Evidence** `packages/api/session-controller/src/client/transport.ts:241-250`

```ts
      if (frame.type === 'assistant-stream') {
        const expected = (assistantRevision ?? 0) + 1
        if (frame.frame.revision !== expected) {
          throw new RemoteStreamCarrierError(
            `session assistant stream skipped revision ${String(expected)}`,
          )
        }
        assistantRevision = frame.frame.revision
        yield { type: 'notification', notification: frame.frame }
        continue
      }
```

【判断】恢复语义分两层：durable log 用 seq 连续性 + repair page；process-local assistant stream 用 revision 连续性，一旦不连续就放弃当前 generation 并重开 follow，而不是尝试补 chunk。这避免把「已经不在内存里的 chunk」伪装成完整消息。

## 7. 对 SaaS / 多进程的含义

1. **单 owner 是产品事实，不是配置项。** `PrincipalMap` 只有 `owner`；`remote-connection` 把所有通过 cookie/pairing 的浏览器都映射到同一个 `owner` Peer。要支持多用户，必须新增 identity provider 与 principal kind，并让 Gateway/RemoteAccess 之外的上游（websocket upgrade、静态资源）也理解它。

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

2. **Session 写所有权是进程内的。** `session-persistence.open(..., 'write')` 原子 claim single-writer；另一个 writer 得到 `SessionAlreadyOwnedError`。这天然限制「同一个 Session 同时只能由一个 Host 进程驱动」。多进程扩展需要把 writer ownership 变成分布式 lease，或者把 Session 路由到固定 worker。

   **Evidence** `packages/session/session-persistence/src/index.ts:182-197`

   ```ts
     /**
      * Open an existing stored session.
      *
      * Returned `read` handles retain no write ownership and work while another
      * handle (or process) holds write ownership. A first legacy read open may
      * acquire ownership temporarily to import history into the selected backend.
      * `write` atomically claims single-writer ownership;
      * an existing active owner rejects.
      * @param id - the stored session to open.
      * @param access - `read` or `write`.
      * @param options - optional cancellation.
      * @returns the open handle.
      * @throws {SessionPersistenceNotFoundError} when the session does not exist.
      * @throws {SessionAlreadyOwnedError} for `write` when ownership is taken.
      */
     abstract open(id: SessionId, access: SessionAccess, options?: SessionPersistenceOpenOptions): Promise<SessionHandle>
   ```

3. **投影 baseline 来自本进程的 `ctx.sessions.list()`。** control baseline 只包含本 Host 当前 live Session；cold Session 的 `cached` 行来自持久化 cache。跨进程部署必须决定「哪个进程负责哪个 Session 的 live 投影」，否则同一 Session 的 value 会在不同进程间分叉。

   **Evidence** `packages/api/session-controller/src/control.ts:55-75`

   ```ts
     private baseline(): SessionControlBaseline {
       const sessions = this.ctx.sessions.list()
       return {
         projections: this.projectionBaseline(sessions),
       }
     }

     private projectionBaseline(
       sessions: readonly Session[],
     ): Readonly<Record<SessionId, SessionProjectionBaseline>> {
       const blocks = Object.create(null) as Record<SessionId, SessionProjectionBaseline>
       for (const session of sessions) {
         const snapshot = this.ctx.sessionProjections.snapshot(session)
         blocks[session.id] = {
           asOfSeq: snapshot.asOfSeq,
           // Every projection definition validates its value before snapshot publication.
           values: snapshot.values as SessionProjectionValues,
         }
       }
       return blocks
     }
   ```

4. **远程访问的「resource」抽象可复用，但当前只有一个真实 policy。** `RemoteAccessService` 是非 owner 的通用入口，`bindings/condition/explain` 足以表达 tenant/ACL。但仓库内只有 experimental LiveShare 注册了 `share-viewer` policy；稳定产品没有任何非 owner kind。SaaS 化应把它作为 seam 复用，而不是重新发明一套。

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

5. **frame 协议已经「generation-aware」，但没有 Host 级 lease。** `RemoteStream.accept()` 只表示「本 generation 的 baseline 已被接受」，不表示「本 Client 是唯一 owner」。多 Client 同时 follow 是允许的，多 writer 由 Agent/持久化层拒绝。

## 8. 未决问题与限制

- `RemoteEventQueue`（forwarded events）与 `ControlQueue` 都是无界 `Deque`；慢 Client 的事件积压没有容量上限，只有 socket 级 outbox 对 downlink 做 backpressure。长连接 + 大量事件的 SaaS 场景需要补 per-stream 上限。

  **Evidence** `packages/api/gateway/src/index.ts:1172-1178`

  ```ts
    push(frame: RemoteEventWireFrame): void {
      if (this.closed) return
      this.frames.pushBack(frame)
      this.waiter?.()
    }
  ```

- Session list 的 `cached` 与 `sequenced` 合并规则依赖 Client 严格遵守 `kind`；如果未来第三方 Client 把 `cached.asOfSeq` 当全局 seq 比较，会出现「旧值覆盖新值」的 UI 回退。当前只有 DSH 自己的 `ProjectionValueStore` 实现该规则。

  **Evidence** `packages/api/session-controller/src/client/sessions/manager.ts:658-665`

  ```ts
    /**
     * Merge one list-surface projection block by the sequence space it declares.
     * A `sequenced` block came from the Host's live registry for an attached
     * Session, so each key lands under higher-seq-wins against that Session's
     * baselines and frames. A `cached` block was viewed from the persisted
     * checkpoint by a header-only listing: its watermark is not comparable with
     * this connection's seqs, so it only fills keys no sequenced row holds.
     */
  ```

- `follow` 的 `activate: true` 是 Client 侧显式请求，Host 没有「仅允许 owner 激活」的额外检查；非 owner 只要拥有该 Session resource 的 `session/follow` action 也能激活 Agent。当前内建产品没有非 owner，因此未暴露；多租户接入前需要单独决策。

  **Evidence** `packages/api/session-controller/src/web/controller.ts:62-64`

  ```ts
      if (request.activate === true && !signal.aborted
        && observation.header.origin !== 'subagent' && observation.source === 'prepared') {
        const promotion = observation.retain()
  ```

- `attachment` 的注释明确说 `sessionId` 只用于 Gateway 权限范围，Host 不检查 Session 是否存在，也不检查 attachment 是否属于该 Session；安全性完全依赖 attachment id 的不可猜性与 resource 级 policy。

  **Evidence** `packages/api/session-controller/src/types.ts:284-289`

  ```ts
  /** Durable image read request. */
  export interface SessionAttachmentRequest {
    /** Gateway permission scope only; neither Session existence nor its image references are checked. */
    readonly sessionId: SessionId
    readonly attachment: ImageAttachmentRef
  }
  ```

## Files read

- `packages/api/gateway/src/index.ts`
- `packages/api/gateway/src/types.ts`
- `packages/api/gateway/src/access.ts`
- `packages/api/gateway/src/stream-protocol.ts`
- `packages/api/gateway/src/stream-server.ts`
- `packages/api/gateway/src/client/index.ts`
- `packages/api/gateway/src/client/stream-client.ts`
- `packages/api/gateway/src/client/remote-stream.ts`
- `packages/api/gateway/src/client/journal-stream.ts`
- `packages/api/gateway/src/client/snapshot-stream.ts`
- `packages/api/gateway/src/client/remote-events.ts`
- `packages/api/session-controller/src/index.ts`
- `packages/api/session-controller/src/types.ts`
- `packages/api/session-controller/src/agent.ts`
- `packages/api/session-controller/src/control.ts`
- `packages/api/session-controller/src/state/controller.ts`
- `packages/api/session-controller/src/history/controller.ts`
- `packages/api/session-controller/src/history/listener.ts`
- `packages/api/session-controller/src/web/controller.ts`
- `packages/api/session-controller/src/list.ts`
- `packages/api/session-controller/src/session-resource.ts`
- `packages/api/session-controller/src/commands.ts`（grep preset/sandbox/subagent 相关）
- `packages/api/session-controller/src/client/index.ts`
- `packages/api/session-controller/src/client/transport.ts`
- `packages/api/session-controller/src/client/contract/events.ts`
- `packages/api/session-controller/src/client/contract/session.ts`
- `packages/api/session-controller/src/client/contract/sessions.ts`
- `packages/api/session-controller/src/client/contract/snapshot.ts`
- `packages/api/session-controller/src/client/sessions/service.ts`
- `packages/api/session-controller/src/client/sessions/manager.ts`
- `packages/api/session-controller/src/client/sessions/session.ts`
- `packages/api/session-controller/src/client/sessions/projection-store.ts`
- `packages/session/session-projection/src/index.ts`
- `packages/session/session-projection/src/types.ts`
- `packages/session/session-projection-cache/src/index.ts`
- `packages/session/session-projection-cache/src/spec.ts`
- `packages/session/session-persistence/src/index.ts`
- `packages/session/session-persistence/src/errors.ts`
- `packages/api/remote-access/src/index.ts`
- `packages/api/remote-access/src/types.ts`
- `packages/api/remote-access/src/client/state.ts`
- `packages/typert/protocol/src/types.ts`
- `packages/typert/protocol/src/principal.ts`
- `packages/client/connection/src/rpc.ts`
- `packages/client/connection/src/rpc-host.ts`
- `packages/client/connection/src/authentication.ts`
- `packages/client/connection/src/api-request-trust.ts`
- `packages/client/connection/src/peer.ts`
- `packages/client/connection/src/client/connection.ts`
- `packages/client/remote-connection/src/index.ts`
- `packages/client/remote-connection/src/remote-auth.ts`
- `packages/client/ui-session/src/client/index.ts`（读模型/标准 props 部分）
- `packages/host/webserver/src/index.ts`（route/auth/upgrade 部分）
- `packages/bundle/web-app/src/index.ts`
- `apps/web/src/main.ts`
- `packages/client/web/src/boot.ts`
- `packages/client/web/src/boot-client.ts`
- `packages/experimental/liveshare/src/host/share-host.ts`
- `packages/experimental/liveshare/src/host/viewer-principal.ts`
