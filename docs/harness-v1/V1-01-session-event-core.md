# V1-01：Session / event 内核

> 父计划：`docs/开发404.md`  
> 状态：实现完成，验收通过  
> 日期：2026-12-11

## 1. 目标

建立一个可持久化、可回放、可修复的 append-only session 事件内核，作为后续 LLM、工具、AgentLoop、projection、API 的事实来源。

V1-01 只做：

- typed event envelope；
- Session append / surface / derive messages；
- JSONL persistence、flush、torn-tail 截断；
- crash 后 open-turn repair；
- projection 契约：transcript、activeTurn、latestTurn、pendingAsk、sessionList；
- `SessionPersistence`、`SessionLease` 接口位置。

不做：

- LLM 调用；
- 工具注册/执行；
- AgentLoop；
- API / SSE / 前端；
- legacy 数据完整导入（V1-10）；
- compaction 引擎（V1-05；本阶段只提供 surface replace 原语）。

## 2. Wiki 主张

本轮先读 wiki，再核对源码。

| wiki 页面 | 主张 | 核对结果 |
|---|---|---|
| `03-session.md` | Session 是 append-only 事件日志；`seq` 连续；`time` 在 append 时写入；消息历史由 surface 派生 | 与源码一致 |
| `03-session.md` | 未知且非 `ignorable` 的事件必须 fail-closed | 与源码一致；旧实现缺失 |
| `03-session.md` | 崩溃留下的 open turn 由确定性 synthetic closers 修复 | 与源码一致；旧实现过粗 |
| `03-session.md` | `assistant/attempt` 保存未产生 surface message 的尝试 | 与源码一致 |
| `04-persistence.md` | `append` 是 best-effort，`flush` 是 durability barrier | 与源码一致 |
| `04-persistence.md` | JSONL 读只接受合法连续前缀；torn tail 不返回给读者 | 与源码一致 |
| `04-persistence.md` | SessionPersistence/SessionHandle/SessionLease 分层 | 与源码一致 |
| `16-target-architecture.md` | transcript/active/latest/pendingAsk/sessionList 是 projection | 与源码方向一致 |
| `17-migration-saas.md` | Phase 1 退出标准包含导入 parity、crash repair、旧 session 不改文件 | 属于后续 V1-10 的完整导入；V1-01 只冻结内核契约 |

**结论**：本轮核对没有发现 wiki 03/04 与 DSH 源码冲突。wiki 已经覆盖了 **人类 transcript 用 append-origin surface**、**repair 区分 TOOL_NOT_STARTED / TOOL_OUTCOME_UNKNOWN**、**未知事件 fail-closed**、**lease 的写所有权**。上一轮的问题不是 wiki 写错，而是旧实现偏离了 wiki/source，却被当成了 Phase 1 完成。V1-01 按已核对的事实重新实现。

## 3. DSH 源码证据

### 3.1 Session 是 append-only，seq 是日志长度

**Evidence** `packages/core/session/src/session.ts:116-131`

```ts
/** The next event's sequence number — always the log length (the `seq = log.length` contiguity contract). */
readonly seq: SessionLogOffset

append(inputs: readonly SessionEventInput[]): readonly SessionEvent[]
append<T extends SessionEventType>(type, data, ...opts): SessionEvent<T>
```

**Evidence** `packages/core/session/src/types.ts:490-508`

```ts
export type SessionEvent<T extends SessionEventType = SessionEventType> = {
  [K in SessionEventType]: {
    type: K
    seq: SessionSeq
    time: number
    data: SessionEventMap[K]
    ignorable?: true
  }
}[SessionEventType]
```

### 3.2 事件词汇表和 surface

**Evidence** `packages/core/session/src/types.ts:274-420`

```ts
export interface SessionEventMap {
  'turn/start': { turn: number }
  'turn/end': { turn: number; reason: TurnEndReason }
  'step/start': { turn: number; step: number }
  'step/end': { turn: number; step: number }
  'user/message': UserMessage
  'assistant/message': { turn; step; message; stream; usage?; interrupted? }
  'assistant/attempt': { turn; step; stream }
  'tool/call': { turn; step; callId; name; arguments }
  'tool/result': { turn; step; message; error?; meta? }
  'request/header': { header; reason; startsSeries? }
  'request/context': RequestContext
  'session/end-seed': { inherited?: true }
}
```

