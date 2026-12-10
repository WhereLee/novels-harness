# 04 持久化、durability 与 projection / cold read

> 源码基线：DSH `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`（`dsh-v0.2.3-alpha.4`）。引用路径相对 DSH 仓库根目录。`> 解读：` 是对实现的推断，不是源码原话。

## 1. 结论

DSH 把“事实”与“存储”严格分层：

- **Session** 是内存中的 append-only 事件日志 + surface 派生视图；
- **SessionData** 持有这条日志，并在有 persistence handle 时把事件写出去；
- **SessionPersistence** 是耐久存储的 service seam，后端只负责“按 seq 连续追加、按 seq 读取、flush 建立 durability”；
- **JSONL / SQLite** 是两个可互换后端：JSONL 每 Session 一个 append-only 文件，SQLite 用 `segments`/`events` 表并以 trigger 禁止改写；
- **projection cache / query index** 都是 derived data，允许 stale、允许重建，永远不是 authority；
- **durable** 的是 header、event log 和 `inheritedEventCount`；**process-local** 的是 live Session 对象、派生消息缓存、写 buffer、timer、lease 和各种 memo。

**Evidence** — `packages/session/session-persistence/src/index.ts:143-159`
```ts
 * Storage semantics shared by every backend: events are contiguous from seq 0
 * and never rewritten; a torn physical tail is never returned to a reader and
 * is truncated by the write path before its first append; reads validate
 * current-format records only and refuse unknown vocabulary fail-closed.
 * `append` persists best-effort; `flush` — per handle or service-wide — is
 * the durability barrier.
 *
 * Visibility: a created session is observable through `stat`/`list`/`open`
 * in this process from the moment `create` resolves, even while a backend
 * defers physical materialization (a pure optimization); other processes see
 * the session only once it materializes, and a session that never
 * materialized before a crash never existed. `SessionHandle.flush` forces
 * materialization.
 *
 * Freshness: once an `append` or `flush` resolves, reads started afterwards
 * on this backend instance observe at least that prefix.
```

> 解读：关键不是“哪个后端更快”，而是**语义责任边界**。Session 层保证事件一旦进入内存日志就已提交；Persistence 层只承诺“flush 之后耐久”。任何“重启后必须存在”的行为都必须显式跨过 flush，而不是假设 append 已经落盘。

## 2. 三层结构

### 2.1 SessionStore：live 对象与生命周期

`ctx.sessions` 是 `SessionStore`，负责构造、enter/announce、flush、查找 live Session。它不实现持久化；持久化是插件订阅 `session/event` 并在 `session/flush` 时 drain 的独立关注点。`enter` 只安装 publication hooks 并把 Session 放进 store；`announce` 才触发 `session/created`，成功完成后才允许 append。

**Evidence** — `packages/core/session-store/src/index.ts:586-592`
```ts
/**
 * In-memory session store (`ctx.sessions`).
 *
 * Persistence is intentionally not implemented here — the agent lifecycle
 * attaches a session-log writer to each published session's write handle;
 * a session published outside that lifecycle persists nothing.
 */
```

**Evidence** — `packages/core/session/src/store.ts:29-48`
```ts
  /**
   * Enter a session into the store: install the module-private
   * append publication hooks and add it to the store. Writes remain disabled
   * until {@link announce} completes successfully. Returns the DETACH
   * disposer (hooks + store removal). Does NOT emit `session/created` —
   * the caller yields this disposer inside its effect and THEN calls
   * {@link announce}, so a throwing `session/created` listener rolls the attach
   * back instead of leaking it.
   *
   * Re-checks the id for a duplicate: preparing a session and entering it are
   * separate public steps, and a caller may interleave arbitrary work between
   * them, so a stale prepared session must NOT overwrite a live store entry of
   * the same id — its detach disposer would later delete the REAL session.
   *
   * @param session - an unentered session; independent instances become store-owned.
   * @returns the detach disposer (publication hooks + store removal). When called from
   *   a synchronous `session/created` listener, removal and disposal wait until
   *   that creation dispatch unwinds.
   * @throws if a session with this id is already in the store.
   */
```

### 2.2 SessionData：完整日志 + 可选 write handle

`ReadonlySessionData` 暴露 header、`inheritedEventCount`、`seq`、`readEvents`、`snapshotEvents`、`eventAt`、`evaluateState`。`SessionData` 增加 `append`、`flush`、`close`、`readonlyView`。实现上，persisted data 的所有事件都留在内存；有 handle 时，`flush()` 只把 handle 尚未存储的后缀写出去。

**Evidence** — `packages/session/session-data-persisted/src/data.ts:15-25`
```ts
/**
 * Persisted data holding all persisted-data behavior: the creating service's
 * context, an optional persistence write handle with its stored count, and
 * `flush` and `close` serialized in call order (both do nothing without a
 * handle). The inherited `writable` flag alone separates read-only from
 * writable instances: this class is read-only and its `append` throws
 * `HarnessError` with code `SESSION_DATA_READONLY`; the writable
 * {@link PersistedSessionData} only overrides the flag. Capabilities that need
 * services resolved from the context (fork) attach here.
 * Opened for reading, it is a snapshot taken at open with `persistedEventCount`.
 */
```

**Evidence** — `packages/session/session-data-persisted/src/data.ts:59-76`
```ts
  /**
   * Append to the owned handle only the events it has not stored: the seed,
   * inherited or resume markers, and recovery closers buffered before the
   * Session enters the store. Live events committed after entry are stored by
   * the persistence backend's `session/event` listener through the same
   * handle, so flushing after entry can append that batch a second time.
   * Does nothing without a handle.
   * @returns a promise that settles after the buffered prefix reaches the handle.
   */
  override flush(): Promise<void> {
    const handle = this.handle
    if (handle === undefined) return Promise.resolve()
    return this.serial(async () => {
      const suffix = this.snapshotEvents(SessionLogOffset(this.storedCount))
      if (suffix.length > 0) await handle.append(suffix)
      this.storedCount += suffix.length
    })
  }
```

**Evidence** — `packages/session/session-data-persisted/src/data.ts:100-105`
```ts
  /** Run `operation` after every earlier flush or close settles; a failure does not block later ones. */
  private serial(operation: () => Promise<void>): Promise<void> {
    const run = this.queue.then(operation)
    this.queue = run.then(() => undefined, () => undefined)
    return run
  }
```

> 解读：`storedCount` + `serial` 解决 **不重复写** 和 **按调用顺序写**。但 `flush()` 在 Session 进入 store 之后再次调用可能重复追加同一批事件，因为 live 写入已经通过 `session/event` listener 走过同一个 handle；所以注释明确要求“进入 store 前 flush”。这是 API 使用约束，不是存储层去重。

### 2.3 SessionPersistence：service seam

`SessionPersistence` 是抽象 service，定义 `create`、`open`、`flush`、`stat`、`list`；每个具体 Session 通过 `SessionHandle` 访问。`SessionHandle` 是 single-owner 状态：
- `read` 可以并发，不取得 ownership；
- `write` 是单写者，跨进程/进程内由 lease 保护；
- `append` 只追加连续 batch，第一条 seq 必须等于 stored next-seq；
- `flush` 是唯一 durability barrier，并负责 materialize；
- `close` 幂等、不可取消；write close 先 drain 后释放 lease。

**Evidence** — `packages/session/session-persistence/src/handle.ts:45-58`
```ts
/**
 * One open channel onto a stored session. A handle is single-owner state, not
 * a shared service: `read` never backtracks below what this handle already
 * observed, a `write` handle reads its own successful appends, and `close()`
 * is the one teardown (idempotent, uncancellable; `Symbol.asyncDispose`
 * delegates to it). Every operation on a closed handle rejects with
 * `SessionHandleClosedError`.
 *
 * Freshness across handles: once an `append` or `flush` resolves on a write
 * handle, every read STARTED afterwards on the same backend instance — on any
 * handle, or through `stat`/`list` — observes at least that prefix.
 * Reads concurrent with a mutation carry no ordering promise beyond the valid
 * contiguous prefix.
 */
```

**Evidence** — `packages/session/session-persistence/src/handle.ts:73-83`
```ts
  /**
   * Read a slice of the valid contiguous logical log. The slice is a legal log
   * prefix segment: a torn physical tail is never returned, and repeated reads
   * on this handle never observe an older state than a prior read.
   * @param offset - first logical event seq to include; defaults to `0`.
   * @param length - maximum number of events to return; defaults to the rest
   *   of the log. An offset at or past the end returns an empty list.
   * @param options - optional cancellation.
   * @returns the caller-owned outer slice plus the ownership state of its event values.
   */
  read(offset?: number, length?: number, options?: SessionHandleReadOptions): Promise<SessionHandleReadResult>
```

**Evidence** — `packages/session/session-persistence/src/handle.ts:85-97`
```ts
  /**
   * Append a contiguous batch continuing the current logical end. The first
   * event's `seq` MUST equal the stored next-seq; committed events are never
   * rewritten. Persistence is best-effort: on resolution the batch is
   * accepted, ordered, and visible to reads on this backend instance, but
   * only a resolved {@link flush} promises it survives a crash — a backend
   * may buffer or batch physical writes behind append. Rejects with
   * `SessionReadOnlyError` on a read handle and `SessionOwnershipLostError`
   * when write ownership is gone.
   * @param events - the contiguous batch, in seq order.
   * @param options - optional cancellation observed before the write starts.
   */
  append(events: readonly SessionEvent[], options?: SessionHandleAppendOptions): Promise<void>
```

**Evidence** — `packages/session/session-persistence/src/handle.ts:99-116`
```ts
  /**
   * The durability barrier — the one operation that promises storage: on
   * resolution every acknowledged append is durable and the session is
   * materialized for other processes; an empty created session becomes
   * durably listable here. Callers that must survive a crash flush; a backend
   * whose `append` already persists on resolution treats this as
   * materialize-if-needed. Rejects with `SessionReadOnlyError` on a read
   * handle.
   * @param options - optional cancellation observed before the barrier starts.
   */
  flush(options?: SessionHandleFlushOptions): Promise<void>

  /**
   * Release the handle: a read handle frees local resources; a write handle
   * completes pending durability and releases write ownership. Idempotent,
   * asynchronous, and deliberately not cancellable.
   */
  close(): Promise<void>
```

### 2.4 storage contract：所有后端共享的拒绝规则

`storage-contract.ts` 把跨后端共享的验证集中在一处：
- `assertStoredId`：stored header 的 id 必须等于请求 id；
- `assertVersion`：stored header 必须是当前 `SESSION_FORMAT_VERSION`；
- `validateStoredEvents`：未知且非 `ignorable` 的事件类型 fail-closed；
- `materializeCreateHeader` / `materializeAppendBatch`：一次遍历完成 JSON 快照；
- `assertContiguous`：batch 的 seq 必须从 stored next-seq 开始连续。

**Evidence** — `packages/session/session-persistence/src/storage-contract.ts:69-79`
```ts
export function validateStoredEvents(
  meta: SessionHeader,
  events: SessionEvent[],
  location?: SessionLocation,
): SessionEvent[] {
  for (const event of events) {
    if (!KNOWN_SESSION_EVENT_TYPES.has(event.type) && event.ignorable !== true) {
      throw unsupported(
        `session "${meta.id}" contains event type "${event.type}" (seq ${event.seq}) unknown to this harness and not marked ignorable; refusing to interpret the log — it was likely written by a newer harness`,
        location,
      )
    }
```

**Evidence** — `packages/session/session-persistence/src/storage-contract.ts:145-151`
```ts
export function assertContiguous(id: SessionId, events: readonly SessionEvent[], cursor: number): void {
  for (const [index, event] of events.entries()) {
    if (event.seq !== cursor + index) {
      throw new Error(`append seq mismatch for "${id}": expected ${cursor + index} at index ${index}, got ${event.seq}`)
    }
  }
}
```

