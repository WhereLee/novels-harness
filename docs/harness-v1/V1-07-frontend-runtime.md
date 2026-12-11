# V1-07 Frontend projection runtime

> 状态：S2 设计（2026-12-11）。依赖 V1-06 契约 fixture。传输语义以 D-04/D-29 为准，不再讨论 SSE。

## 1. 范围裁决（S0）

**不拆分**：本阶段交付一个可被真实浏览器驱动的前端 runtime（store + mux transport + 乐观输入 + 多标签行为）与一个 harness 会话页面；体量与 V1-06 相当，且拆分会让 store/transport 契约测试失去完整验收面。

**范围内**：
1. `web-next/src/harness/contract.ts`：V1-06 帧/投影的 TypeScript 解码与校验。
2. `web-next/src/harness/store.ts`：per-session projection store（baseline 暂存/接受、higher-seq-wins、gap/repair、generation、乐观输入）。
3. `web-next/src/harness/transport.ts`：WebSocket mux 连接状态机（open/accept/item/end/error、断线重连、repair page、调试钩子）。
4. `web-next/src/harness/runtime.ts` + `useSessionRuntime.ts`：会话运行时与 React 绑定（`useSyncExternalStore`）。
5. `web-next/src/harness/views.ts`：projection → 渲染视图（消息、流式草稿、pendingAsk、会话摘要、渲染窗口）。
6. `web-next/src/features/harness/HarnessChatPage.tsx` + 路由：真实可操作页面，包含提交/停止按钮、状态条、连接代次/seq、长会话渲染上限。
7. `scripts/v1_07_demo.py`：V1-06 API + 最小提交端点 + 流式助手事件 + trace；浏览器演示用非小说会话。
8. C08 conformance seed（vitest）与真实浏览器 + 后端 trace 证据。

**范围外**：
- 生产 cutover 与旧 `server.py`/`BookPage`/`useTurnStream` 删除：归 V1-10b（见 D-30）。
- 真正的 LLM/工具调用；demo 用确定性 toy turn 产生 `turn/start → user/message → assistant/attempt* → assistant/message → turn/end`。
- 跨标签共享内存/`BroadcastChannel`：多标签一致性由各自 mux 连接 + 服务端推送保证（C08 只要求可判据行为，不要求共享存储）。
- 会话列表/多会话切换 UI：V1-07 只证明单会话运行时；列表投影被 store 接收并展示摘要。

**删除清单核算**：`DELETE-LIST.md` 的 V1-07 两项（`api.ts` 手写 SSE 解析、`BookPage` transcript effect）在 V1-07 S9 不物理删除，原因与承接见 D-30。实际文件路径为 `web-next/src/api.ts`（清单写 `web-next/src/lib/api.ts`，属路径漂移）。

## 2. 证据摘要（S1）

| wiki/计划主张 | DSH 源码核对 | 结论 |
|---|---|---|
| 投影只在 Host 计算，客户端 store 按 seq higher-seq-wins | `projection-store.ts:159-166`（`apply`：sequenced 行 `seq <= row.seq` 丢弃） | 一致；前端不得本地 fold 领域状态 |
| baseline 接受时替换旧值；被接受的 Host 行才覆盖乐观输入 | `projection-store.ts:194-212`（`seed` 清 cached、按 same-seq 规则写入、保留更新行）；`session.ts:828-833`（新 follow baseline 替换 confirmed optimistic inputs） | 前端 baseline 先暂存、`accept` 后原子替换 |
| generation 是连接载体边界；失败代次立即失效、可重试 | `remote-stream.ts:112-147`（`generationId`、`accept()`、carrier failure 重试与 `generationAbort`） | 前端每个 WebSocket 代次独立；旧代次数据不得混入新代次 |
| 提交 echo 有 requestId；accepted 后由 durable 事件/投影 retirement | `session.ts:244-268`（`beginSubmission`）、`session.ts:905-956`（`observeSubmissionEvent` 按请求 id 观察事件/投影） | 本项目用 durable user 消息顶层 `id` 作为 client_message_id（D-20），提交端点写入，前端对账 |
| 缺口必须 repair，不得静默跳过 | 计划 §2.6；本地实现 `api/stream.py` 的 repair 覆盖校验 | 沿用 V1-06 语义：缺口 → unary page → 校验 keys 覆盖 |
| 多标签一致性 | DSH 无跨标签共享 store；每个页面各自连接 Host | 两标签各自 mux，服务端逐 seq 推送给两个 stream；一致性由同一 durable seq 保证 |

