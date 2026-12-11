# V1-06 Projections + API + WebSocket mux

> 状态：S2 设计（2026-12-11）。事实来源：`docs/dsh-wiki/11-api-client.md`、`03-session.md`、`16-target-architecture.md` 与 DSH pin。传输裁决 D-04 已选定单 WebSocket mux，本阶段不再讨论 SSE。

## 1. 范围与退出标准

交付：
1. `HarnessSessionService`：会话注册、五类投影的 snapshot/patch、`read_page` repair、jobs/activations 扩展点声明（对象归 V1-08/09）。
2. 机器可读契约 fixture `V1-06-contract.json`：会话 snapshot、patch、mux frame、错误 frame、五类投影 `stateVersion/viewSchema`。
3. `api/protocol.py`：`open/item/end/cancel/accept/error` frame 校验与编解码。
4. `api/mux.py`：连接 generation、stream 打开/取消、principal/resource 决策 seam、baseline + patch 派发。
5. `api/stream.py`：客户端状态机——baseline 在 `accept` 前保留旧值、seq 缺口必须 repair、higher-seq-wins、generation 变更作废旧代次。
6. `api/fastapi.py`：`/api/remote.mux` WebSocket 与 `/api/harness/sessions/{id}` unary snapshot 适配器（生产 cutover 仍归 V1-10b）。
7. C07 conformance seed 与反例：generation 混用、缺 seq 静默跳过、未 accept 就替换、旧 seq 覆盖新值。

非目标：前端 runtime（V1-07）、jobs/activations 实体（V1-08/09）、旧 server 改造（V1-10b）。

退出标准：刷新/断线/重连/取消/重试不丢状态；API payload 全部来自投影而非手工拼接；前端只读投影；mux 四语义各有反例测试；契约 fixture 可机器比对。

## 2. 证据摘要

- 单 mux 路径 `/api/remote.mux`、`open/item/end/cancel` 词汇（`stream-protocol.ts:7-17/235-258`）。
- 投影只在 Host 计算，客户端 store 以 seq 做 higher-seq-wins（`projection-store.ts:59-70/153-166`）。
- 断线以 connection generation 为单位；新 generation 到达先清空 store（`manager.ts:739-753`、`transport.ts:241-249`、`index.ts:137-149`）。
- journal stream 缺口用 repair page；snapshot stream 在 accept 前保留旧值（`journal-stream.ts:313-330`、`snapshot-stream.ts:67-84`）。
- `follow` = snapshot + events；`control` = baseline + delta（`types.ts:488-500/524-527/594-605`）。
- 单 writer 与 owner principal（`session-persistence/src/index.ts:182-197`、`typert/protocol/src/types.ts:450-461`）。

## 3. 模块布局

```text
src/bookfriend/harness/api/
  __init__.py
  contract.py     # 契约 dataclass + fixture 构建/比对
  protocol.py     # frame schema / encode / decode / error
  controller.py   # HarnessSessionService + ProjectionPatch
  stream.py       # ProjectionStream client state machine
  mux.py          # MuxConnection（server）与 StreamHandle
  fastapi.py      # WebSocket/unary 适配器
docs/harness-v1/V1-06-contract.json
```

依赖：`api → projection/session/v1-05 meter`；不 import 旧 `server.py`。

## 4. 契约

### 4.1 Snapshot

```json
{"contractVersion":1,"sessionId":"s1","seq":12,"header":{...},
 "projections":{"transcript":{"key":"transcript","stateVersion":2,"viewSchema":"transcript.v2","value":[...]},
   "sessionList":{...},"activeTurn":{...},"latestTurn":{...},"pendingAsk":{...}}}
```

`value` 直接来自 `ProjectionDefinition.view`，禁止 API 层手工拼装。`viewSchema` 固定为 `<key>.v<stateVersion>`；新增字段只能升 `stateVersion`。`transcript.v2` 在 `tool/result` 条目上新增可选 `callView/resultView`（来自 durable 事件数据，见 §5.1）。

### 4.2 Patch

```json
{"type":"item","streamId":"st1","generation":2,"seq":13,
 "patches":[{"key":"transcript","stateVersion":2,"viewSchema":"transcript.v2","value":[...]}]}
```

仅包含值发生变化的 key；`seq` 为产生 patch 的 session seq（同一 seq 可携带多 key）。`read_page` 返回同样的 item，但 `patches` 包含请求 keys 的完整当前值，供缺口修复。

### 4.3 Mux frame

- client→server：`open{streamId,sessionId,afterSeq?,keys?}`、`cancel{streamId}`、`accept{streamId,generation,seq}`。
- server→client：`open{streamId,generation,seq,snapshot}`、`item{streamId,generation,seq,patches}`、`end{streamId,generation,reason}`、`error{streamId,generation,error:{code,message,details?}}`。
- 校验：streamId 非空、generation/seq 非负 int、patch 必须是对象且 key 在五类内并携带 `value`、`open.keys` 必须是五类 key 列表、未知 frame type 返回 `PROTOCOL_ERROR`，不崩溃连接。
- `accept.seq` 必须等于 open baseline（`STALE_CURSOR`）；同一 stream 重复 accept 返回 `PROTOCOL_ERROR`。