**Evidence** — `packages/session/session-persistence/src/errors.ts:104-119`
```ts
/**
 * The stored log is intact but this runtime cannot faithfully interpret it:
 * the header carries an unsupported format version, or an event's type is
 * unknown to this build. Distinct from {@link SessionPersistenceCorruptionError}
 * — nothing is damaged; the raw log remains readable at {@link location} when
 * the backend keeps one artifact per session.
 */
export class SessionFormatUnsupportedError extends Error {
  /**
   * @param message - stable reason the log cannot be interpreted, already
   *   including the raw-log path when one exists.
   * @param location - the backend's artifact location, when one exists.
   */
  constructor(message: string, readonly location?: SessionLocation) {
    super(message)
    this.name = 'SessionFormatUnsupportedError'
  }
```

### 2.5 `stat` / `list` 与 revision

`stat`/`list` 不读完整日志，只返回 header、formatStatus、revision、eventCount/sizeBytes/location 等轻量信息。`revision` 是 opaque change token：同一个 service instance、同一个 session id 上相等可以当作“日志没变”，不等不承诺任何事；write ownership churn 不改变 revision。它只服务 derived read-model cache，不参与 open/read/resume。

**Evidence** — `packages/session/session-persistence/src/index.ts:51-68`
```ts
export interface SessionPersistenceSnapshot {
  /** Detached metadata for one stored session. */
  readonly header: SessionHeader
  /** Header-only format classification; absent without versioned artifact metadata. */
  readonly formatStatus?: 'current' | 'migration-required'
  /** Opaque change token; see {@link SessionPersistence.stat}. */
  readonly revision: SessionPersistenceRevision
  /** Logical event count, when the backend can provide it cheaply from metadata; otherwise absent. */
  readonly eventCount?: number
  /** Physical artifact byte size, when the backend can provide it cheaply (JSONL); otherwise absent. */
  readonly sizeBytes?: number
  /**
   * Backend-resolved location of the selected materialized per-Session
   * artifact, for diagnostics and export. Absent when the backend has no
   * materialized per-Session file, including an unmaterialized pending Session.
   */
  readonly location?: SessionLocation
}
```

**Evidence** — `packages/session/session-persistence/src/index.ts:211-226`
```ts
  /**
   * Observe one stored session without reading its event log or taking
   * ownership.
   *
   * The snapshot's `revision` is an opaque change token comparable only
   * against revisions from the same service instance and session id: equal
   * revisions may be treated as an unchanged log; unequal revisions promise
   * nothing. Write-ownership churn does not change a revision. It exists for
   * derived read-model caches keyed off `stat`/`list`; it plays no part in
   * open, read, or resume.
   * @param id - the stored session to observe.
   * @param options - optional cancellation.
   * @returns the snapshot, or `undefined` when the session does not exist.
   */
  abstract stat(id: SessionId, options?: SessionPersistenceStatOptions): Promise<SessionPersistenceSnapshot | undefined>
```

## 3. SessionData 的创建 / 恢复路径

### 3.1 create：fork 历史在 create 时进入存储

`PersistedSessionDataService.createData` 先 `checkSessionLog` 验证 header + seed + inherited cut；如果是 fork（`parentSource` 存在），追加 inherited marker 并用 `validateSessionLog` 做完整 surface replay，然后才允许任何字节写入。之后：
- 没有 persistence service：返回纯内存 `PersistedSessionData`（无 handle）；
- 有 persistence：`persistence.create(header, { inheritedEventCount, parentSource, signal })`；
- `storedCount`：普通 create 为 0；fork 为完整 child log 长度（因为 `parentSource.events` 已包含所有事件，create 会一次性存储）。

**Evidence** — `packages/session/session-data-persisted/src/index.ts:22-39`
```ts
  protected override async createData(header: SessionHeader, options: SessionDataCreateOptions): Promise<SessionData> {
    const { seed, inheritedEventCount, parentSource, signal } = options
    const log = checkSessionLog(header.id, header, seed, inheritedEventCount, 'snapshot')
    if (parentSource !== undefined) {
      appendInheritedSeedMarker(log)
      // Storage receives the complete fork log at creation, so it must pass
      // surface replay before any byte is stored.
      validateSessionLog(log.header, log.events, log.inheritedEventCount, 'shared-frozen', this.ctx.get('sessions')?.messageProjections)
    }
    const persistence = this.ctx.get('sessionPersistence')
    if (persistence === undefined) return new PersistedSessionData(log, this.ctx)
    const handle = await persistence.create(log.header, {
      inheritedEventCount: log.inheritedEventCount,
      ...parentSource === undefined ? {} : { parentSource: { ...parentSource, events: log.events } },
      ...signal === undefined ? {} : { signal },
    })
    return new PersistedSessionData(log, this.ctx, { handle, storedCount: parentSource === undefined ? 0 : log.events.length })
  }
```

### 3.2 openWrite（resume）

`openWrite` 读取完整日志，计算 interrupted closers，验证后先 `handle.append(closers)` 持久化，再构造 Session。`storedCount = log.events.length`，因为 closers 已经写入。

**Evidence** — `packages/session/session-data-persisted/src/index.ts:54-68`
```ts
  private async openWrite(id: SessionId, signal: AbortSignal | undefined): Promise<SessionData> {
    const handle = await this.openHandle(id, 'write', signal)
    try {
      // The read, crash repair, and closer write of the agent loop's resume
      // path. Semantic crash repair belongs above storage: persistence returns
      // the physically valid log; an interrupted final turn receives synthetic
      // closers that are validated with the log and stored before the Session exists.
      const read = await handle.read(0, undefined, signal === undefined ? {} : { signal })
      signal?.throwIfAborted()
      const closers = interruptedTurnClosers(read.events)
      const log = checkSessionLog(
        id, structuredClone(handle.header), [...read.events, ...closers], handle.inheritedEventCount, read.eventState,
      )
      if (closers.length > 0) await handle.append(closers)
      return new PersistedSessionData(log, this.ctx, { handle, storedCount: log.events.length })
```

### 3.3 openRead（cold read）

`openRead` 打开 read handle，读取完整日志，关闭 handle；closers 只在内存追加，`persistedEventCount` 记录真实存储长度。验证失败时统一包装成 `HarnessError(SESSION_DATA_CORRUPT)`，保留 cause。

**Evidence** — `packages/session/session-data-persisted/src/index.ts:77-90`
```ts
  private async openRead(id: SessionId, signal: AbortSignal | undefined): Promise<ReadonlySessionData> {
    const handle = await this.openHandle(id, 'read', signal)
    let read: SessionHandleReadResult
    try {
      read = await handle.read(0, undefined, signal === undefined ? undefined : { signal })
    } catch (error: unknown) {
      try {
        await handle.close()
      } catch (_closeAfterReadFailed) {
        // The read failure is the actionable cause; a close failure on the same broken handle adds nothing.
      }
      throw error
    }
    await handle.close()
    const stored = read.events
```

## 4. JSONL 后端

### 4.1 布局与文件格式

JSONL 每个 Session 一个目录：`<root>/<projectKey>/<encodedSessionId>/`，日志文件名带格式 generation 与压缩后缀（`.jsonl` 或 `.jsonl.zstd`）。第一行是 `type: 'session'` 的 header；之后一行一个 event。Session id 是不可信字符串，必须先 `encodeSegment` 成单个安全 path segment，防止 `../`、NUL、分隔符注入。

**Evidence** — `packages/session/session-persistence-jsonl/src/format.ts:191-200`
```ts
/**
 * Encode an arbitrary string as a single safe path segment, injectively over ALL JS (UTF-16)
 * strings — including lone surrogates. A {@link SessionId} is an unvalidated branded string,
 * so this neutralizes `../`, absolute paths, NUL, and separators before any filesystem use.
 * Safe code units remain literal; every other unit, including `~`, becomes
 * `~XXXX`. Operating on code units preserves lone surrogates, while special-
 * casing `.` and `..` prevents traversal by an otherwise safe whole segment.
 *
 * @param raw - the string to encode; must be non-empty (throws on `''`).
 * @returns the escaped single path segment, decodable back to `raw`.
 */
```

**Evidence** — `packages/session/session-persistence-jsonl/src/format.ts:81-95`
```ts
/**
 * The current physical header stored as the first JSONL record. The exact
 * inherited cut lives on the last tagged `session/end-seed` event.
 */
interface HeaderLine {
  type: 'session'
  version: number
  id: SessionId
  createdAt: number
  cwd?: string
  parentSession?: SessionId
  isSeeded: boolean
  origin?: SessionOrigin
  delegationDepth: number
  agentPreset?: string
}
```

### 4.2 懒物化与原子发布

`create` 不立即写文件：它注册一个 pending handle，只有第一次 append 或显式 flush 才 materialize。这样“创建了但崩溃前从未写过”的 Session 在重启后不存在。materialize 的步骤：
1. 编码 header + 第一批 events；
2. 写临时文件并 `fsync`；
3. POSIX 用 `link()` 发布（EEXIST 不会覆盖已有日志），然后 `fsync` 目录；
4. Windows 用 write-through namespace 发布；
5. 删除临时文件（失败不影响已发布日志）。

**Evidence** — `packages/session/session-persistence-jsonl/src/index.ts:341-346`
```ts
/**
 * JSONL Session persistence with historical-format migration.
 * Sessions materialize lazily: a created session is
 * visible to this process immediately, reaches disk on its first append or
 * flush, and never existed if the process crashes before that.
 */
```

**Evidence** — `packages/session/session-persistence-jsonl/src/index.ts:464-481`
```ts
    const snapshot = materializeCreateHeader(header)
    const seed = options?.parentSource?.events
    // Fail fast on a seeded/cut mismatch with the exact refusal the header
    // line encoder enforces at materialization.
    toHeaderLine(snapshot, options?.inheritedEventCount)
    const inheritedEventCount = SessionLogOffset(options?.inheritedEventCount ?? 0)
    await this.ensureRootEncoding()
    options?.signal?.throwIfAborted()
    if (this.tracker.hasPending(snapshot.id) || await this.findLog(snapshot.id, options?.signal) !== undefined) {
      throw new SessionAlreadyExistsError(snapshot.id)
    }
    options?.signal?.throwIfAborted()
    // No lock yet: before materialization there is no durable artifact for
    // another process to contend over, so the handle acquires the lock right
    // before its first log bytes publish (ensureLease); an unmaterialized
    // session leaves no filesystem footprint at all.
    this.tracker.registerCreated(snapshot, inheritedEventCount)
    const handle = this.tracker.adopt(new JsonlSessionHandle(this, snapshot.id, snapshot, 'write', { cursor: 0, materialized: false, inheritedEventCount }))
```

**Evidence** — `packages/session/session-persistence-jsonl/src/index.ts:482-486`
```ts
    if (seed === undefined) return handle
    try {
      if (seed.length === 0) await handle.flush(options)
      else await handle.append(seed, options)
      return handle
```

**Evidence** — `packages/session/session-persistence-jsonl/src/index.ts:1497-1507`
```ts
  private async writeSyncedTempFile(finalPath: string, content: Buffer | string): Promise<string> {
    const tmp = `${finalPath}.${randomBytes(6).toString('hex')}.tmp`
    const handle = await open(tmp, 'wx', 0o600)
    try {
      await handle.writeFile(content)
      await handle.sync()
    } finally {
      await handle.close()
    }
    return tmp
  }
```

**Evidence** — `packages/session/session-persistence-jsonl/src/index.ts:1434-1451`
```ts
    const tmp = await this.writeSyncedTempFile(finalPath, content)
    // Publish via link()+unlink(), NOT rename(): link fails with EEXIST if the
    // final path already exists, so two processes materializing the same id
    // concurrently cannot clobber each other. rename() would silently overwrite.
    let linked = false
    try {
      await link(tmp, finalPath)
      linked = true
    } finally {
      // Remove an unpublished temp on failure. After publication, defer cleanup
      // until the directory entry is durable so cleanup cannot reject a live log.
      /* v8 ignore next -- link failure is the TOCTOU/IO race guarded above; not reachable in test */
      if (!linked) await rm(tmp, { force: true })
    }
    // link() succeeded — the log is published. fsync the directory so the new
    // entry survives a power loss: the new link is not crash-durable until the
    // parent directory's metadata is synced.
    await this.syncDirPosix(dir)
```