**本地证据（V1-06 实现）**：
- mux 服务端：`src/bookfriend/harness/api/mux.py:31-261`（generation、accept baseline、逐 seq emit、keys 过滤、session-ended）。
- 帧校验与常量：`src/bookfriend/harness/api/protocol.py:7-21/56-171`。
- FastAPI 适配：`src/bookfriend/harness/api/fastapi.py:51-166`（unary page、WebSocket、推送订阅）。
- 契约 fixture：`docs/harness-v1/V1-06-contract.json`（5 投影、client/server 帧、patchShape、错误码）。
- 投影形状：`src/bookfriend/harness/projection/definitions.py:82-238`。

**drift 登记**：
1. `DELETE-LIST.md:17-18` 写 `web-next/src/lib/api.ts`，实际为 `web-next/src/api.ts`。
2. C08 写 `client_message_id`；DSH 为 `source.rpcId`（user message source），本项目 durable 身份是 user 消息顶层 `id`（D-20）。V1-07 的提交体用 `clientMessageId`，服务端写入 `message.id`；前端按 `message.id` 对账。
3. DSH 的 `ProjectionValueStore` 有 cached 行（列表 checkpoint）；本项目 V1-07 只消费 connected session 的 sequenced 行，cached 行不适用。
4. `activeTurn` 与 `assistant/message` 同时可携带同一文本；前端渲染规则见 §4.3（去重判据），不改变投影契约。

## 3. 模块与状态机

```text
web-next/src/harness/
  contract.ts      # 常量、类型、decodeServerFrame/encodeClientFrame
  store.ts         # ProjectionStore
  transport.ts     # MuxTransport（WebSocket + unary repair）
  runtime.ts       # SessionRuntime（store+transport+submit）
  useSessionRuntime.ts
  views.ts         # conversation/draft/ask/summary/renderWindow
  *.test.ts        # C08 seed
web-next/src/features/harness/HarnessChatPage.tsx
scripts/v1_07_demo.py
```

### 3.1 Store 状态

```ts
status: 'connecting' | 'awaiting_accept' | 'live' | 'repairing' | 'reconnecting' | 'ended' | 'error'
generation: number
cursor: number                  // 已应用的 session seq
rows: Record<ProjectionKey, { value: unknown; seq: number }>
pendingBaseline: { generation: number; seq: number; snapshot: Snapshot } | null
pending: Array<{ clientMessageId; text; state: 'sending'|'accepted'|'failed'; error?: string }>
repairs: number                 // 观测计数
lastError: string | null
endReason: string | null
```

- `proposeBaseline`：仅暂存，**不触碰 rows**；UI 继续显示旧值（无闪回/空白）。
- `acceptBaseline(generation, seq)`：校验 seq === pendingBaseline.seq；**baseline seq 落后于 cursor 时拒绝**（`STALE_CURSOR` 等价的协议错误，不把 UI cursor 回退）；按 DSH `seed` 规则写入每 key（higher-seq-wins，未携带 key 且旧 seq ≤ baseline 的删除），cursor=seq，status=live。一次同步替换，React 不会看到中间空态。
- `applyItem`：generation 必须为当前；seq ≤ cursor 丢弃（replay/旧帧）；seq > cursor+1 返回 `gap`；seq === cursor+1 原子应用全部 patch，cursor=seq；patch 必须 key 属五类且含 value。
- `applyRepair`：仅允许在 `repairing` 状态；要求 generation 当前、seq ≥ cursor、patches 覆盖 `rows` 全部已应用 key；否则抛协议错误且保持原状态。成功后 cursor=seq、repairs+1。
- `updatePending`：`addPending(clientMessageId,text)` 同步插入（立即本地反馈）；`markAccepted/markFailed` 更新状态；任何 transcript/baseline 应用后按 durable `message.id` 退休 pending。
- generation 变化：连接丢失时 rows 保留；新 open 只暂存 baseline；接受后才替换。旧 generation 的 item/end/error 一律丢弃。