**Evidence** `packages/core/session/src/types.ts:422-436`

```ts
export type SessionEventType = keyof SessionEventMap
export type SurfaceEventType =
  | 'system/message'
  | 'developer/message'
  | 'user/message'
  | 'assistant/message'
  | 'tool/result'
```

**Evidence** `packages/core/session/src/surface.ts:78-93`

```ts
/**
 * Narrow an event to an append-origin surface event: one that entered the
 * surface at its own log position and was never itself a replacement copy.
 *
 * The model-visible surface deliberately shadows replaced ranges, so it is the
 * wrong source for a human transcript — a landed replacement would erase
 * conversation the user already saw. Append-origin events are that transcript's
 * durable source material; replacement copies stay model-only.
 */
export function isAppendSurfaceEvent(event): event is ... {
  return isSurfaceEvent(event) && event.surfaceOp === 'append'
}
```

**判断**：V1-01 必须同时提供两个读面：

- `Session.derive_messages()`：模型可见历史，`replace` 后移除被 shadow 的节点；
- `TranscriptProjection`：人类 transcript，只取 append-origin surface 事件，compaction replacement 不抹掉用户已经看过的对话。

这是旧实现没有明确分开的地方。

### 3.3 未知事件 fail-closed

**Evidence** `packages/core/session/src/known-event-types.ts:8-20`

```ts
/**
 * Every `SessionEventMap` member declared in this repository — the event
 * vocabulary this build understands. The persistence read path refuses to
 * interpret a log containing a type outside this set unless the event
 * carries the envelope's `ignorable` marker ...
 */
```

**判断**：V1-01 的 JSONL 读取必须拒绝未知且非 `ignorable` 的事件，不能静默跳过。

### 3.4 crash repair 是确定性的

**Evidence** `packages/core/session/src/repair.ts:44-98`

```ts
export function openTurnClosers(events, cause): SessionEvent[] {
  let openTurn = null
  let openStep = null
  const recovery = new ToolCallRecovery(cause)
  for (const event of events) { ... }
  const last = events.at(-1)
  if (openTurn === null || last === undefined) return []
  const closers = recovery.results()
  let seq = last.seq + closers.length + 1
  const time = last.time
  if (openStep !== null) closers.push({ type: 'step/end', ... })
  closers.push({ type: 'turn/end', ... reason: { kind: cause.kind } })
  return closers
}
```

**Evidence** `packages/core/session/src/repair.ts:14-18, 105-198`

```ts
export const TOOL_NOT_STARTED = 'TOOL_NOT_STARTED'
export const TOOL_OUTCOME_UNKNOWN = 'TOOL_OUTCOME_UNKNOWN'

class ToolCallRecovery {
  observe(event: SessionEvent): void { ... }
  results(): SessionEvent<'tool/result'>[] { ... }
}
```

**判断**：

- 未发出 `tool/call` 的 assistant tool-call → `TOOL_NOT_STARTED`；
- 已发出 `tool/call` 但没有 result → `TOOL_OUTCOME_UNKNOWN`；
- synthetic closer 复用最后一条真实事件的时间，不发明未来时间；
- open step 先补 `step/end`，再补 `turn/end {kind: interrupted}`；
- 已平衡日志返回空。

### 3.5 持久化分层

**Evidence** `packages/session/session-persistence/src/index.ts:140-158`

```ts
/**
 * Storage semantics shared by every backend: events are contiguous from seq 0
 * and never rewritten; a torn physical tail is never returned to a reader and
 * is truncated by the write path before its first append; reads validate
 * current-format records only and refuse unknown vocabulary fail-closed.
 * `append` persists best-effort; `flush` — per handle or service-wide — is
 * the durability barrier.
 */
```

**Evidence** `packages/session/session-persistence/src/handle.ts:45-58`

```ts
/**
 * One open channel onto a stored session. A handle is single-owner state, not
 * a shared service: `read` never backtracks below what this handle already
 * observed, a `write` handle reads its own successful appends, and `close()`
 * is the one teardown.
 */
```

**Evidence** `packages/session/session-persistence-jsonl/src/lease.ts:1-19`

```ts
/**
 * Cross-process write-ownership lock for one session's artifact directory,
 * held for the whole life of a write handle. ... Contention maps to
 * `SessionAlreadyOwnedError`; the kernel releases the lock ...
 */
```

**判断**：