### 4.3 append：写入 + fsync + 失败回滚

JSONL 的 `append` 不是简单 `appendFile`：
- 先 `materializeAppendBatch` 做 JSON 快照；
- 进入 per-handle mutation chain，保证串行；
- 第一次写前 `ensureLease()` 获取跨进程 write lock；
- 如果存在 torn tail，先 truncate 到 committed offset，再把 recovered complete events 重写；
- `appendLines` 记录写入前 size，写完后 `handle.sync()`；任何 write/sync 失败都会 truncate 回原 size，避免留下半批造成 seq 重复。

**Evidence** — `packages/session/session-persistence-jsonl/src/storage.ts:323-342`
```ts
  private async persistContiguous(batch: readonly SessionEvent[]): Promise<void> {
    if (this.access !== 'write') throw new SessionReadOnlyError(this.id, 'append')
    if (batch.length === 0) return
    await this.ensureLease()
    assertContiguous(this.id, batch, this.state.cursor)
    // Commit any pending torn-tail repair first, clearing each step's state
    // only once it lands so a failed step retries on the next mutation:
    // truncate the torn bytes, then durably rewrite the complete events
    // recovered from them (already counted in the primed cursor).
    if (this.state.tornTruncateTo !== undefined) {
      await this.storage.truncateTornTail(this.header, this.state.tornTruncateTo)
      this.state.tornTruncateTo = undefined
    }
    if (this.state.recoveredTail !== undefined) {
      if (this.state.recoveredTail.length > 0) {
        await this.storage.persistBatch(this.header, this.state.recoveredTail, this.state.materialized, this.state.inheritedEventCount)
      }
      this.state.recoveredTail = undefined
    }
    await this.storage.persistBatch(this.header, batch, this.state.materialized, this.state.inheritedEventCount)
    this.state.materialized = true
    this.state.cursor += batch.length
    this.state.primed = undefined
    this.observedLength = this.state.cursor
  }
```

**Evidence** — `packages/session/session-persistence-jsonl/src/index.ts:1560-1576`
```ts
    try {
      const { size: before } = await handle.stat()
      try {
        await handle.writeFile(content)
        await handle.sync()
      } catch (error) {
        try {
          await closeAppendHandle()
          await this.rollbackAppend(path, before)
        } catch (rollbackError) {
          throw new AggregateError([error, rollbackError], `failed to roll back append to "${path}"`)
        }
        throw error
      }
    } finally {
      await closeAppendHandle()
    }
  }
```

**Evidence** — `packages/session/session-persistence-jsonl/src/index.ts:1589-1599`
```ts
  /** Truncate the log file to `offset` bytes and fsync (discard the crash tail). */
  private async repair(meta: SessionHeader, offset: number): Promise<void> {
    const path = logPath(this.root, meta.cwd, meta.id, this.compression)
    await truncate(path, offset)
    const handle = await open(path, 'r+')
    try {
      await handle.sync()
    } finally {
      await handle.close()
    }
  }
```

> 解读：JSONL 的 `append` 实现实际上每次 batch 都 `fsync`，比 seam 契约承诺的“append best-effort”更强。但这是后端实现细节；可移植的调用方仍应以 `flush` 为 durability 边界。

### 4.4 读取与 torn tail

`SessionLogScanner` 只把“完整且成功 decode 的 JSONL 行”计入 committed prefix；最后一行没有 newline、JSON 不完整、或 `turn/end` 之前出现不可解析行时，按 recoverable tail 处理：
- 之前的 committed prefix 保留；
- 记录第一个 issue；
- 遇到 `turn/end` 仍未恢复则抛出，因为一个 turn 的结尾坏掉会让后续语义不可信；
- `finish()` 返回 `committedBytes`，写路径据此 truncate。

**Evidence** — `packages/session/session-persistence-jsonl/src/format.ts:467-477`
```ts
  finish(): SessionLogScan {
    this.finished = true
    const artifact = this.restore.finish()
    assertReleasedV4Relationships(artifact, KNOWN_SESSION_EVENT_TYPES)
    return {
      meta: this.meta,
      inheritedEventCount: SessionLogOffset(artifact.inheritedEventCount),
      events: artifact.events as unknown as SessionEvent[],
      committedBytes: this.committedBytes,
    }
  }
```

**Evidence** — `packages/session/session-persistence-jsonl/src/format.ts:501-519`
```ts
    if (this.issue !== undefined) {
      if (typeof decoded === 'object' && decoded !== null
        && (decoded as { type?: unknown }).type === 'turn/end') throw this.issue
      return
    }
    try {
      this.restore.decodeRow(decoded)
    } catch (error: unknown) {
      // Unsupported current-format rows have already been refused before recovery.
      /* v8 ignore next -- every production Session format decoder rejects with Error. */
      const detail = error instanceof Error ? error.message : String(error)
      const issue = new Error(`corrupt session log: invalid committed event at line ${this.eventLine}: ${detail}`, {
        cause: error,
      })
      if (this.recovery === 'strict') throw issue
      this.issue = issue
      if (typeof decoded === 'object' && decoded !== null
        && (decoded as { type?: unknown }).type === 'turn/end') throw issue
      return
    }
```

### 4.5 跨进程写锁

JSONL 每个 write handle 在第一次物化前获取 kernel lock（POSIX `flock`，Windows named semaphore）。锁随进程结束自动释放，因此 crash 的 holder 不会永久阻塞后继者；reader 不碰锁。没有过期时间，避免“过期后接管一个其实还活着但卡住的 writer”导致日志撕裂。

**Evidence** — `packages/session/session-persistence-jsonl/src/lease.ts:1-13`
```ts
/**
 * Cross-process write-ownership lock for one session's artifact directory,
 * held for the whole life of a write handle. The arbiter is the kernel:
 * POSIX takes a non-blocking `flock(2)` via native system support on `session.lock`
 * beside the log, and Windows holds a named kernel semaphore derived from
 * that path — never a file lock or handle, so readers, searches, and
 * directory removal proceed freely while the lock is held. Contention maps
 * to `SessionAlreadyOwnedError`; the kernel releases the lock when the
 * holder's descriptor or last object handle closes, including on any process
 * death, so a crashed holder never blocks a successor. A live but wedged
 * holder keeps the lock until its process exits: there is deliberately no
 * expiry that could expropriate a stalled writer whose resumed appends would
 * tear the log.
```

### 4.6 JSONL fork：复制完整 child history

JSONL 的 `create` 收到 `parentSource.events` 后，把整个 child log（从 seq 0 开始，已包含 inherited marker 和 closers）作为 `seed` append 到 child artifact。也就是说，JSONL 的 fork 是**复制**父前缀，而不是共享父文件。

**Evidence** — `packages/session/session-persistence-jsonl/src/index.ts:465-481`
```ts
    const seed = options?.parentSource?.events
    // Fail fast on a seeded/cut mismatch with the exact refusal the header
    // line encoder enforces at materialization.
    toHeaderLine(snapshot, options?.inheritedEventCount)
    const inheritedEventCount = SessionLogOffset(options?.inheritedEventCount ?? 0)
    await this.ensureRootEncoding()
    options?.signal?.throwIfAborted()
    if (this.tracker.hasPending(snapshot.id) || await this.findLog(snapshot.id, options?.signal) !== undefined) {
      throw new SessionAlreadyExistsError(snapshot.id)
    }
    options?.signal?.throwIfAborted()
    // No lock yet: before materialization there is no durable artifact for
    // another process to contend over, so the handle acquires the lock right
    // before its first log bytes publish (ensureLease); an unmaterialized
    // session leaves no filesystem footprint at all.
    this.tracker.registerCreated(snapshot, inheritedEventCount)
    const handle = this.tracker.adopt(new JsonlSessionHandle(this, snapshot.id, snapshot, 'write', { cursor: 0, materialized: false, inheritedEventCount }))
```

**Evidence** — `packages/session/session-persistence-jsonl/src/index.ts:482-486`
```ts
    if (seed === undefined) return handle
    try {
      if (seed.length === 0) await handle.flush(options)
      else await handle.append(seed, options)
      return handle
```

### 4.7 历史 generation 与 fail-closed

JSONL 文件名带 `vN` generation；读取当前 generation 时先检查 header 的 version，再解码 event。若 version 不是当前 `SESSION_FORMAT_VERSION`，抛 `SessionFormatUnsupportedError`，并在有 raw artifact 时把路径带进错误；不会把它误报成 corruption。

**Evidence** — `packages/session/session-persistence-jsonl/src/format.ts:336-347`
```ts
/**
 * Refuse a header carrying a format version this build does not read BEFORE
 * validating the current header shape or decoding any event row: a future
 * format need not satisfy this build's structural checks at all, and its user
 * must see "upgrade the harness", never "corrupt session log".
 * @param parsed - the JSON-parsed first line of a session artifact.
 */
function refuseForeignFormatVersion(parsed: object): void {
  const { version, id } = parsed as { version?: unknown; id?: unknown }
  if (typeof version !== 'number' || version === SESSION_FORMAT_VERSION) return
  throw new SessionFormatUnsupportedError(
    sessionFormatVersionRefusal(typeof id === 'string' ? id : String(id), version),
  )
}
```

## 5. SQLite 后端

### 5.1 schema：append-only 的结构化事实

SQLite 使用一个 `sessions.sqlite`，核心表：
- `segments`：Segment 的 `parent_id` + `base_seq`，支持 fork 共享父前缀；
- `segment_paths`：Segment 到自身/祖先的展开，使完整历史是一次 join；
- `sessions`：header JSON + `head_segment_id` + `inherited_count`；
- `events`：一行一个 event，包含 `seq`、`type`、`time`、`surface_op`、`source_seqs`、`ignorable`、`codec`、`data`；
- `cold_segments`：冷归档 locator。

`events` 和 `segments` 的 ancestry 都有 trigger 禁止 update/delete（v3 允许 cold archive 在 `codec 254` 与 inline codec 之间移动 payload，但其它列仍不可变）。这把“append-only”从代码约定提升为数据库约束。

**Evidence** — `packages/session/session-persistence-sqlite/resources/sql/schema/v3.sql:4-11`
```sql
CREATE TABLE segments (
  segment_id INTEGER PRIMARY KEY,
  segment_uuid TEXT NOT NULL UNIQUE,
  parent_id INTEGER REFERENCES segments(segment_id),
  -- Session sequence of the Segment's first event, and therefore the cut in its parent.
  base_seq INTEGER NOT NULL CHECK(base_seq >= 0),
  CHECK((parent_id IS NULL AND base_seq = 0) OR (parent_id IS NOT NULL AND parent_id != segment_id))
) STRICT;
```

**Evidence** — `packages/session/session-persistence-sqlite/resources/sql/schema/v3.sql:69-84`
```sql
-- A rowid table: event payloads are large, and a clustered composite key would repeat through interior pages.
CREATE TABLE events (
  event_no INTEGER PRIMARY KEY,
  segment_id INTEGER NOT NULL REFERENCES segments(segment_id),
  -- The event's Session sequence, not an offset within its Segment.
  seq INTEGER NOT NULL CHECK(seq >= 0),
  type TEXT NOT NULL,
  time INTEGER NOT NULL,
  surface_op TEXT,
  source_seqs TEXT,
  ignorable INTEGER CHECK(ignorable IS NULL OR ignorable = 1),
  codec INTEGER NOT NULL CHECK(codec >= 0),
  data ANY NOT NULL,
  UNIQUE(segment_id, seq),
  CHECK((codec = 0 AND typeof(data) = 'text') OR (codec > 0 AND typeof(data) = 'blob'))
) STRICT;
```

