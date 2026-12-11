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
- 连接级错误（decode 失败、无具体 stream）使用空 `streamId`；流级状态机不把它路由到某个 stream，由传输/前端层按连接错误处理（V1-07）。item 的可选 `repair` 布尔会被 decoder 保留，`repair()` 以 key 覆盖而非该标志判定完整性。
- `accept.seq` 必须等于 open baseline（`STALE_CURSOR`）；同一 stream 重复 accept 返回 `PROTOCOL_ERROR`。
- repair page：`GET /api/harness/sessions/{id}/pages?streamId=&generation=&afterSeq=&keys=` 返回与 item 同形状的帧（附 `repair:true`），可直接喂给 `ProjectionStream.repair`；**repair 页必须覆盖客户端已应用的全部 projection key**，keys 过滤页若造成缺 key 会被客户端以 `PROTOCOL_ERROR` 拒绝（MuxConnection.read_page 同样带 `repair:true`）；负/非法参数 400/422，afterSeq 超前 409，未知会话 404。

## 5. Server 语义

- 每个连接有 `generation`，由 `MuxConnection` 在创建时从服务分配并单调递增；`open` 返回该连接当前代次的 baseline，随后 `emit` 只发同代次。
- `emit(session)` 对 `(last_seq, session.seq]` 的**每个 committed seq 各发一个 item**（即使该事件不改变任何订阅投影也发空 `patches`），因此流上 seq 连续、客户端缺口检测与 repair 语义成立；每个 item 的 patches 是该 seq 相对上一 seq 的变化。
- `patches_since` 维护每会话的增量 fold 缓存（全投影状态），每次只折叠新增事件；view 级缓存仍归 V1-11，不改变契约。
- 授权先于副作用：`authorize(principal, resource, "stream")` 返回 False 时只发 error（`ACCESS_DENIED`），不注册 stream。unary snapshot/page 以 HTTP principal 先做 `"read"` 授权，拒绝返回 403。principal 不接受线上字段（query/body）；默认 owner，可信中间件通过 resolver/config 注入。
- `StreamHandle` 记录 `streamId/sessionId/generation/keys/last_entries/baseline_seq/last_seq/accepted`；`emit(session)` 重新计算投影，按 keys 过滤、过滤未变化 key，发给该 stream。
- `open.keys` 同时过滤 open snapshot 与 baseline entries；后续 patch 只发订阅 keys。
- `open.afterSeq` 当前只做上界校验（ahead → `STALE_CURSOR`），baseline 恒为完整快照；断线补缺使用 unary page。
- `cancel` 移除 stream 并返回 `end{reason:"cancelled"}`；连接关闭由传输层调用 `close()` 发 `end{reason:"carrier-lost"}`，不做 durable 写入；服务注销会话时 `emit_all` 对残留 stream 发 `end{reason:"session-ended"}` 并移除。
- `MuxConnection` 非线程安全，由单个 loop/线程驱动（FastAPI 适配器满足该约束）。
- `read_page(session_id, after_seq, keys)`：返回当前 seq ≥ after_seq 的完整 patch item；若 after_seq 大于当前 seq 返回 `error{code:"STALE_CURSOR"}`。
- FastAPI 适配器订阅 `HarnessSessionService` 的 append/注销通知，由独立 sender task 推送 item；客户端空闲时也会收到更新，不依赖入站 frame 触发。

### 5.1 工具展示视图（D-07）

- `ToolPipeline.prepare` 计算 `callView`，执行结果携带 `call_view/result_view`；`AgentLoop` 在 `tool/result` durable 数据中写 `callView/resultView`（JSON 化，tuples→lists）。
- `TranscriptProjection`（`state_version=2`）在 `tool/result` 条目上按事件数据透出这两个字段；`tool/call` 条目不重复携带。
- 因此 API 消费者与 replay 都能重建 card intent，不依赖旧 `server.py`。

## 6. Client 状态机

状态：`idle → awaiting_accept → live → ended/error`。