- V1-01 定义 `SessionPersistence`、`SessionHandle`、`SessionLease` seam；
- JSONL 后端实现 `create/open/read/append/flush/close/stat/list`；
- V1-01 先实现单进程 lease；跨进程内核锁留给后续 SaaS seam；
- 写打开负责 torn-tail 截断和 repair；只读打开不写文件。

### 3.6 projection 是纯 fold

**Evidence** `packages/session/session-projection/src/index.ts:84-134`

```ts
export interface ProjectionDefinition<K extends string, S> {
  readonly key: K
  readonly stateSchema: ZodType<S>
  init(header: SessionHeader, inheritedEventCount: SessionLogOffset): NoInfer<S>
  apply(state: NoInfer<S>, event: SessionEvent): NoInfer<S>
  wire?: { viewSchema; view(state); summary? }
  readonly stateVersion: number
}
```

**判断**：V1-01 的 projection registry 是同步纯 fold；不做 cache；`init` 接收 header 和 inherited count；`apply` 未命中事件返回原 state 引用；`view` 输出稳定 JSON。

## 4. 与旧实现/项目适配的差异

1. **人类 transcript vs model history**
   - DSH 源码明确：human transcript 用 append-origin surface；model surface 的 replacement 不能抹掉用户已看到的对话。
   - wiki 03 已记录这一点。旧实现只有一个 transcript，容易把 compaction 后的模型视图当成 UI 历史。V1-01 分开。

2. **未知事件**
   - DSH 对未知且非 `ignorable` 的事件 fail-closed。
   - 旧实现只校验 surface 类型，未知事件可进入日志。V1-01 修正。

3. **repair**
   - DSH 区分 `TOOL_NOT_STARTED` / `TOOL_OUTCOME_UNKNOWN`，并复用最后一条事件时间。
   - 旧实现只有 `TOOL_OUTCOME_UNKNOWN`，且 closure 结构过粗。V1-01 修正。

4. **持久化分层**
   - DSH 是 `SessionPersistence` + `SessionHandle` + `SessionLease`。
   - 旧实现把 JSONL store、session、repair 混在一起。V1-01 分层。

5. **turn identity**
   - DSH 的 turn 身份是数字 `turn`，不是 `turn_id`。
   - 本项目保留可选 `turn_id` 作为传输/幂等扩展，但 core 以 `turn` 为准；投影同时输出两者（有则输出）。

6. **format version**
   - DSH 当前 `SESSION_FORMAT_VERSION = 4`。
   - 我们的 Python harness 是新格式，V1-01 从 `1` 开始；不假装兼容 DSH 物理格式。

7. **message 结构**
   - DSH 用 LLM message/content block。
   - V1-01 采用 JSON message + content blocks；`user/message` 直接是 message，`assistant/message` / `system/message` / `developer/message` 包在 `message` 字段里，`tool/result` 包在 `message` 字段里，与 DSH 方向一致。

## 5. 设计契约

### 5.1 包结构

```text
src/bookfriend/harness/
  session/
    types.py        # header, event, surface op, errors, known types
    events.py       # JSON value, event validation, message derivation
    surface.py      # surface node fold, append-origin
    session.py      # Session append/flush/derive/compact
    repair.py       # openTurnClosers, ToolCallRecovery
    persistence.py  # SessionPersistence / SessionHandle / SessionLease protocols
    jsonl.py        # JSONL backend + in-process lease
  projection/
    registry.py     # ProjectionDefinition / ProjectionRegistry
    definitions.py  # transcript / active / latest / pendingAsk / sessionList
```

### 5.2 SessionHeader

字段：

```text
version, id, createdAt, cwd?, parentSession?, isSeeded,
origin?, delegationDepth?, agentPreset?, metadata
```

`metadata` 是通用非重放元数据，用来放 `book_id`、`title` 等 domain 信息；core 不认识小说。

### 5.3 Event envelope

```json
{
  "seq": 0,
  "time": 1760000000000,
  "type": "user/message",
  "data": { "role": "user", "content": [{"type": "text", "text": "..."}] },
  "surfaceOp": "append"
}
```