**Evidence** — `packages/session/session-persistence-sqlite/resources/sql/schema/v3.sql:88-98`
```sql
-- Only a recorded cold Segment can move its payload between codec 254 and an inline codec.
CREATE TRIGGER events_no_update BEFORE UPDATE ON events
WHEN NEW.event_no IS NOT OLD.event_no OR NEW.segment_id IS NOT OLD.segment_id OR NEW.seq IS NOT OLD.seq
  OR NEW.type IS NOT OLD.type OR NEW.time IS NOT OLD.time OR NEW.surface_op IS NOT OLD.surface_op
  OR NEW.source_seqs IS NOT OLD.source_seqs OR NEW.ignorable IS NOT OLD.ignorable
  OR NOT EXISTS (SELECT 1 FROM cold_segments WHERE segment_id = OLD.segment_id)
  OR NOT ((OLD.codec IN (0, 1) AND NEW.codec = 254 AND length(NEW.data) = 0)
    OR (OLD.codec = 254 AND NEW.codec IN (0, 1)))
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;

CREATE TRIGGER events_no_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
```

**Evidence** — `packages/session/session-persistence-sqlite/src/schema.ts:7-12`
```ts
/** Segment storage schema version, monotonic; each increase has a step in `migrations/`. */
export const SCHEMA_VERSION = 3
/** SQLite `application_id` of a Segment store. */
export const APPLICATION_ID = 0x44535043
/** Tables every current database holds; a database missing one is refused. */
export const TABLES = ['events', 'segment_paths', 'segments', 'sessions', 'cold_segments']
```

### 5.2 连接与提交：WAL + FULL synchronous + group commit