### 3.2 Transport 状态机

`connecting → awaiting_accept → live → (gap) repairing → live`；载体关闭 → `reconnecting → connecting`；`end(session-ended|cancelled)` → `ended`；协议/授权错误 → `error`。

- WebSocket 地址：`/api/remote.mux`；`open{streamId,sessionId}`（默认订阅全部五 key）。
- 收到 open：校验 snapshot → store.proposeBaseline；默认同一 task 内 `store.acceptBaseline` + 发送 `accept{generation,seq}`（保证服务端开始推送前已接受）。`acceptDelayMs` 调试参数用于浏览器证明"接受前旧值保留"。
- 收到 item：`applyItem`；遇 gap 进入 repairing，`GET /api/harness/sessions/{id}/pages?streamId&generation&afterSeq&keys`，与 V1-06 客户端同规则应用；repair 期间到达的 item 入队，repair 后按序 drain（≤cursor 丢弃、连续应用、再缺口再 repair）。
- repair 与连接生命周期隔离：每次 repair 请求带 epoch；断线/新 open/fail 时 epoch 递增并清空队列，旧响应即使晚到也被丢弃（不得把状态推回 live，也不得因 generation 变化而 fail）。应用前再次校验 `status === "repairing"` 且 page.generation 为当前代次。
- `error`：generation < 当前丢弃；== 当前按 code 进入 ended/error；> 当前视为协议错误。
- 断线：非主动 dispose/ended 时按 500ms→1s→2s（上限 4s）重连；每次新连接服务端分配新 generation；成功后 attempt 归零。`end{carrier-lost}` 先关闭 socket 再走统一断线路径，重复 close 事件只调度一个重连定时器。
- 调试钩子（仅 `import.meta.env.DEV` 暴露为 `window.__harnessDebug`）：`dropNext`（丢一帧制造缺口）、`close`（断线）、`delayAccept`、`state()`。
- 修复请求必须带 `keys`（当前订阅 key），且 reject 后不静默继续 live。

### 3.3 乐观输入

- 页面提交：生成 `clientMessageId`（`crypto.randomUUID`）→ `store.addPending` → `POST /api/harness/sessions/{id}/messages {text, clientMessageId}`。
- 服务端把 id 写入 durable `user/message` 的 `message.id`；投影回到客户端后，前端按 `message.id === clientMessageId` 退休 pending；基线/重连同样生效（durable 身份不依赖连接）。
- HTTP 拒绝：pending 标 failed 并展示错误，不进入 transcript；accepted 但 echo 未到：pending 保持可见，断线重连后由基线对账。
- 发送中的 pending 与 durable 消息不会同时出现（退休发生在同一 store 更新内）。

### 3.4 渲染与多标签

- `conversation` = transcript durable entries（`id = seq:<seq>`）+ 未对账 pending（user 气泡，标记发送中）；同 clientMessageId 只渲染一次。
- 流式草稿来自 `activeTurn`：若最后一条 transcript entry 是 assistant 且其文本与 `activeTurn.text` 相同，则不渲染草稿气泡（只保留 durable 消息），否则渲染；该判据覆盖 assistant/message 与 activeTurn 同时携带同一文本的窗口。
- 长会话：store 保留全部 entries；`renderWindow(conversation, 200)` 只渲染最近 200 条，并显示被折叠条数。基准可测。
- 多标签：每个标签独立 `SessionRuntime` + WebSocket。判据：同 turn 两标签消息计数一致、无重复 `seq` 气泡、断线重连后无空白帧、cursor 不回退。
- 页面路径 `/harness/:sessionId`；状态条展示 `status/generation/seq/repairs`，便于浏览器证据读取。

## 4. 契约测试（C08 seed）