- `open`：校验 snapshot 形状（`seq` 非负 int、`projections` 对象、key 属五类、entry 带 `value`）；若 generation < 当前 → `STALE_GENERATION`；若等于当前且非 `idle` → `PROTOCOL_ERROR`（重开必须产生新代次）；若 > 当前 → 进入 awaiting_accept，baseline 暂存 `pending_snapshot`，旧值继续对 UI 可见。
- `accept`：把 pending_snapshot 提升为 applied；缺 baseline、代次不符或 seq 不等于 baseline 均报协议错误。
- `item`：generation 与 `max(当前代次, pending 代次)` 比较（awaiting_accept 期间旧代次 item 返回 `stale_generation`，更高代次报协议错误）；`idle`/`ended`/`error` 状态拒绝；`seq == last+1` 应用（含空 patches）；`seq <= last` 忽略（higher-seq-wins）；`seq > last+1` 进入 `gap` 并返回 repair 请求（`GET /pages?afterSeq=last`），在 repair 返回前不得应用后续 item。
- `repair`：只在 `gap` 状态接受当前代次、seq ≥ last 且覆盖 `applied` 全部 key 的完整 page；page 由 unary endpoint 或 `MuxConnection.read_page` 产出（带 streamId/generation/`repair:true`）；patch 契约与 item 相同。
- `end`/`error`：与 `max(当前代次, pending 代次)` 比较，旧代次帧被忽略，更高代次帧视为协议错误；`error` 必须携带非空 `code`。
- patch 应用是两阶段的：先验证整页词汇与 `value`，再写入 `applied`，协议错误不得造成半页生效。
- `end`/`cancel`：冻结 stream；重新 open 必须使用新 generation。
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
| 每个 committed seq 一个 item（含空 patches） | `test_api_mux.py`、`test_api_controller.py` |
| append 即推送，无需入站 frame | `test_api_fastapi.py::test_websocket_open_accept_push_cancel` |
| open snapshot 形状校验 | `test_api_client_stream.py::test_open_rejects_malformed_snapshots` |
| 结束/错误状态必须换 generation 才能重开 | `test_api_client_stream.py::test_ended_stream_requires_a_new_generation` |
| idle 不接受 item/repair | `test_api_client_stream.py::test_items_and_repairs_require_a_baseline` |
| open.keys 过滤 snapshot/baseline/patch | `test_api_mux.py` |
| awaiting_accept 比较 pending 代次 | `test_api_client_stream.py` |
| patch 词汇/形状在 wire 上被拒绝 | `test_api_client_stream.py`、`test_api_reconnect.py` |
| 工具展示视图 durable 且可达 API | `test_harness_v1_06_presentation.py` |
| unary 读取授权 403 | `test_api_fastapi.py` |
| unary page 产出可直接 repair 的帧 | `test_api_fastapi.py::test_unary_page_repairs_a_gapped_stream` |
| 缺 key 的 repair 页被拒绝 | `test_api_client_stream.py::test_repair_page_must_cover_applied_projections` |
| 旧代次 end/error 保留 pending baseline | `test_api_client_stream.py::test_stale_end_and_error_keep_the_pending_baseline` |
| 契约 fixture 客户端可应用 | `test_api_contract.py::test_fixture_frames_are_client_applicable` |
| 注销会话结束残留 stream（经订阅推送） | `test_api_mux.py::test_unregister_notifies_subscribers_and_ends_streams` |
| WS 打开/取消/错误 frame | `test_api_fastapi.py` |
| 刷新/重连状态一致 | `test_api_reconnect.py` |

## 9. 风险

- 投影缓存：`patches_since` 已加增量 fold 缓存（按会话保存全投影状态），避免每次 append 重折全日志；view 级缓存与批量优化仍归 V1-11，不改变契约。
- WebSocket 库：FastAPI/Starlette 自带 websocket，不新增依赖；生产切流仍由 V1-10b。
- 兼容：旧 `/api/sessions/*` 保持不变；新路由前缀 `/api/harness`，避免与旧栈冲突。