SQLite 连接设置 `foreign_keys=ON`、`synchronous=FULL`、`journal_mode=WAL`。写入使用事务（默认 `IMMEDIATE`）；多个 writer 的 append 会在一个 group commit 中共享一次事务/一次 fsync，每个 batch 用 `SAVEPOINT`/`RELEASE` 隔离，单个 batch 失败只回滚到自己的 savepoint，不影响同组其它 batch。

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:410-418`
```ts
      const opened = new DatabaseSync(this.path, { timeout: BUSY_TIMEOUT_MS })
      db = opened
      // Connection pragmas stay inline: each is one setting whose meaning is this call site.
      // Readers can acquire a snapshot as soon as schema creation commits.
      // A 16 KiB page cuts the padding that large `data` values leave at the end of a page: 1.3% of a 370 MB store,
      // against 6% more per-page slack in a small one. WAL requires the change before the first write.
      opened.exec('PRAGMA foreign_keys = ON; PRAGMA synchronous = FULL; PRAGMA page_size = 16384; PRAGMA journal_size_limit = 67108864;')
      const deadline = performance.now() + BUSY_TIMEOUT_MS
      for (;;) {
        try { opened.exec('PRAGMA journal_mode = WAL'); break }
```

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:476-490`
```ts
  private transaction<T>(db: DatabaseSync, operation: () => T, mode: 'IMMEDIATE' | 'DEFERRED' = 'IMMEDIATE'): T {
    this.assertHealthy()
    // Transaction control stays inline here and in the group commit: each statement is a keyword this code sequences.
    db.exec(`BEGIN ${mode}`)
    let result: T
    try { result = operation() }
    catch (error: unknown) {
      try { if (db.isTransaction) db.exec('ROLLBACK') }
      catch (rollbackError: unknown) {
        this.failure = unknownOutcome(new AggregateError([error, rollbackError], 'SQLite operation and rollback failed'))
        throw this.failure
      }
      throw error
    }
    try { db.exec('COMMIT'); return result }
```

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:1240-1259`
```ts
    while (this.commitQueue.length > 0) {
      await setImmediate()
      const group = this.takeCommitGroup()
      const failures = new Map<PendingAppend, unknown>()
      try {
        await this.commit(db, () => {
          for (const entry of group) {
            db.exec('SAVEPOINT batch')
            try {
              const row = this.ensureRow(db, entry.header)
              assertContiguous(entry.header.id, entry.batch, row.event_count)
              this.insertEvents(db, row.head_segment_id, entry.encoded)
              db.exec('RELEASE batch')
            } catch (error: unknown) {
              if (!db.isTransaction) throw error
              try { db.exec('ROLLBACK TO batch; RELEASE batch') }
              catch (rollbackError: unknown) { throw new AggregateError([error, rollbackError], 'SQLite batch and its savepoint rollback failed') }
              failures.set(entry, error)
            }
          }
        })
```

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:1447-1457`
```ts
  /** Join all admitted writer operations; commits already use FULL synchronous durability. */
  async flush(): Promise<void> {
    this.check()
    const results = await Promise.allSettled([...this.writers.values()].map(async (handle) => {
      try { await handle.flush() } catch (error: unknown) {
        if (error instanceof SessionHandleClosedError) await handle.close(); else throw error
      }
    }))
    const failures = results.filter(result => result.status === 'rejected').map((result): unknown => result.reason)
    if (failures.length > 0) throw new AggregateError(failures, 'SQLite flush failed')
  }
```

### 5.3 SQLite fork：共享父 Segment

`createFork` 的关键步骤：
1. 如果父 Session 有 live writer，先 `closeCompletion` 或 `flush`，确保 `endSeq` 之前的父前缀 durable；
2. `source.events.slice(source.endSeq)` 只取 child 自己新增的事件；
3. 在事务中读取 parent row，校验 `source.endSeq <= parent.event_count`（否则 `SESSION_FORK_PREFIX_NOT_PERSISTED`）；
4. `cut(parent, source.endSeq)` 计算父 Segment 内的偏移，`newSegment(cut.parent, cut.end)` 创建 child head，挂到 parent 的对应位置；
5. `insertSession(header, head, inheritedCount, encoded)` 写 child header 和新增 events。

因此 SQLite fork 不需要复制父事件，父前缀通过 `segment_paths` join 共享；只有 child 新增的事件写新 Segment。

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:895-907`
```ts
  /** Share the parent's persisted prefix and commit the child's remaining events under one creation lease. */
  private async createFork(header: SessionHeader, inheritedCount: number,
    source: NonNullable<SessionPersistenceCreateOptions['parentSource']>, signal?: AbortSignal): Promise<SqliteSessionHandle> {
    // A live parent writer drains its admitted events first so the shared prefix is durable.
    const writer = this.writers.get(source.sessionId)
    if (writer !== undefined) await (writer.closeCompletion ?? writer.flush())
    signal?.throwIfAborted()
    const events = materializeAppendBatch(source.events.slice(source.endSeq))
    assertContiguous(header.id, events, source.endSeq)
    const encoded = await this.encodeBatch(events)
    const db = await this.database()
    const handle = await this.admit(header, 'write', inheritedCount, false,
      await this.acquireWriteLease(header, true))
```

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:917-930`
```ts
        const committed = await this.commit(db, () => {
          this.check(); signal?.throwIfAborted()
          if (this.row(db, header.id) !== undefined) throw new SessionAlreadyExistsError(header.id)
          const parent = this.row(db, source.sessionId)
          if (parent === undefined) throw new SessionPersistenceNotFoundError(source.sessionId)
          if (source.endSeq > parent.event_count) {
            throw new HarnessError(`Parent Session "${source.sessionId}" is not persisted through ${source.endSeq} events`, 'SESSION_FORK_PREFIX_NOT_PERSISTED')
          }
          if (source.endSeq > 0 && this.coldRow(db, source.sessionId) !== undefined) return false
          const cut = this.cut(db, parent, source.endSeq)
          const head = this.newSegment(db, segmentId(randomUUID()), cut.parent, cut.end)
          this.insertSession(db, header, head, inheritedCount, encoded)
          return true
        })
        if (committed) break
```

### 5.4 路由记录与可见性

SQLite 数据库可能被多个 root/config 共享，因此每个 Session 在 `.segments/<sha256(id)>.json` 有一个 routing record，记录 `{ id, database }`。`create`/import 先在数据库 commit，再发布 routing record；如果 commit 成功但 publication 失败，错误是 `SESSION_STORAGE_PUBLICATION`，提示“history committed, close and reopen”。读取时先读 routing record，校验 id 和 database path；没有 record 时回退到当前数据库的 `stat`。

**Evidence** — `packages/session/session-persistence-sqlite/src/persistence.ts:153-166`
```ts
  /**
   * Atomically publish durable backend selection once per Session in this provider after the database commit.
   * @param id - committed Session identity.
   */
  protected async publish(id: SessionId): Promise<void> {
    if (this.publishedRoutes.has(id)) return
    if (process.platform === 'win32') await ensureDurableDirectoryWin32(this.directory)
    else await mkdir(this.directory, { recursive: true, mode: 0o700 })
    const path = this.markerPath(id)
    try {
      this.readMarker(await readFile(path, 'utf8'), path, id)
      await this.syncDirectory()
      this.publishedRoutes.add(id)
      return
    } catch (error: unknown) { if (!isAbsent(error)) throw error }
```

**Evidence** — `packages/session/session-persistence-sqlite/src/persistence.ts:186-190`
```ts
  private async syncDirectory(): Promise<void> {
    if (process.platform === 'win32') return
    const directory = await open(this.directory, 'r')
    try { await directory.sync() } finally { await directory.close() }
  }
```

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:1035-1042`
```ts
  /** Publish routing after a commit; the committed rows stay authoritative when publication fails. */
  private async route(id: SessionId): Promise<void> {
    try { await this.published(id) }
    catch (error: unknown) {
      throw new HarnessError('Session history committed, but routing publication failed; close and reopen the Session',
        'SESSION_STORAGE_PUBLICATION', { cause: error })
    }
  }
```

### 5.5 SQLite live 写入与 flush

SQLite 后端订阅 `session/event`：按 session id 找到 write handle，`receive(event)` 把事件复制并放入 `LiveWriteBuffer`；`session/flush` 调 handle.flush；`session/disposed` 调 handle.close。`LiveWriteBuffer` 在 200ms 或 256 events 时自动 drain，失败会暂停自动重试并保留 batch，等待显式 flush 重试。显式 `SessionHandle.append` 会先 drain live buffer，避免 abort/fail 的显式 append 把 live 事件一起丢掉。

**Evidence** — `packages/session/session-persistence-sqlite/src/buffer.ts:35-47`
```ts
  append(events: readonly SessionEvent[], report: (error: unknown) => void): void {
    this.events.push(...events)
    this.report = report
    if (this.paused || !this.options.canSchedule()) return
    if (this.events.length >= this.options.maxEvents) {
      void this.drain().catch(report)
    } else if (this.timer === undefined) {
      this.timer = setTimeout(() => {
        this.timer = undefined
        void this.drain().catch(report)
      }, this.options.delayMs)
    }
  }
```

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:1423-1437`
```ts
  install(ctx: Context, beforeClose?: () => Promise<void>): void {
    ctx.effect(() => async () => { await beforeClose?.(); await this.close() })
    ctx.on('session/event', (session, event) => {
      const handle = this.writers.get(session.id)
      if (handle !== undefined) void handle.receive(event).catch((error: unknown) => {
        ctx.logger.error(`SQLite persistence failed for ${session.id}: ${String(error)}`)
      })
    })
    ctx.on('session/flush', session => this.writers.get(session.id)?.flush())
    ctx.on('session/disposed', (session) => {
      const handle = this.writers.get(session.id)
      if (handle !== undefined) void handle.close().catch((error: unknown) => {
        ctx.logger.error(`SQLite handle close failed for ${session.id}: ${String(error)}`)
      })
    })
  }
```

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:1572-1584`
```ts
  async append(events: readonly SessionEvent[], options?: SessionHandleAppendOptions): Promise<void> {
    this.check()
    if (this.access !== 'write') throw new SessionReadOnlyError(this.id, 'append')
    if (events.length === 0) return
    options?.signal?.throwIfAborted()
    const batch = materializeAppendBatch(events)
    // Live and explicit batches own separate durable writes. Drain admitted live
    // events first so an aborted or failed explicit append cannot take them.
    await this.drainLive()
    /* v8 ignore next -- concurrent admission can follow a completed drain before append resumes. */
    while (this.buffer.length > 0) await this.drainLive()
    options?.signal?.throwIfAborted()
    this.primed = undefined
    return this.enqueue(async () => {
```

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:1596-1609`
```ts
  async flush(options?: SessionHandleFlushOptions): Promise<void> {
    this.check()
    if (this.access !== 'write') throw new SessionReadOnlyError(this.id, 'flush')
    options?.signal?.throwIfAborted()
    do { await this.drainLive() } while (this.buffer.length > 0)
    return this.enqueue(async () => {
      options?.signal?.throwIfAborted()
      try { await this.store.materialize(this.header) }
      catch (error: unknown) {
        if (error instanceof HarnessError && error.code === 'SESSION_STORAGE_PUBLICATION') this.failure = error
        throw error
      }
    }, options?.signal)
  }
```

### 5.6 SQLite cold archive

超过配置的 `coldAfterDays` 的 Session 可以被归档成 whole-session JSONL + zstd 文件；`cold_segments` 只保存 archive UUID / sha256 / compressed bytes。读取时 `readArchive` 校验文件长度和 sha256，再解压、逐行 decode；archive 不允许 recoverable suffix，必须是完整 JSONL。

**Evidence** — `packages/session/session-persistence-sqlite/src/cold.ts:43-53`
```ts
/** Publish a synced archive before the database can refer to it.
 * @param directory - the already durable archive directory.
 * @param header - the Session header to encode.
 * @param inheritedCount - the exact fork prefix length stored in the header.
 * @param history - the Session's validated events in sequence order.
 * @param eventCount - the number of events the archive must contain.
 * @param signal - cancels work before publishing the archive.
 * @returns the published archive identity, or undefined when the stream ends early or exceeds the byte cap.
 */
export async function archiveSession(directory: string, header: SessionHeader, inheritedCount: SessionLogOffset,
  history: AsyncIterable<SessionEvent>, eventCount: number, signal: AbortSignal): Promise<ColdArchive | undefined> {
```

**Evidence** — `packages/session/session-persistence-sqlite/src/cold.ts:103-118`
```ts
export async function readArchive(directory: string, locator: ColdArchive, signal?: AbortSignal): Promise<ColdSnapshot> {
  const file = await open(join(directory, `${locator.archive}.jsonl.zst`), 'r')
  const compressed = Buffer.alloc(locator.bytes + 1)
  let offset = 0
  try {
    while (offset < compressed.length) {
      const { bytesRead } = await file.read(compressed, offset, compressed.length - offset, offset)
      if (bytesRead === 0) break
      offset += bytesRead
    }
  } finally { await file.close() }
  const body = compressed.subarray(0, offset)
  if (offset !== locator.bytes || createHash('sha256').update(body).digest('hex') !== locator.sha256) {
    throw new Error('Cold Session archive does not match its recorded length and checksum')
  }
  return scanArchive(await decompress(body, { maxOutputLength: MAX_ARCHIVE_BYTES }), signal)
}
```

## 6. flush 与 checkpoint 语义

### 6.1 三层 flush

1. **SessionHandle.flush**：后端 durability barrier；materialize empty session；drain live buffer。
2. **SessionPersistence.flush**：一次性 flush 该 service instance 所有 active write handle；一个失败也继续 flush 其它 handle，最后抛 `AggregateError`。
3. **SessionStore.flush**：不直接碰存储，而是 dispatch `session/flush` 给注册的 listener（持久化后端就是 listener），并返回“是否至少有一个 listener 参与”；listener 全部 settle 后，若有失败抛第一个失败。

**Evidence** — `packages/core/session/src/store.ts:62-75`
```ts
  /**
   * Dispatch the awaited `session/flush` durability checkpoint for `session`,
   * with the carrier captured at {@link enter}. THE flush entry point: the
   * store owns the carrier, so callers (the checkpoint policy's per-request
   * barrier, goal-round-driver's idle checkpoint, teardown drains, and consumers
   * that flush themselves before reading storage) must come through here
   * rather than dispatch a raw `ctx.parallel('session/flush', …)` — one owner
   * and one spelling.
   * @param session - the session whose buffered events must reach durable storage.
   * @returns whether at least one durability listener participated, after every
   *   listener has settled successfully.
   * @throws the first registered listener failure after every listener settles.
   */
  flush(session: Session): Promise<boolean>
```

**Evidence** — `packages/core/session-store/src/index.ts:735-752`
```ts
  async flush(session: SessionInterface): Promise<boolean> {
    const { carrier } = this.liveEntryFor(session)
    const callbackArgs: unknown[] = [session]
    const callbacks = collectSessionCallbacks(this.ctx, [carrier, 'session/flush', session])
    const results = await Promise.allSettled(callbacks.map((callback) => {
      try {
        return callback(...callbackArgs)
      } catch (error: unknown) {
        // Preserve the listener's exact rejection value; flush is a caller-owned
        // failure boundary, and Cordis listeners may throw arbitrary values.
        // oxlint-disable-next-line typescript/prefer-promise-reject-errors
        return Promise.reject(error)
      }
    }))
    const failure = results.find((result): result is PromiseRejectedResult => result.status === 'rejected')
    if (failure !== undefined) throw failure.reason
    return callbacks.length > 0
  }
```

**Evidence** — `packages/session/session-persistence-jsonl/src/storage.ts:521-536`
```ts
  async flushAll(): Promise<void> {
    const errors: unknown[] = []
    for (const writer of [...this.writers.values()]) {
      if (writer === null) continue // a claim mid-construction routes nothing yet
      try {
        await writer.drainLive()
        await writer.flush()
      } catch (error: unknown) {
        // A handle closed during the sweep counts as flushed: close itself
        // drained the routed buffer durably before refusing this flush.
        if (error instanceof SessionHandleClosedError) continue
        errors.push(error)
      }
    }
    if (errors.length > 0) throw new AggregateError(errors, `${this.name} flush failed`)
  }
```

### 6.2 checkpoint policy：在副作用边界建立 durability

`session-checkpoint-policy` 在三个语义边界 flush：
1. **模型请求前**：`llm/stream` 的 wrapper 先 `ctx.sessions.flush(session)`，成功后才 `yield* next()`；checkpoint 失败则 adapter 不会被调用（fail-closed）。
2. **顶层工具执行前**：`tools/execute` 且 `agent !== undefined && parent === undefined` 时先 flush；如果 flush 后发现 signal aborted，返回 `TOOL_ABORTED_BEFORE_DISPATCH` 结果，不执行工具 body。
3. **每次请求前**：`agent/pre-step` 先 flush 上一个 step 提交的所有事件。

这样即使 turn/end 本身不 flush，模型下一次请求和工具副作用之前，已经有一个明确的 durable 边界。

**Evidence** — `packages/session/session-checkpoint-policy/src/index.ts:29-38`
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

**Evidence** — `packages/session/session-checkpoint-policy/src/index.ts:63-82`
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

  // Before each request, persist everything committed by the preceding step;
  // the first step's call is an intentional no-op beyond any prompt intake.
  ctx.on('agent/pre-step', async ({ agent }, next): Promise<PreStepDecision> => {
    await ctx.sessions.flush(agent.session)
    return next()
  })
}
```

**Evidence** — `packages/core/session/src/types.ts:282-289`
```ts
  /**
   * Closes turn `turn` with the {@link TurnEndReason} that ended it. A turn
   * with no entered step has no `step/start` or `step/end`. The loop does not await a
   * flush at turn boundaries: `dsh-session-checkpoint-policy` owns the
   * per-request durability checkpoint, and consumers that read storage after
   * `whenIdle()` flush themselves. Success commits the turn; rejection is
   * reported live and does not prevent later work.
   */
```

### 6.3 close 也是 durability 边界

write handle 的 `close()` 先 drain routed live buffer，再等待 chain 上的 in-flight mutation，然后释放 lease；如果 drain 或 release 失败，仍会释放 in-process claim，并抛 `AggregateError`。这保证正常 teardown 不会因为“忘了 flush”而丢掉已 admit 的事件。

**Evidence** — `packages/session/session-persistence-jsonl/src/storage.ts:227-246`
```ts
  close(): Promise<void> {
    return this.closing ??= (async () => {
      let drainFailure: unknown
      // Producers on other fibers may still publish while close waits for
      // in-flight mutations (root disposal is concurrent), so drain again
      // until a full pass leaves the routed buffer empty. The chain never
      // rejects because run() swallows each operation's rejection after its
      // caller observed it.
      for (;;) {
        try {
          await this.drainLive()
        } catch (error: unknown) {
          drainFailure = error
          break
        }
        await this.chain
        if (this.buffered.length === 0) break
      }
      // After a drain failure the chain may still hold in-flight mutations.
      await this.chain
      // Free the in-process claim no matter how the kernel-lock release
      // fares: a skipped releaseHandle would wedge the id in this process
      // behind a lock the kernel may already have dropped.
      const failures: Error[] = []
```

## 7. projection 模型

### 7.1 registry：state-driven、eager drive、consistent cut

`SessionProjectionRegistry`（`ctx.sessionProjections`）管理一组 `ProjectionDefinition`：
- `key`：投影键；
- `stateSchema`：校验持久化 state；
- `init(header, inheritedEventCount)`：空日志初始 state；
- `apply(state, event)`：纯同步 fold；不关心的事件必须返回**同一个 state reference**，`Object.is` 没变就不产生下游工作；
- `wire.view(state)`：可选客户端视图；
- `stateVersion`：持久化缓存失效版本。

registry 在 `session/event` 上 **eager drive**：每条 committed event 过每个 unit 的 `apply`，更新 per-session cell 的 `state` 和 `observedSeq`。`snapshot` 返回一个 `asOfSeq` 和所有选中 wire unit 的值，二者来自同一个 log cut。`checkpoint(session)` 返回每个 unit 的 `{ ver, seq, val }`，`val` 是 detached `structuredClone`。

**Evidence** — `packages/session/session-projection/src/index.ts:13-15`
```ts
 * Whole-value event rule (load-bearing): a state-carrying log event MUST
 * carry the complete post-change state, never a bare delta — it keeps every
 * unit's transition trivially cheap and every served value self-describing.
```

**Evidence** — `packages/session/session-projection/src/index.ts:89-104`
```ts
  stateSchema: ZodType<S>
  /**
   * State for the empty log and its immutable Session metadata.
   * @param header - immutable metadata for the Session being projected.
   * @param inheritedEventCount - exact fork-inherited prefix length.
   * @returns the initial state.
   */
  init(header: SessionHeader, inheritedEventCount: SessionLogOffset): NoInfer<S>
  /**
   * Pure transition: previous state + one committed event → next state. A
   * unit uninterested in an event MUST return the same state reference — an
   * unchanged reference (`Object.is`) produces zero downstream work.
   * @param state - the state covering all prior events.
   * @param event - the next committed session event.
   * @returns the next state (same reference when the event is not the unit's).
   */
  apply(state: NoInfer<S>, event: SessionEvent): NoInfer<S>
```

**Evidence** — `packages/session/session-projection/src/index.ts:182-192`
```ts
/**
 * One consistent read cut over every registered client-visible unit for one session.
 * `asOfSeq` is the shared watermark — the seq of the last event every value
 * reflects (`-1` for an empty log).
 */
export interface ProjectionSnapshot {
  /** Seq of the last event the values reflect; -1 for an empty log. */
  asOfSeq: SessionSeqCursor
  /** Whole current client value per registered key. */
  values: Partial<SessionProjectionMap>
}
```

**Evidence** — `packages/session/session-projection/src/index.ts:194-209`
```ts
/**
 * One unit's checkpoint: its internal state (plain JSON by the unit
 * contract), the seq of the last event folded into it, and the unit
 * `stateVersion` that produced it — the persisted projection-cache row
 * `(sessionId, key, ver, seq, val)` minus the two outer keys. A row is
 * never authoritative, only a fold shortcut: `restore` discards it on a
 * version mismatch or when it claims events past the stored log end.
 */
export interface ProjectionCheckpointRow {
  /** The registering unit's `stateVersion` at fold time. */
  ver: number
  /** Seq of the last event folded into `val`; -1 for the empty log. */
  seq: SessionSeqCursor
  /** The unit's internal state — plain JSON per the unit contract. */
  val: unknown
}
```

**Evidence** — `packages/session/session-projection/src/index.ts:304-321`
```ts
  constructor(ctx: Context) {
    super(ctx, 'sessionProjections')
    ctx.on('session/created', (session: Session) => {
      if (session.seq !== 0) return
      const view = session.readonlyView()
      for (const registration of this.registrations.values()) {
        if (registration.refs === 0) continue
        if (registration.cells.has(view)) continue
        registration.cells.set(view, {
          state: registration.def.init(session.header, session.inheritedEventCount),
          observedSeq: -1,
          views: [undefined, undefined],
        })
      }
    })
    ctx.on('session/event', (session: Session, event: SessionEvent) => {
      this.drive(session, event)
    })
  }
```

### 7.2 从 checkpoint restore：seq 是 staleness，ver 是语义

`restore(checkpoint, events, baseSeq, header, inheritedEventCount)` 的规则：
- 一行可用必须 `row.ver === def.stateVersion`，`row.seq >= baseSeq - 1`，`row.seq <= endSeq`；
- 不可用且 `baseSeq > 0` 时抛错，要求调用方从 seq 0 重读——因为 `init` 只在完整日志上有意义；
- 可用时从 `row.seq` 之后 replay 到 `events` 末尾；
- 返回 `snapshot` 和 refreshed checkpoint（refreshed 的 `seq` 是日志末尾）。

`restoreFloor(checkpoint)` 返回一个“比最低可用 watermark 再低一条”的 offset：这样 tail read 能证明 stored log 是否已经缩短到 watermark 以下；如果读回的 end 低于 watermark，restore 会拒绝，而不是把 stale row 当成 current。

**Evidence** — `packages/session/session-projection/src/index.ts:660-670`
```ts
export function restoreFloor(checkpoint: ProjectionCheckpoint): SessionLogOffset | undefined {
    let floor: number | undefined
    for (const registration of this.registrations.values()) {
      if (registration.refs === 0) continue
      const row = checkpoint[registration.def.key]
      const need = row !== undefined && row.ver === registration.def.stateVersion
        ? Math.max(row.seq + 1, 0)
        : 0
      floor = floor === undefined ? need : Math.min(floor, need)
    }
    return floor === undefined ? undefined : SessionLogOffset(Math.max(floor - 1, 0))
  }
```

**Evidence** — `packages/session/session-projection/src/index.ts:742-759`
```ts
    const endSeq: SessionSeqCursor = events.at(-1)?.seq ?? cursorBefore(baseSeq)
    const beforeBase = cursorBefore(baseSeq)
    const values: Record<string, unknown> = {}
    const refreshed: ProjectionCheckpoint = {}
    for (const registration of this.registrations.values()) {
      if (registration.refs === 0) continue
      const def = registration.def
      const row = checkpoint[def.key]
      const usable = row !== undefined
        && row.ver === def.stateVersion
        && row.seq >= beforeBase
        && row.seq <= endSeq
      if (!usable && baseSeq > 0) {
        throw new Error(
          `session projection ${JSON.stringify(def.key)} cannot restore from seq ${baseSeq}: `
          + 'its checkpoint row is missing, version-mismatched, or beyond the supplied log end; re-read from seq 0',
        )
      }
      let state = usable
        ? def.stateSchema.parse(row.val)
        : def.init(header, inheritedEventCount)
```

**Evidence** — `packages/session/session-projection/src/index.ts:760-774`
```ts
      const from = usable ? row.seq : beforeBase
      const startIndex = from - baseSeq + 1
      for (let index = startIndex; index < events.length; index++) {
        const event = events[index]
        const expectedSeq = SessionSeq(baseSeq + index)
        if (event === undefined || event.seq !== expectedSeq) {
          throw new Error(`session projection ${JSON.stringify(def.key)} cannot restore across missing seq ${String(expectedSeq)}`)
        }
        state = def.apply(state, event)
      }
      if (def.wire !== undefined) values[def.key] = def.wire.viewSchema.parse(def.wire.view(state))
      refreshed[def.key] = { ver: def.stateVersion, seq: endSeq, val: state }
    }
    return {
      snapshot: { asOfSeq: endSeq, values: values },
      checkpoint: refreshed,
    }
  }
```

`hydrate` 用于“已经 prepared/opened 的 Session 或 data”：它把 cache rows 作为起点，把 supplied exact log 推进到 observation cut，但不写 checkpoint（因为 logical observation 可能包含尚未 durable 的 recovery events）。如果 cache row 不可用，`hydratePrepared` 会 catch 并从空 checkpoint 重试，保证 stale schema 不会让合法 Session 不可读。

**Evidence** — `packages/session/session-projection/src/index.ts:793-809`
```ts
  hydrate(
    session: Session | ReadonlySessionData,
    checkpoint: ProjectionCheckpoint,
    events: readonly SessionEvent[],
    baseSeq: SessionLogOffset,
  ): ProjectionSnapshot {
    const endSeq: SessionSeqCursor = events.at(-1)?.seq ?? cursorBefore(baseSeq)
    const view = viewOf(session)
    let complete = true
    for (const registration of this.registrations.values()) {
      if (registration.refs === 0) continue
      const current = registration.cells.get(view)
      if (current?.observedSeq !== endSeq) {
        complete = false
        break
      }
    }
```

### 7.3 projection cache：durable 的 fold shortcut

`SessionProjectionCache` 把 registry checkpoint 持久化到 `session_projcache` domain（`per-record`，每个 session 一个 document）。记录包含：
- `identity`：`formatVersion`、`createdAt`、`cwd`、`isSeeded`、`inheritedEventCount`；
- `rows`：每个 key 的 `{ ver, seq, val }`。

`identity` 的作用是防止“同一个 id 被删除后重建”或“持久化 root 被换掉”时旧 cache seed 到无关日志；`identityMatches` 同时校验 format generation、lifecycle 字段和 inherited cut。`formatVersion` 缺失的旧记录不可用于 hydration，因为它无法证明当时的 fold 语义。

**Evidence** — `packages/session/session-projection-cache/src/spec.ts:29-34`
```ts
export const checkpointRow = z.object({
  ver: z.number().int().nonnegative(),
  seq: z.number().int().gte(-1).transform((value): SessionSeqCursor =>
    value === -1 ? -1 : SessionSeq(value)),
  val: z.custom<JsonValue>(isJsonValue, { message: 'checkpoint state must be losslessly JSON-serializable' }),
})
```

**Evidence** — `packages/session/session-projection-cache/src/spec.ts:36-51`
```ts
/**
 * The stored-log identity a record is bound to: the immutable header fields
 * that distinguish one session lifecycle from another under the same id. A
 * session id names a slot, not a lifecycle — a deleted-then-recreated id, or
 * a persistence root swapped under a surviving cache, would otherwise let an
 * old record pass every watermark check and seed state folded from an
 * unrelated log. Reads validate this against the live header (listing) or
 * the stored header (cold read) before accepting any record.
 *
 * The format and lineage fields are optional because records admitted through
 * `compatibleVersions` predate them. The reader (`identityMatches`) refuses an
 * absent format generation because no current Session log can prove that
 * record's fold semantics. It interprets absent lineage as unseeded only after
 * the format generation matches. Current-version writes always store all three
 * fields.
 */
```

**Evidence** — `packages/session/session-projection-cache/src/spec.ts:52-58`
```ts
export const checkpointIdentity = z.object({
  formatVersion: z.number().int().nonnegative().optional(),
  createdAt: z.number().int().nonnegative(),
  cwd: z.string().optional(),
  isSeeded: z.boolean().optional(),
  inheritedEventCount: z.number().int().nonnegative().transform(SessionLogOffset).optional(),
})
```

**Evidence** — `packages/session/session-projection-cache/src/spec.ts:100-107`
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

**Evidence** — `packages/session/session-projection-cache/src/index.ts:40-57`
```ts
/**
 * The identity a Session header alone witnesses: the format generation the
 * fold must have run under and the fields that distinguish one lifecycle
 * stored under a session id. The read-only listing face matches exactly this.
 */
type LifecycleIdentity = Omit<CurrentCheckpointIdentity, 'inheritedEventCount'>

/**
 * Complete identity written by the current cache generation: the lifecycle
 * identity plus the exact inherited cut, which only a caller holding the
 * Session or its body knows. The fold face (hydration, checkpoint writes)
 * matches this.
 */
type CurrentCheckpointIdentity = CheckpointIdentity & {
  formatVersion: number
  isSeeded: boolean
  inheritedEventCount: SessionLogOffset
}
```

### 7.4 cache 写入顺序：先 flush log，再写 cache

`SessionProjectionCache.write(session)`：
1. `ctx.sessionProjections.checkpoint(session)` 取 cut（state 是 live reference，先 snapshot）；
2. `markClean` 清 dirty/timer；
3. 如果 Session 仍在 store 中，`await ctx.sessions.flush(session)`——保证 cut 内的所有事件已经 durable；
4. `put(id, identity, rows)` 写 cache。

顺序是刻意的：cache 可以落后于 log（下一个 cold read 多 replay 一段），但绝不能领先于 log（否则 cache 会包含“日志中不存在的事件”折叠出的 phantom value）。detach 后 store entry 已移除，persistence 自己的 retirement drain 覆盖该路径；cold read 的 anchored floor 会再兜底。

**Evidence** — `packages/session/session-projection-cache/src/index.ts:258-273`
```ts
  async write(session: Session): Promise<void> {
    const rows = this.ctx.sessionProjections.checkpoint(session)
    this.markClean(session)
    // Durability barrier: the checkpoint cut was taken above, so flushing
    // AFTER it guarantees every event inside the cut is durably logged
    // before the cache row lands — a crash can leave the cache behind the
    // log (longer tail replay) but never ahead of it (phantom values folded
    // from events no stored log contains). At detach the store entry is
    // already gone; persistence's own retirement drain covers that path and
    // any residual overreach is caught by the cold read's anchored floor.
    if (this.ctx.sessions.get(session.id) === session) await this.ctx.sessions.flush(session)
    await this.put(
      session.id,
      identityOf(session.header, session.inheritedEventCount),
      rows,
    )
  }
```

写入时机由 throttle + mandatory points 组成：
- `session/event` 的 `turn/end`：立即 `flushSoft('turn/end')`；
- 普通事件：累计 `pending`，达到 `writeEveryEvents` 立即写，否则 arm `writeIntervalMs` timer；
- `session/created`：第一次 mandatory write，捕获 seed-derived 值（例如 fork child 的 title）；
- `session/disposed`：最后一次 mandatory write（live-to-cold）；
- 所有 `flushSoft` 都是 fail-soft：失败只 warn，cache 留待下次自愈。

**Evidence** — `packages/session/session-projection-cache/src/index.ts:313-332`
```ts
  private installWritePath(): void {
    // Every committed event advances the dirty counter; turn/end is a
    // mandatory point (the durable value most reads want is the turn-final
    // one), count/interval throttle the in-turn stream.
    this.ctx.on('session/event', (session: Session, event: SessionEvent) => {
      if (event.type === 'turn/end') {
        void this.flushSoft(session, 'turn/end')
        return
      }
      const state = this.dirty.get(session) ?? { pending: 0, timer: undefined }
      this.dirty.set(session, state)
      state.pending += 1
      if (state.pending >= this.config.writeEveryEvents) {
        void this.flushSoft(session, 'count threshold')
        return
      }
      state.timer ??= setTimeout(() => {
        void this.flushSoft(session, 'interval')
      }, this.config.writeIntervalMs)
    })
```

**Evidence** — `packages/session/session-projection-cache/src/index.ts:339-351`
```ts
    this.ctx.on('session/created', (session: Session) => {
      void this.flushSoft(session, 'create')
    })

    // Detach (the live-to-cold moment): the final mandatory point. After
    // this write the cold-read ladder serves the session from the cache.
    // flushSoft's synchronous prefix reads and resets the dirty state, so
    // dropping it (timer already cleared by markClean) right after is safe.
    this.ctx.on('session/disposed', (session: Session) => {
      void this.flushSoft(session, 'detach')
      this.markClean(session)
      this.dirty.delete(session)
    })
```

### 7.5 cache cold read：从完整日志重建并回写

`coldSnapshot(meta, inheritedEventCount, events)` 不咨询 persistence，调用方必须提供完整 log：
- `recordFor(meta.id, identity)` 找到 identity 匹配的 cache row；
- `sessionProjections.restore(rows, events, 0, meta, inheritedEventCount)` 从 row seed，replay 全部 events；
- 返回 `snapshot`（日志末尾 cut）；
- fire-and-forget `put` 回写 refreshed checkpoint；失败只 warn（下次 cold read 多 replay）。

**Evidence** — `packages/session/session-projection-cache/src/index.ts:289-307`
```ts
  coldSnapshot(
    meta: SessionHeader,
    inheritedEventCount: SessionLogOffset,
    events: readonly SessionEvent[],
  ): ProjectionSnapshot {
    const identity = identityOf(meta, inheritedEventCount)
    const restored = this.ctx.sessionProjections.restore(
      this.recordFor(meta.id, identity)?.rows ?? {},
      events,
      SessionLogOffset(0),
      meta,
      inheritedEventCount,
    )
    // Refresh the row so the next cold read seeds from it; fail-soft and
    // fire-and-forget — a failed write-back only costs a longer tail replay.
    void this.put(meta.id, identity, restored.checkpoint).catch((error: unknown) => {
      this.ctx.logger.warn(`session projection cache: cold-read write-back for "${meta.id}" failed (cache stays stale): ${String(error)}`)
    })
    return restored.snapshot
  }
```

> 解读：projection cache 的正确性论证不是“cache 永远正确”，而是“cache 只能错在 stale 方向”。`seq` 明确记录 staleness，`ver` 在语义变更时丢弃旧值，identity 防止跨 lifecycle seed，write 前 flush 防止 phantom value。即使 cache 完全丢失，cold read 也可以从完整日志 refold；只是更慢。

## 8. 冷读与查询

### 8.1 一次性冷读

`readColdSessionLog` 是 session-query 的底层冷读：
1. `persistence.open(id, 'read')`；
2. `handle.read(0)` 读取完整 contiguous log；
3. `handle.close()`；
4. 返回 `{ header, inheritedEventCount, persistedEventCount, events, eventState }`；
5. `events` 末尾追加 `interruptedTurnClosers(events)`，只在内存补 balanced transcript。

**Evidence** — `packages/session-query/session-query/src/cold-read.ts:40-59`
```ts
  const handle = await persistence.open(sessionId, 'read', options)
  let read: SessionHandleReadResult
  try {
    read = await handle.read(0, undefined, options)
  } catch (error: unknown) {
    try {
      await handle.close()
    } catch (_closeAfterReadFailed) {
      // The read failure is the actionable cause; a close failure on the same broken handle adds nothing.
    }
    throw error
  }
  await handle.close()
  const { events } = read
  return {
    eventState: read.eventState,
    header: handle.header,
    inheritedEventCount: handle.inheritedEventCount,
    persistedEventCount: SessionLogOffset(events.length),
    events: [...events, ...interruptedTurnClosers(events)],
  }
```

### 8.2 live-preferred observation 与 revision cache

`SessionObservationReader.read` 的优先级：
1. `ctx.sessions.get(id)` 有 live Session：直接返回 live observation；
2. 否则 `persistence.stat(id)` 取 revision；
3. stat 期间 Session 被 attach：切回 live；
4. 按 `{ persistence.identity, sessionId, revision }` 查 cold cache：
   - 命中：复用已打开的 `ReadonlySessionData`，不再读日志；
   - 未命中：`loadSource` 打开 read data、验证完整日志、缓存；
5. 计算 projections（可选），返回一个带 lease 的 prepared observation。

cache 只保留最近 `preparedSessionCacheSize` 个 unpinned entry；有 active lease 的 entry 不会被 evict。

**Evidence** — `packages/session-query/session-query/src/observation.ts:79-88`
```ts
/**
 * Builds point observations without a corpus listing preflight.
 *
 * Cold reads are cached per session id, keyed by the persistence instance and
 * the `stat` revision observed before the log read: an unchanged revision
 * reuses the opened data without re-reading the log. The cache is bounded
 * (least-recently-used unpinned entries are evicted past the capacity), and
 * entries pinned by active leases survive eviction and replacement — a lease's
 * cut stays valid for the lease lifetime even after a newer revision lands.
 */
```

**Evidence** — `packages/session-query/session-query/src/observation.ts:108-127`
```ts
  async read(
    sessionId: SessionId,
    options: SessionObservationOptions = {},
  ): Promise<SessionObservation> {
    const { signal, projectionMode = 'all' } = options
    for (;;) {
      throwIfObservationAborted(signal)
      const live = this.ctx.sessions.get(sessionId)
      if (live !== undefined) return this.live(live, projectionMode)
      const persistence = this.ctx.get('sessionPersistence')
      if (persistence === undefined) throw notFound(sessionId)

      const snapshot = await this.statSource(persistence, sessionId, signal)
      const attachedDuringStat = this.ctx.sessions.get(sessionId)
      if (attachedDuringStat !== undefined) {
        return this.live(attachedDuringStat, projectionMode)
      }
      let entry = this.cachedEntry(persistence.identity, sessionId, snapshot.revision)
      if (entry === undefined) {
        let data: ReadonlySessionData
        try {
          data = await this.loadSource(sessionId, signal)
        } catch (error: unknown) {
```

### 8.3 exact read / surface read / trace

`SessionQueryEngine` 提供：
- `readSession`：读取完整 logical log，`validateSessionLog` 后返回 cloned header + events；
- `readSurface`：返回当前 surface 的事件（不是 raw log），用于 UI 的模型上下文视图；
- `readEvent`：目标 event + 前后窗口；
- `traceSession`：基于 `parentSession`/lineage 的祖先/后代；
- `traceEvent`：replacement chain + source/derived 引用；
- `listEvents`/`filterEvents`、`searchSessions`/`searchEvents`（由 SQLite FTS5 实现）。

**Evidence** — `packages/session-query/session-query/src/index.ts:203-217`
```ts
  async readSession(sessionId: SessionId): Promise<SessionLogSnapshot> {
    const loaded = await this._corpus.load(sessionId)
    validateSessionLog(
      loaded.header,
      loaded.events,
      loaded.inheritedEventCount,
      undefined,
      currentSessionMessageProjections,
    )
    return {
      session: structuredClone(loaded.header),
      inheritedEventCount: loaded.inheritedEventCount,
      events: loaded.events.map(snapshotSessionEvent),
    }
  }
```

**Evidence** — `packages/session-query/session-query/src/index.ts:329-337`
```ts
  async readSurface(sessionId: SessionId): Promise<SessionSurfaceSnapshot> {
    const loaded = await this._corpus.load(sessionId)
    return {
      session: structuredClone(loaded.header),
      inheritedEventCount: loaded.inheritedEventCount,
      capturedThroughSeq: loaded.events.at(-1)?.seq ?? null,
      events: tracing.currentSurfaceEvents(sessionId, loaded.events),
    }
  }
```

### 8.4 query index 是 derived、disposable

`session-query-sqlite` 的 FTS5 索引是派生数据，不是 Session 存储：路径由 launcher 提供（`launcherSessionQueryPath`），默认可在 `:memory:`，`openAt: 'never'` 可完全禁用搜索而保留 exact reads。索引不参与 resume，也不影响 Session 的 authority。

**Evidence** — `packages/session-query/session-query-sqlite/src/index.ts:1-2`
```ts
/**
 * Concrete session-query service with SQLite FTS5 over the live-preferred corpus.
```

**Evidence** — `packages/session-query/session-query-sqlite/src/index.ts:68-75`
```ts
/** Boot-context slot for a launcher-owned absolute path to this process's derived query index. */
export const SESSION_QUERY_SQLITE_PATH_KEY = 'launcherSessionQueryPath'

declare module '@deepseek-ai/cordis' {
  interface Context {
    /** Launcher-owned absolute path to this process's disposable derived query index. */
    launcherSessionQueryPath?: string
  }
}
```

**Evidence** — `packages/session-query/session-query-sqlite/src/index.ts:91-106`
```ts
/** Combined session-query configuration backed by SQLite full-text search. */
export interface Config extends SessionQueryConfig {
  /**
   * Dedicated derived-index path; `:memory:` is supported for ephemeral
   * indexes. Missing directories and database files are created owner-only on
   * POSIX filesystems; existing modes are preserved.
   */
  path: string
  /**
   * Open the SQLite module and handle at service activation or the first
   * search, or `never` to disable full-text search: the inherited exact
   * reads, filters, and traces stay available, while `searchSessions` and
   * `searchEvents` fail with `SESSION_QUERY_SEARCH_DISABLED` and SQLite is
   * never imported or opened. Defaults to `startup`.
   */
  openAt?: OpenAt
```

## 9. durable vs process-local

### 9.1 耐久事实

| 事实 | 存放位置 | 证据 |
|---|---|---|
| `SessionHeader` | JSONL header line / SQLite `sessions.header` | `core/session/src/types.ts:97-110`；`jsonl/src/format.ts:84-95`；`sqlite/schema/v3.sql:41-47` |
| event log（seq/time/type/data/surfaceOp/sourceEventSeqs/ignorable） | JSONL event lines / SQLite `events` rows | `sqlite/schema/v3.sql:69-84`；`jsonl/src/format.ts:315-326` |
| `inheritedEventCount` | JSONL 由最后一个 tagged `session/end-seed` 表达；SQLite `sessions.inherited_count` | `jsonl/src/format.ts:81-83`；`sqlite/schema/v3.sql:41-47` |
| fork lineage | header `isSeeded`/`parentSession`/`origin`/`delegationDepth`/`agentPreset` | `core/session/src/types.ts:113-123` |
| projection cache rows | `session_projcache` domain（derived，可丢） | `session-projection-cache/src/spec.ts:29-34` |
| query index | launcher-owned SQLite FTS（derived，可丢） | `session-query-sqlite/src/index.ts:68-75` |
| SQLite routing record | `.segments/<hash>.json`（durable routing metadata） | `sqlite/src/persistence.ts:153-166` |

**Evidence** — `packages/session/session-persistence/src/index.ts:103-108`
```ts
export interface SessionStorageMetadata {
  /** Validated immutable Session header. */
  readonly meta: SessionHeader
  /** Number of leading events inherited from the Session's fork parent. */
  readonly inheritedEventCount: SessionLogOffset
}
```

### 9.2 进程本地状态

| 状态 | 为什么是 process-local | 证据 |
|---|---|---|
| live `Session` 对象、`derived` 消息缓存、`surfaceManager` | 从 durable log replay 得到，可重建 | `core/session-store/src/index.ts:208-220`；`558-579` |
| `firstLiveSeq` / `firstLifecycleSeq` | 显式标注“not persisted”；依赖构造时 seed 长度 | `core/session/src/session.ts:43-69` |
| `currentBatchPublication`、append publication hooks | 仅在不阻塞的同步发布期间存在 | `core/session/src/session.ts:119-120`；`store/src/index.ts:354-420` |
| JSONL `buffered`、`batchTimer`、`draining` | 写-behind buffer，close/flush 才 drain | `jsonl/src/storage.ts:90-95` |
| SQLite `LiveWriteBuffer`、dirty timer | 同上 | `sqlite/src/buffer.ts:15-28` |
| projection dirty map/timers | 写-behind checkpoint 的进程内 bookkeeping | `session-projection-cache/src/index.ts:89-95` |
| JSONL cold log memo / listed headers | per-instance read cache，revision-guarded | `jsonl/src/index.ts:358-365` |
| write lease | 进程/内核持有的锁；进程死亡自动释放 | `jsonl/src/lease.ts:1-13` |

**Evidence** — `packages/core/session-store/src/index.ts:208-220`
```ts
export class Session implements SessionInterface {
  /**
   * Surface-accepted references to the data's events, read by the surface and
   * the incremental folds. Transitional: it holds the same event objects as the
   * data's log, and every append pushes to both.
   */
  private log: SessionEvent[] = []
  /** The data this Session was constructed from; every append and event read goes through it. */
  private readonly data: SessionData
  private batchPublication: SessionEvent | undefined
  /** Single incremental owner of surface acceptance and projection state. */
  private readonly surfaceManager: SurfaceManager
```

**Evidence** — `packages/session/session-persistence-jsonl/src/storage.ts:90-95`
```ts
  /** Routed live events awaiting their batching deadline (persistence-owned copies). */
  private buffered: SessionEvent[] = []
  private batchTimer: ReturnType<typeof setTimeout> | undefined
  /** Set when a drain failed; the automatic timer stays quiet until the next drain. */
  private drainPaused = false
  private draining: Promise<void> | undefined
```

**Evidence** — `packages/session/session-projection-cache/src/index.ts:89-95`
```ts
/** Per-session write-behind bookkeeping (live sessions only; dropped at retire). */
interface DirtyState {
  /** Committed events since the last durable write. */
  pending: number
  /** Interval trigger armed at the first dirty event after a clean write. */
  timer: ReturnType<typeof setTimeout> | undefined
}
```

**Evidence** — `packages/session/session-persistence-sqlite/src/sqlite.ts:1044-1054`
```ts
  /** Hold both database-wide Session ownership and the root's artifact/creation guards. */
  private async acquireWriteLease(header: SessionHeader, created: boolean): Promise<{ release(): Promise<void> }> {
    await this.database()
    const database = await realpath(this.path)
    const directory = join(`${database}.session-locks`, createHash('sha256').update(header.id).digest('hex'))
    const shared = await SessionWriteLease.acquire(directory, header.id)
    let artifact: { release(): Promise<void> }
    try {
      artifact = created
        ? await this.acquireCreationLease(header)
        : await SessionWriteLease.acquire(sessionDir(this.legacyRoot, header.cwd, header.id), header.id)
    } catch (error: unknown) {
```

### 9.3 crash / restart 行为矩阵

| 场景 | 结果 | 证据 |
|---|---|---|
| append 已返回，但未 flush，进程崩溃 | 内存提交丢失；持久化 buffer 中未 drain 的事件也丢失；重启只看到最后一个 durable prefix | `session-persistence/src/handle.ts:85-97`；`jsonl/src/storage.ts:278-284` |
| flush 已返回 | 该 batch 及之前所有 acknowledged append 耐久；重启可读 | `session-persistence/src/handle.ts:99-109` |
| JSONL 物理尾 torn / 半行 | reader 只返回 committed prefix；writer 在第一次新 append 前 truncate 到 committed offset，并重写完整 recovered frame | `jsonl/src/format.ts:467-477`；`jsonl/src/storage.ts:322-346`；`jsonl/src/index.ts:1589-1599` |
| JSONL 已 create 但从未 materialize | 没有文件；重启后该 Session “从未存在” | `jsonl/src/index.ts:341-346` |
| SQLite 事务执行中崩溃 | 未 commit 的 group 由 SQLite 回滚；已 commit 的 batch 原子可见；应用层不会读到半条 event | `sqlite/src/sqlite.ts:1240-1259`；`schema/v3.sql:88-98` |
| SQLite commit 成功、routing publication 失败 | 历史已 committed，但 routing 未发布；报 `SESSION_STORAGE_PUBLICATION`，要求 close/reopen | `sqlite/src/persistence.ts:153-166`；`sqlite/src/sqlite.ts:1035-1042` |
| 崩溃留下 open turn | write open 追加 synthetic closers 并先持久化；cold read 只在内存补 closers | `session-data-persisted/src/index.ts:54-68`；`77-90` |
| projection cache 落后 / 丢失 | cold read 从完整日志 refold；cache 只是多 replay 一段，不会给出错值 | `session-projection-cache/src/index.ts:258-307` |
| query index 落后 / 丢失 | exact reads 不依赖索引；索引可禁用 | `session-query-sqlite/src/index.ts:68-75`；`93-105` |

**Evidence** — `packages/session/session-persistence-jsonl/src/storage.ts:278-284`
```ts
  enqueueLive(event: SessionEvent, reportBackgroundFailure: (error: unknown) => void): void {
    this.buffered.push(structuredClone(event))
    if (this.batchTimer !== undefined || this.drainPaused) return
    this.batchTimer = setTimeout(() => {
      this.batchTimer = undefined
      this.drainLive().catch(reportBackgroundFailure)
    }, LIVE_WRITE_BATCH_MAX_DELAY_MS)
  }
```

> 解读：DSH 的崩溃模型是“**最后一个 durable prefix + 可重建的派生视图**”，不是“每次 append 都自动 durable”。这换取 hot path 不等待 I/O；代价是调用方必须理解 flush 边界。checkpoint policy 把 flush 放在模型请求与工具副作用之前，因此最坏情况是丢掉当前尚未请求模型的尾部工作，而不会在工具已经产生副作用后丢失其记录。

## 10. 为什么这是单一事实源，以及它启用了什么

### 10.1 所有派生层都可重建

- **surface**：从 raw log 的 `surfaceOp` replay；
- **messages**：从 surface nodes + `deriveEventMessage`；
- **request header**：从最后一个 `request/header` snapshot；
- **projection**：从 checkpoint + 日志 tail，或从完整日志 refold；
- **query index**：从日志重建 FTS。

因此“source of truth”不是某个进程内的对象，也不是某个 cache 文件，而是**按 seq 连续、不可改写的事件日志 + 它的 header/inherited cut 元数据**。JSONL 和 SQLite 只是这份逻辑日志的两种物理表示。

**Evidence** — `packages/session/session-projection-cache/src/index.ts:1-15`
```ts
/**
 * Persisted projection cache (`ctx.sessionProjectionCache`): durable
 * checkpoints of every projection unit's state, one record per session on
 * the `session_projcache` domain (`per-record` layout — the shipped json
 * backend stores one document per session under its root). Reads and writes
 * share ONE coherent state: the domain's in-memory tables serve every read
 * synchronously, and each write lands on the domain's write chain (durability
 * first, then memory), so a read can never observe a disk write the memory
 * has not applied, or a memory value the disk does not hold. The cache is a
 * fold shortcut, never an authority: a row
 * is possibly stale (its `seq` says how stale) but never wrong, so every
 * write path is fail-soft (a lost write costs a longer tail replay on the
 * next cold read) and a `ver` mismatch discards the row instead of migrating
 * it. Design authority: the session-projection RFC
 * (.agents/notes/proposed/architecture/2026-07-27-session-projection-and-command-log.md).
 * @module @deepseek-ai/dsh-session-projection-cache
 */
```

### 10.2 启用的能力

| 能力 | 依赖的事实 | 机制 |
|---|---|---|
| resume | durable log + header + inherited cut | `openWrite` 读完整日志、补 closers、校验后构造 Session |
| fork | 精确前缀 + inherited cut | `buildForkSeed` / `buildForkCreation`；SQLite 共享 Segment，JSONL 复制 child log |
| projection | raw log + `surfaceOp` + plugin pure fold | `SessionProjectionRegistry` eager drive；cache checkpoint 只是 shortcut |
| cold read | 完整 durable log | `readColdSessionLog` + `ReadonlySessionData` + in-memory closers |
| audit | raw log 保留全部事件 | `assistant/attempt`、shadowed replacement、完整 stream |
| search | 日志派生文档 | `session-query-sqlite` FTS5 索引，可丢弃/重建 |
| 多进程安全 | 单写者 lease + 连续 seq | JSONL kernel lock；SQLite DB/artifact lock + append-only schema |

## 11. 设计取舍与边界

1. **append 不等待 I/O**：这是 hot path 的性能前提，也是为什么必须存在 checkpoint policy。代价是“append 返回”不等于“崩溃后仍在”。
2. **后端可以比契约更强**：JSONL 每批 fsync、SQLite FULL synchronous + group commit，实际上 append 返回通常已经 durable；但契约只承诺 flush，调用方不应依赖实现强度。
3. **cache 可以 stale，不可以 wrong**：`seq`、`ver`、identity、write-before-cache 四个机制共同保证这个方向。
4. **read 与 write 分离**：read handle 不取得 ownership，不写回；cold read 的 closers 只存在内存。这样查询不会改变历史。
5. **fail-closed 优先于兼容**：未知 required event、未来 format version、损坏的 stored log 都拒绝解释，而不是猜。`ignorable` 是唯一的“可安全跳过”通道。

## Files read

- `packages/core/session/src/types.ts`
- `packages/core/session/src/session.ts`
- `packages/core/session/src/store.ts`
- `packages/core/session/src/surface.ts`
- `packages/core/session/src/fork.ts`
- `packages/core/session/src/repair.ts`
- `packages/core/session/src/validation.ts`
- `packages/core/session/src/seq-ranges.ts`
- `packages/core/session/src/known-event-types.ts`
- `packages/core/session/README.md`（仅用于 orientation）
- `packages/core/session-store/src/index.ts`
- `packages/core/session-store/src/surface.ts`
- `packages/core/session-store/src/validation.ts`
- `packages/core/session-data/src/data.ts`
- `packages/session/session-data-persisted/src/index.ts`
- `packages/session/session-data-persisted/src/data.ts`
- `packages/session/session-persistence/src/index.ts`
- `packages/session/session-persistence/src/handle.ts`
- `packages/session/session-persistence/src/storage-contract.ts`
- `packages/session/session-persistence/src/errors.ts`
- `packages/session/session-persistence/src/revision.ts`
- `packages/session/session-persistence-jsonl/src/index.ts`
- `packages/session/session-persistence-jsonl/src/storage.ts`
- `packages/session/session-persistence-jsonl/src/format.ts`
- `packages/session/session-persistence-jsonl/src/lease.ts`
- `packages/session/session-persistence-sqlite/src/sqlite.ts`
- `packages/session/session-persistence-sqlite/src/persistence.ts`
- `packages/session/session-persistence-sqlite/src/buffer.ts`
- `packages/session/session-persistence-sqlite/src/cold.ts`
- `packages/session/session-persistence-sqlite/src/schema.ts`
- `packages/session/session-persistence-sqlite/resources/sql/schema/v3.sql`
- `packages/session/session-checkpoint-policy/src/index.ts`
- `packages/session/session-projection/src/index.ts`
- `packages/session/session-projection/src/types.ts`
- `packages/session/session-projection-cache/src/index.ts`
- `packages/session/session-projection-cache/src/spec.ts`
- `packages/session-query/session-query/src/cold-read.ts`
- `packages/session-query/session-query/src/observation.ts`
- `packages/session-query/session-query/src/index.ts`
- `packages/session-query/session-query/src/types.ts`
- `packages/session-query/session-query-sqlite/src/index.ts`