- `surfaceOp`：字符串 `"append"` 或 `{op:"replace", startSeq, endSeq}`；
- `replace` 的 `startSeq/endSeq` 必须是当前 surface 上的节点，且 top-level `sourceEventSeqs` 必须包含所有被 shadow 的节点；
- `assistant/message` 不允许 `sourceEventSeqs`（它自带 provider stream）；
- `ignorable`: 未知事件只有显式 `true` 才允许跳过；
- `data` 必须 lossless JSON；
- `seq` 连续；`time` 为 epoch ms。

已知事件：

```text
turn/start, turn/end, step/start, step/end,
user/message, developer/message, system/message,
assistant/message, assistant/attempt,
tool/call, tool/result,
request/header, request/context, session/end-seed,
ask/request, ask/resolved
```

`ask/request` / `ask/resolved` 是项目扩展，用于 pendingAsk projection；不是 DSH core。

### 5.4 JSONL 格式

```text
line 0: {"type":"session/header","header":{...},"inheritedEventCount":0}
line 1: event
...
```

- 只接受当前 `version`；
- 未知且非 `ignorable` 事件拒绝读取；
- 中间损坏 fail-closed；最后一行 torn tail 在写打开时截断；
- 只读打开不修改文件；
- `flush` 做 fsync；
- `append` 写文件 buffer，成功后才更新内存日志，避免内存与磁盘分叉。

### 5.5 Surface

- surface event 必须带 `surfaceOp`；
- `append` 把节点加入尾部；
- `replace` 要求 `startSeq/endSeq` 是当前 surface 节点、`sourceEventSeqs` 非空且包含整个被遮蔽区间，移除后加入 replacement；
- `Session.derive_messages()` 使用 model surface；
- `TranscriptProjection` 使用 append-origin surface。

### 5.6 Repair

- 写打开时扫描日志；
- 未闭合 tool-call 补 `tool/result`；
- 未闭合 step 补 `step/end`；
- 未闭合 turn 补 `turn/end {kind:"interrupted"}`；
- synthetic 事件 seq 连续、time 复用最后真实事件；
- repair 后 flush；
- 只读打开不写文件，但按 DSH cold read 语义在内存补 closers；`persisted_event_count` 记录真实存储长度。

### 5.7 Persistence / Lease

- `SessionPersistence` protocol：`create/open/stat/list`；
- `SessionHandle` protocol：`read/append/flush/close`；
- `SessionLease` protocol：`release`；
- V1-01 JSONL 后端实现单进程 lease；
- 跨进程 lease 明确后置，不伪装成已实现。

### 5.8 Projections

- `transcript`：append-origin surface 事件，带 `{seq,type,message}`；
- `activeTurn`：当前 turn；`turn/end` 后 `None`；
- `latestTurn`：最后一轮，保留 status/text/reasoning/started_at/last_event_seq；
- `pendingAsk`：`ask/request` 设置，`ask/resolved` / 新 `turn/start` / `user/message` 清除；
- `sessionList`：title、message_count、active_turn、status、updated_at。

## 6. 验收标准

V1-01 完成必须全部满足：

1. **事件与 surface**
   - seq 连续、time 单调可用、JSON 非无损输入被拒绝；
   - surface append / replace 正确；
   - model history 与 append-origin transcript 分离；
   - 未知非 `ignorable` 事件 fail-closed。

2. **JSONL**
   - create / append / flush / reopen；
   - 空 session header 可落盘；
   - torn tail 只读返回合法前缀；写打开截断并重写；
   - 中间损坏 fail-closed；
   - 版本不匹配 fail-closed；
   - 只读打开不修改文件。

3. **Repair**
   - 未完成 assistant tool-call → `TOOL_NOT_STARTED` 或 `TOOL_OUTCOME_UNKNOWN`；
   - open step 补 `step/end`；
   - open turn 补 `turn/end interrupted`；
   - synthetic 事件 time 复用最后真实事件；
   - 已平衡日志不变；
   - repair 后重新打开仍然平衡。

4. **Persistence / Lease**
   - 同一个 session 不能同时有两个写 handle；
   - 读 handle 不获取写 lease；
   - close 幂等并释放 lease；
   - 只读 handle 拒绝 append；
   - append 后 flush 再 reopen 能看到事件。

5. **Projections**
   - transcript 只含 append-origin；
   - activeTurn 在 turn/end 后为 None；
   - latestTurn 保留 interrupted/partial；
   - pendingAsk 设置/清除；
   - sessionList 计数、active_turn、status 正确；
   - projection 纯 fold，重复 snapshot 结果一致。