## 5. Server 语义

- 每个连接有 `generation`，由 `MuxConnection` 在创建时从服务分配并单调递增；`open` 返回该连接当前代次的 baseline，随后 `emit` 只发同代次。
- 授权先于副作用：`authorize(principal, resource, "stream")` 返回 False 时只发 error（`ACCESS_DENIED`），不注册 stream。unary snapshot/page 以 HTTP principal 先做 `"read"` 授权，拒绝返回 403。
- `StreamHandle` 记录 `streamId/sessionId/generation/keys/last_entries/baseline_seq/accepted`；`emit(session)` 重新计算投影，按 keys 过滤、过滤未变化 key，发给该 stream。
- `open.keys` 同时过滤 open snapshot 与 baseline entries；后续 patch 只发订阅 keys。
- `cancel` 移除 stream 并返回 `end{reason:"cancelled"}`；连接关闭由传输层调用 `close()` 发 `end{reason:"carrier-lost"}`，不做 durable 写入。
- `read_page(session_id, after_seq, keys)`：返回当前 seq ≥ after_seq 的完整 patch item；若 after_seq 大于当前 seq 返回 `error{code:"STALE_CURSOR"}`。

### 5.1 工具展示视图（D-07）

- `ToolPipeline.prepare` 计算 `callView`，执行结果携带 `call_view/result_view`；`AgentLoop` 在 `tool/result` durable 数据中写 `callView/resultView`（JSON 化，tuples→lists）。
- `TranscriptProjection`（`state_version=2`）在 `tool/result` 条目上按事件数据透出这两个字段；`tool/call` 条目不重复携带。
- 因此 API 消费者与 replay 都能重建 card intent，不依赖旧 `server.py`。

## 6. Client 状态机

状态：`idle → awaiting_accept → live → ended/error`。

- `open`：若 generation < 当前 → 丢弃并报 stale；若 > 当前 → 清空 applied state、进入 awaiting_accept，baseline 暂存 `pending_snapshot`，旧值继续对 UI 可见。
- `accept`：把 pending_snapshot 提升为 applied；未收到 baseline 的 accept 报协议错误。
- `item`：generation 与 `max(当前代次, pending 代次)` 比较（awaiting_accept 期间旧代次 item 返回 `stale_generation`，更高代次报协议错误）；`seq == last+1` 应用；`seq <= last` 忽略（higher-seq-wins）；`seq > last+1` 进入 `gap` 并返回 repair 请求（`read_page(last)`），在 repair 返回前不得应用后续 item。
- `repair` 只接受当前代次、seq ≥ last 的完整 page；patch 契约与 item 相同。
- `end`/`cancel`：冻结 stream；重新 open 产生新 generation，应用规则同上。
- API 只暴露 `applied`、`pending_snapshot`、`last_seq`、`generation`、`state`；不向调用方抛网络细节，协议错误以 `StreamProtocolError(code)` 暴露。

## 7. 扩展点

`contract["extensions"] = {"jobs":{"owner":"V1-09","stateVersion":0},"activations":{"owner":"V1-08","stateVersion":0}}`；运行时不产生这两个 key 的投影值，断言扩展点存在但不伪装实现。

## 8. 验收与反例（C07）

| 场景 | 测试 |
|---|---|
| 五类 snapshot 与 fixture 一致 | `test_api_contract.py` |
| 仅变化 key 出 patch | `test_api_controller.py` |
| baseline 未 accept 保留旧值 | `test_api_client_stream.py` |
| generation 混用丢弃 | 同上 |
| seq 缺口必须 repair | 同上 |
| 迟到旧 seq 忽略 | 同上 |
| mux auth 拒绝无副作用 | `test_api_mux.py` |
| accept 必须匹配 baseline seq、拒绝重复 accept | `test_api_mux.py`、`test_api_client_stream.py` |
| open.keys 过滤 snapshot/baseline/patch | `test_api_mux.py` |
| awaiting_accept 比较 pending 代次 | `test_api_client_stream.py` |
| patch 词汇/形状在 wire 上被拒绝 | `test_api_client_stream.py`、`test_api_reconnect.py` |
| 工具展示视图 durable 且可达 API | `test_harness_v1_06_presentation.py` |
| unary 读取授权 403 | `test_api_fastapi.py` |
| WS 打开/取消/错误 frame | `test_api_fastapi.py` |
| 刷新/重连状态一致 | `test_api_reconnect.py` |

## 9. 风险

- 投影缓存：本阶段复用 V1-01 纯重算，O(events)/patch；V1-11 性能阶段再优化，不改变契约。
- WebSocket 库：FastAPI/Starlette 自带 websocket，不新增依赖；生产切流仍由 V1-10b。
- 兼容：旧 `/api/sessions/*` 保持不变；新路由前缀 `/api/harness`，避免与旧栈冲突。