| 判据 | 测试 |
|---|---|
| 以 V1-06 fixture 做契约测试 | 读取 `V1-06-contract.json`：常量与错误码一致；全部 client/server 帧可解码；snapshot+item 可被 store 应用；patchShape 合法 |
| generation 重置清空并重载 | 新 generation baseline 接受后 rows 来自新 snapshot；旧 generation item/end/error 无效 |
| 旧 baseline 在 accept 前保留 | propose 后 rows 不变；accept 后一次替换；延迟 accept 期间旧消息仍可读 |
| 断流重连不重复、不回退 cursor | 重连新 baseline seq ≥ 旧 cursor；同 seq 不重复渲染；旧帧 seq≤cursor 丢弃；**落后 baseline 被拒绝且 cursor 不回退** |
| 缺口 repair | 丢 seq → gap → repair page 覆盖全部 key → cursor 前进；缺 key 页被拒绝；repair 页 seq < cursor 被拒绝；**在途 repair 与新连接竞争时被丢弃** |
| client_message_id 对账 | pending 立即出现；durable 同 id 到达后只剩一条；失败提交标 failed 且可移除；基线对账不复活 pending |
| assistant stream revision | activeTurn 更新驱动草稿；最后一条 durable assistant 同文本时草稿去重；turn/end 后 activeTurn 清空 |
| 多标签 seq 同步 | **两个独立 transport/store 消费同一 seq 的物品**，计数/id/cursor 一致；浏览器两标签流程见 §5 |
| 生命周期 | connect → dispose → connect 只有一个活跃 socket；carrier-lost + close 只调度一个重连 |

## 5. 验收与证据

- vitest：`contract/store/transport/runtime/views` 共 53 个 V1-07 测试全部通过；全量 web suite 7 文件 59 tests；`npm run build`（tsc+vite）通过。
- Python 回归不退化；demo 服务 trace 记录 in/out 帧与 submit。
- 真实浏览器（in-app browser）两标签（最终 clean run，trace 68 帧 / 4 open / 4 accept / 54 item / 2 end，generations 2,3,4,6）：
  1. 标签 A/B 打开 `/harness/browser-07`，均 live，baseline 同为 seq 4、2 条消息；
  2. A 提交：MutationObserver 捕获 pending 气泡一次，随后被 durable user/message 替换；B 无需刷新收到整轮，A/B 都到 seq 13 / 4 条消息，id 一致；
  3. A 触发 `dropNext`，B 提交下一轮；A 状态记录 `repairing → live`，repairs=1，通过 unary page（generation=3, afterSeq=13, 五 key）修复，A/B 都到 seq 22 / 6 条消息；
  4. A 触发 `delayAccept(1200)+close`：状态采样 `reconnecting → awaiting_accept → live`，整个过程中消息数最小值为 6（无空白），接受后 generation 3→4、seq 22 不回退；
  5. A 在重连后收到 B 的新一轮推送（seq 31 / 8 条）；刷新 B 后 generation 6、seq 31、8 条，与 A 的 id 完全一致。
- 产物：`V1-07-evidence.json`、`V1-07-gate.json`、`V1-07-review-ledger.json`、`V1-07-browser.json`、`V1-07-browser-trace.jsonl`、`V1-07-server-events.jsonl`、DOM 快照、C08 seed 清单。

## 6. 风险与缓解

- **WebSocket/代理**：Vite dev proxy 需 `ws:true`；demo 默认端口 8000 与 proxy 对齐；演示服务器也支持直接托管 `web-next/dist`（同源，无代理）。
- **React StrictMode 双挂载**：runtime 在 effect cleanup 中 dispose，连接以 socket 是否存在防重复；测试覆盖 connect → dispose → connect。
- **重连风暴**：退避上限 4s；`ended/error` 不再重连；carrier-lost 与 close 事件只调度一个定时器。
- **repair 与重连竞争**：repair epoch + 状态/generation 双重校验；晚到响应被丢弃，不改变状态。
- **activeTurn 草稿重复**：以“最后一条 entry 是否同文本 assistant”为判据；不改投影契约。
- **旧路径破坏**：V1-07 不修改 `api.ts`/`BookPage`/`useTurnStream`；删除项延后 V1-10b（D-30）。