6. **边界**
   - core 不 import `bookfriend` 旧模块或 novel 类型；
   - 没有任何临时 dict+thread 冒充持久化；
   - 本轮不调用 LLM、不注册工具、不做 API/前端。

## 7. 测试计划

新增：

```text
tests/test_harness_v1_01_events.py
tests/test_harness_v1_01_jsonl.py
tests/test_harness_v1_01_repair.py
tests/test_harness_v1_01_projections.py
```

覆盖：

- event validation / JSON lossless / unknown fail-closed；
- surface append/replace；
- model history vs transcript；
- JSONL create/append/flush/reopen/torn/version/corruption；
- readonly no-write + 内存 closers；
- repair 两种 tool-call 状态；
- lease contention/release；
- all projections；
- replay determinism。

真实数据：V1-01 不导入旧 session；用合成事件覆盖所有边界。真实旧数据 parity 在 V1-10。

## 8. 风险与回滚

- **风险**：message schema 现在冻结，后续 LLM adapter 可能需要扩展。  
  处理：message content 用 block 列表，保留扩展空间；V1-02 只适配，不推翻。
- **风险**：单进程 lease 不是跨进程锁。  
  处理：接口明确，V1-01 文档和代码注释写清楚；SaaS 阶段替换。
- **风险**：repair 的 synthetic 事件进入 transcript。  
  处理：这是 DSH 语义；测试覆盖，前端后续按 projection 展示。
- **回滚**：V1-01 是独立包，不接 server；删除 `harness/` 与测试即可回滚，不影响旧应用。

## 9. Wiki 反哺结果

1. **03-session / 04-persistence / 16-target-architecture 核对**
   - append-origin transcript、repair 两种错误码、`ignorable` fail-closed、JSONL write/read open、lease 分层，wiki 都已经有对应事实和证据。
   - 本轮没有发现需要纠正的 DSH 事实；上一轮的问题是旧实现没有按 wiki/source 落地，而不是 wiki 写错。

2. **17-migration-saas 增加 V1-01 实施注记**
   - 说明 V1-01 拆成 session/event 内核，旧数据 parity 放到 V1-10；
   - 说明 transcript / model history 的分离；
   - 说明单进程 lease 与跨进程 lease 的边界。

3. 证据审计：
   - `python docs/dsh-wiki/tools/verify_evidence.py` 必须 0/0/0/0。

4. `docs/开发404.md` 状态表：
   - V1-01 完成，V1-02 未开始。

## 10. 完成定义

V1-01 只有同时满足以下条件才算完成：

- 代码、测试、文档全部落盘；
- 全量后端测试通过；
- ruff 通过；
- 真实 JSONL 文件可创建、追加、flush、重开；
- crash repair 可复现；
- projection snapshot 可复现；
- wiki 反哺完成；
- 没有进入 V1-02。

## 11. 实现结果（2026-12-11）

新增：

```text
src/bookfriend/harness/
  __init__.py
  session/
    __init__.py
    types.py
    events.py
    surface.py
    session.py
    repair.py
    persistence.py
    jsonl.py
  projection/
    __init__.py
    registry.py
    definitions.py
```

测试：

```text
tests/test_harness_v1_01_events.py
tests/test_harness_v1_01_jsonl.py
tests/test_harness_v1_01_repair.py
tests/test_harness_v1_01_projections.py
```

结果：

- V1-01 子集：32 passed；
- 全量后端：401 passed；
- ruff clean；
- 服务、API、前端未改动；
- 单进程 lease 是明确的 V1 本地实现，跨进程 lease 后置；
- legacy 数据 parity 未做，按计划放在 V1-10。

## 12. 审查记录

初始提交 `6a11177` 审查后修复于 `f2c4f9f`：

1. 只读 cold read 改为内存补 closers，并增加 `persisted_event_count`；
2. `surfaceOp` 对齐 DSH：append 字符串、replace start/end、sourceEventSeqs 顶层；
3. `append_committed` 先做 surface probe，再写 sink/内存；
4. event data / header metadata 深层冻结，拒绝非 JSON 值；
5. sourceEventSeqs 在构造、批量 append、committed append 中统一校验；
6. handle 关闭后拒绝读，负 offset/length 拒绝。

审查后的测试与检查：V1-01 32 passed，全量后端 401 passed，ruff clean，wiki 证据审计 0/0/0/0。
