# V1-08b 子代理控制面（API + Web 面板）设计

> 阶段：V1-08b（S0 拆分裁决见 STATE.json scope_rulings / D-31）。依赖 V1-08a、V1-06、V1-07。
> DSH pin：`da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。证据：`V1-08b-evidence.json`（28 条）。

## 1. 目标

把 V1-08a 的运行时暴露为可观察、可操作的本地控制面：

1. FastAPI 端点：列出本树子代理、向某子代理发送消息（`queue`/`steer`）、中断某子代理；父/子会话的 snapshot/pages/mux 复用 V1-06 通道。
2. 子会话注册：运行时创建/恢复子会话后，API 服务自动注册其 projection，可在同一 mux 上订阅子会话。
3. web-next `/harness/:sessionId` 页面新增子代理面板：树/列表（名字、label、状态、stopReason）、选中子会话 transcript、发送消息、停止、状态实时更新（投影驱动，无轮询）。
4. 脚本 + 真实浏览器接线证明（G5），C09 从模块级升级为浏览器级。

## 2. 非目标

- 不替换生产 `_run_research()`（D-31 → V1-10b）；不改旧 `server.py` / `agent.py` 生产路径。
- 不做 external backend / 跨进程 lease（D-32）；不做 jobs（V1-09）。
- 不实现 DSH 的 panel slot/面包屑资源系统；以本仓库单一 `/harness` 页面内的侧栏面板等价表达（D-37）。
- 不新增写回 DSH 的 URL 兼容层；端点命名是本仓库契约（D-35）。

## 3. Wiki 主张（09-subagents.md / 11-api-client.md）

| wiki | 主张 | 置信 | 复核 |
|---|---|---|---|
| 09 §UI | 控制面 = session panel 的 section（order 200）+ 子会话侧栏 + 普通 composer/Stop；无独立页面 | 高 | 一致（ui-subagent README/index/SubagentCatalog） |
| 09 §UI | 列表直接读 `subagentCatalog` 投影；activity 仅 running/inactive；completed 需 lastTurnCompleted | 高 | 一致（SubagentCatalog.tsx:19-34/195-202/499-518） |
| 09 §UI | 停止复用会话 Stop（interruptByUser），子 turn/end 记 aborted/interrupted；父通知按 stopReason 展示 | 高 | 一致（InputBar/stop-sequence/turn-trigger） |
| 11 §RPC | 单一 mux WS + unary `POST <namespace>/<method>`；`subagents/prompt`（delivery queue/steer）与 `subagents/interruptByUser` | 高 | 一致（rpc.ts/api-path、subagent index、session client） |
| 11 §RPC | `subagents/interruptByUser` 为 owner-only | 高 | 一致（endpoint-classification.ts:255-257） |
| 16 §架构 | 子代理控制面自持身份/消息/发现/中断/inbox 等待 | 高 | 一致（docs/architecture.md:148） |

## 4. DSH 源码证据（pin da0d9842）

| path | line | 片段/说明 |
|---|---|---|
| `packages/client/ui-subagent/src/client/index.ts` | 147-157 | session panel section `subagents`，order 200 |
| `packages/client/ui-subagent/src/client/SubagentsSection.tsx` | 104-133 | section 渲染 CatalogTree + 折叠 |
| `packages/client/ui-subagent/src/client/SubagentCatalog.tsx` | 19-34 | catalog 条目 = 投影条目 + activity running\|inactive |
| `packages/client/ui-subagent/src/client/SubagentCatalog.tsx` | 499-518 | 列表直接读 `subagentCatalog` 投影 |
| `packages/client/ui-subagent/src/client/SubagentCatalog.tsx` | 195-202 | completed 判定依赖 lastTurnCompleted |
| `packages/client/ui-subagent/src/client/SubagentCatalog.tsx` | 386-401 | openChildAside：子会话进侧栏 |
| `packages/client/ui-subagent/src/client/sidebar-chat/index.tsx` | 289-302 | `dsh-resource://subagentchat/session/<child>` 资源 |
| `packages/client/ui-subagent/src/client/index.ts` | 47-54 | continuable 子保留普通输入；one-shot 只读 |
| `packages/client/ui-subagent/README.md` | 48 | prompt→`subagents/prompt`；Stop→`subagents/interruptByUser` |
| `packages/client/ui-conversation/src/client/skeleton/InputBar.tsx` | 552-567 | Stop 按钮条件 running && steeringAvailable && sending |
| `packages/client/ui-conversation/src/client/stop-sequence.ts` | 38-52 | 双击 Escape 触发 cancel |
| `packages/client/ui-session-panel/src/client/activities.ts` | 12-24 | panel activities stopping/failed/inactive |
| `packages/api/session-controller/src/client/contract/session.ts` | 98-103 | prompt(content, mode)：queue 追加，steer 打断 |
| `packages/api/session-controller/src/client/sessions/session.ts` | 305-311 | 子代理 prompt 路由 subagents/prompt |
| `packages/api/session-controller/src/client/sessions/session.ts` | 376-380 | interrupt 路由 subagents/interruptByUser |
| `packages/api/session-controller/src/client/contract/snapshot.ts` | 65-76 | snapshot op send\|stop + subagent address |
| `packages/api/session-controller/src/client/sessions/service.ts` | 682-703 | host 把 catalog 子会话并入会话列表 |
| `packages/api/gateway/src/stream-protocol.ts` | 7-8 | 唯一 mux 路径 `/api/remote.mux` |
| `packages/client/connection/src/client/rpc.ts` | 39-46 | unary RPC = `POST <channel>/<endpoint>` |
| `packages/subagent/subagent/src/index.ts` | 543 | `@Remote interruptByUser`（owner-only） |
| `packages/subagent/subagent/src/index.ts` | 214 | 远程命名空间 `subagents` |
| `packages/experimental/liveshare/src/endpoint-classification.ts` | 255-257 | `subagents/interruptByUser: owner-only` |
| `packages/core/session/src/types.ts` | 193-214 | turn/end aborted/interrupted 原因 |
| `packages/client/ui-chat/src/client/chat/turn-trigger.ts` | 17-26 | 父通知按 stopReason 生成标题 |
| `docs/subsystems/subagent.md` | 286 | `subagentCatalog` 投影列 local 子代 |
| `docs/architecture.md` | 148 | 子代理控制面自持消息/中断/等待 |

> 复核方式：证据代理逐条读取 pin 源码并记录了 path:line 与片段；本轮范围内无行号漂移。DSH 没有独立子代理页面，控制面由 panel section、面包屑切换与侧栏子会话组成。

## 5. 与 DSH 的差异（登记 DECISIONS）

- **D-35 协议适配**：DSH 用单一 mux + `POST subagents/prompt|interruptByUser`；本地在 V1-06 的 `/api/harness/sessions/{id}/...` 词表下新增 unary 端点，并把 `subagentCatalog`/`subagentRun` 纳入 `PROJECTION_KEYS`（V1-06 的 extensions.activations 由本阶段落为具体 key）。**列表以投影为主**（对齐 DSH），unary `GET .../subagents` 作为非 mux 消费者的便捷读模型。
- **D-36 子会话注册 seam**：DSH host 从 catalog 自动感知子会话；本地给 `SubagentRuntime` 增加 session 监听（创建/恢复后回调），API 层把子会话注册进 `HarnessSessionService`，使 snapshot/pages/mux 可用；回调在运行时的孩子锁之外触发，避免把服务锁带进结算路径。
- **D-37 面板形态**：DSH 是 panel section + 侧栏；本地在同一 `/harness/:sessionId` 页面右侧实现子代理面板（列表 + 选中子会话 transcript + composer + Stop），键盘可达性以按钮/列表项实现，不重建 DSH 的资源/slot 系统。
- **D-38 停止语义**：面板 Stop 调 `interrupt` user 权限（keepInbox），子 activation 结算 aborted；idle 子 interrupt 为 accepted no-op（V1-08a 语义）。DSH README 明确的"UI 不区分 failure/cancellation/refusal"不在本阶段修复，状态列显示 stopReason 原文。

## 6. 设计契约

### 6.1 投影键扩展

- `PROJECTION_KEYS`（`src/bookfriend/harness/api/protocol.py`）与 `web-next/src/harness/contract.ts` 增加 `"subagentCatalog"`、`"subagentRun"`。
- `V1-06-contract.json`：fixture 的 `projections` 保持 5 个基础 key；`extensions.activations` 记录 `{owner, stateVersion:1, keys:[subagentCatalog, subagentRun], viewSchemas, implementedIn:"V1-08a"}`。契约增量由 Python `EXTENSION_PROJECTION_KEYS`、TS 常量与 extensions 双侧锁定；contractVersion 保持 1（纯增量 key；客户端按 key 白名单解码）。
- 服务端必须使用 `subagent_registry()`（default + 2 投影）才能在 snapshot/mux 中携带新 key；`default_registry()` 保持 5 key（V1-06 契约不变性测试仍在）。
- web `ProjectionViewMap` 增加：
  - `subagentCatalog: { children: Array<{childId, name, label, mode, createdAt}> }`
  - `subagentRun: { name, runId, status, provider, parentSessionId, startedAt, endedAt, stopReason, lastAssistantMessage, diagnostic, interrupted }`

### 6.2 HTTP 端点（挂在 `create_router`）

统一前缀 `/api/harness/sessions/{session_id}`；`http_principal` 走 `service.authorize(principal, session_id, "read"|"write")`，无权限 403 `ACCESS_DENIED`；未知会话/名字 404。

1. `GET .../subagents`（read）→
   `{"running": int, "limit": int, "agents": [{"name", "path", "childId", "label", "status": "running"|"inactive", "activationStatus": "live"|"settled"|"orphaned", "stopReason": str|null}], "diagnostics": [{"id","reason"}]}`
   - 入口：catalog 递归（V1-08a `list_descendants`）+ live 判定 + 子会话 `subagentRun` 投影（读持久化）。
2. `POST .../subagents/prompt` body `{"agent": str, "message": str, "delivery": "steer"|"queue"}`（write）→ `{"messageId": str}`；未知 agent → 404 `AGENT_NAME_NOT_FOUND`；closing/input-closed → 409 `ACTIVATION_CLOSING|INPUT_CLOSED`；跨树目标 → 404 `AGENT_NAME_NOT_FOUND`（见 §6.6）。
3. `POST .../subagents/interrupt` body `{"agent": str}`（write）→ `{"accepted": true}`；语义 = user authority interrupt（keepInbox）；未知 agent 404；已结算 activation no-op 也返回 accepted（与 DSH interruptByUser 一致）。
4. 子会话读取：沿用 `GET .../sessions/{child_id}` 与 mux `open`（服务已注册子会话即可）。
5. 错误体统一 `{"error": {"code", "message"}}`（`HTTPException` detail 或专用 JSONResponse，与现有 404/403 风格一致，见 §6.6）。

实现放在 `src/bookfriend/harness/api/subagent.py`：`SubagentControlService` 持有 runtime、根 Agent 解析器（session_id → root agent）、service 引用；`register_subagent_routes(router, control)` 挂三条路由；`create_router(..., subagents=None)` 可选接入，保持 V1-06 测试无需 runtime（不传则 404 `NOT_CONFIGURED`）。

### 6.3 子会话注册与根 agent

- `SubagentRuntime` 增加 `add_session_listener(callback) -> unsubscribe`：在 `_materialize`（spawn/fork）与 `_restore` 的 `session.flush()` 之后、孩子锁内调用 `callback(session)`（监听器不回环 runtime）；`callback` 异常记录 warning 且不打断运行时。
- `SubagentControlService` 在构造时把 listener 接到 `HarnessSessionService.register(session)`；runtime 由宿主（demo/app）注入。
- 根 agent 解析：`control.bind_root(session_id, agent)` 由宿主在创建根会话时登记；prompt/interrupt 用根 agent 作为 sender（其名字为 `lead`，与 08a resolve 规则一致）。
- 授权：父会话 read/write 通过 `authorize`；默认仍为 owner-only。`tree_authorizer(parent_of)` 作为宿主可选件提供（沿 parent 链回溯到根；未知会话 403）；demo 未接线，由单测覆盖。多根隔离由控制服务的根绑定 + 树成员校验保证。

### 6.4 Web 面板

- `web-next/src/harness/views.ts` 增加 `subagentChildren(state)`（从 `rows.subagentCatalog`）与 `subagentRunView(state)`。
- 新组件 `web-next/src/features/harness/SubagentPanel.tsx`：
  - 列表项：名字（name）、label、状态点（live running→"运行中"，inactive→"未运行"）、stopReason（若有，展示 aborted/error/max-tokens/refusal/completed）；键盘 Tab/Enter 可选；
  - 选中项打开右侧子会话区：`useSessionRuntime(childId)` 复用 runtime/store/views，但走子会话的第二个 mux 连接（选中时创建、关闭时 dispose），渲染子 transcript（折叠窗口 60）、连接状态徽标；
  - composer：`POST .../subagents/prompt`（默认 steer；Ctrl/Cmd+Enter 可选 queue），失败显示错误；
  - Stop：`POST .../subagents/interrupt`，成功后等待投影/子 transcript 反映 aborted；
  - 无轮询：所有列表/状态来自父 `subagentCatalog` 与子 `subagentRun` 投影 patch；子 transcript 来自子会话 mux。
- `/harness/:sessionId` 页面布局：左对话、右面板；≤900px 纵向堆叠（无抽屉），不改变现有 V1-07 行为与测试。列表在 mount、catalog 签名变化、父 cursor 变化（去抖 120ms、仅在有子代理时）与写操作后刷新，并对响应做请求序号校验；无 interval 轮询。

### 6.5 Demo 与浏览器证明

`scripts/v1_08b_demo.py`：

- 后端：scripted `LlmAdapter`（按 session_id 路由，root/child 各有脚本）；真实 `SubagentRuntime` + `ToolRegistry`（注册 `subagent`/`send_message` control 工具）+ `JsonlSessionPersistence`（临时目录）；`HarnessSessionService(registry=subagent_registry())` + `SubagentControlService`；`create_app(service, subagents=control)` 挂 3 条子代理路由与 08a demo 式 `/messages` `/cancel`（root 聊天）。
- 场景：
  1. 根会话第 1 轮委派一个长任务子代理（`subagent` 工具立即返回），父继续完成；
  2. 页面出现子代理行（running），点击打开子 transcript；子首个 turn 由 gate 阻塞；
  3. 面板发送 steer 消息 → 子 transcript 出现该消息并参与下一步；
  4. 结算后发送一条消息（queue）→ 子冷恢复新纪元并继续（running；演示/浏览器按此顺序，先冷恢复、后停止）；
  5. 点击 Stop → 子 turn aborted、activation 结算 aborted、父收到 notice（投影/transcript 可见）；
  6. 列表状态变为 inactive + stopReason=aborted。
- 真实浏览器（in-app browser，dev server + 后端）：记录 trace（网络帧/DOM 快照/console）到 `V1-08b-browser.json` 与 `docs/harness-v1/V1-08b-*.json`；脚本落 `V1-08b-demo.json`（DOM 断言：行出现、点击打开、发送、停止、状态变化）。
- 仅本地脚本/真实浏览器；无真实 LLM、无凭据。

### 6.6 错误与授权矩阵

| 场景 | HTTP | code |
|---|---|---|
| 无 read（GET list/子会话 snapshot） | 403 | ACCESS_DENIED |
| 无 write（prompt/interrupt） | 403 | ACCESS_DENIED |
| 父会话未知 | 404 | NOT_FOUND |
| agent 名字不存在/不在本树 | 404 | AGENT_NAME_NOT_FOUND |
| activation closing/input closed | 409 | ACTIVATION_CLOSING / INPUT_CLOSED |
| 跨树目标（非本树成员） | 404 | AGENT_NAME_NOT_FOUND（HTTP 层按根解析名字；模块级 ancestor 权限的 UNAUTHORIZED 不经 user 权限路径暴露） |
| 服务未配置 subagents | 404 | NOT_CONFIGURED |
| body 非法（空 message、delivery 非枚举） | 400 | INVALID_ARGS |
| body 不是 JSON 对象 | 422 | FastAPI 请求校验（框架层） |

`SubagentError.code` → HTTP/`code` 的映射集中在 `subagent.py`；未知 code → 500 `INTERNAL` 并记录日志，不吞。

## 7. 验收标准

1. 根页面可见子代理列表；子运行/结算后列表状态在 1 个投影帧内更新（无轮询）。
2. 点击子行能加载子 transcript（含任务 prompt、工具调用视图）。
3. 面板发送 steer：子会话出现 `agent-message` 且下一步消费；发送 queue：结算后冷恢复新 runId。
4. Stop：子 turn/end aborted、activation subagent/end aborted、父通知 `subagent-settled{stopReason:"aborted"}`；列表显示 aborted。
5. 权限：read/write 分离的 403 与未知名字 404 断言；`PROJECTION_KEYS` 7 key 在 snapshot/pages/open 中可用，V1-06 5-key 折仍可用。
6. 全量 pytest / `ruff check src tests scripts` / web suite 绿（仓库 `docs/dsh-wiki/tools/verify_evidence.py` 存在历史 F841，不在门禁范围）；证据审计 0 漂移；真实浏览器 + 后端 trace 落盘；C09 浏览器级断言通过。

## 7b. Conformance seed（C09）

场景：非小说"派一个只读研究子 Agent"的浏览器控制面。
- fixture：scripted LLM 根/子脚本 + 真实 runtime/API/web；文件名与测试函数见 §8。
- 正向：委派→面板出现→打开 transcript→steer→队列消息冷恢复（running）→Stop（aborted）。
- 反例（浏览器级 + API 级）：① 无 write 403；② 未知 agent 404；③ 跨树 prompt/interrupt 404 `AGENT_NAME_NOT_FOUND`；④ activation closing 409；⑤ 空 message 400；⑥ delivery null/0/未知 400。
- 与 08a 的 C09 模块级场景互补：本阶段只新增浏览器/API 路径，不重复模块断言。

## 8. 测试计划

- `tests/test_harness_v1_08b_api.py`：FastAPI TestClient + 真实 runtime（scripted adapter、临时 JSONL）：
  - list 返回 catalog + 状态；prompt steer/queue；interrupt；错误矩阵（403/404/409/400）；
  - 子会话注册后 snapshot/pages 可用；7-key 协议解码；未配置 subagents 时 404。
- `tests/test_harness_v1_08b_registry.py`：`subagent_registry()` 与 `default_registry()` 的 key 集差异；契约 fixture 的 7 keys/错误码一致性（Python 侧生成器或直接断言）。
- `web-next/src/harness/subagent.test.ts`（或 features/harness 下）：views 提取、面板渲染（列表/状态/stopReason）、发送/停止调用端点、子 transcript 渲染、无轮询更新（给定 patch 序列）。
- `web-next/src/harness/contract.test.ts` 更新：7 keys 与 fixture 同步。
- `scripts/v1_08b_demo.py` + 真实浏览器（G5）：DOM/网络 trace 落盘；脚本失败非零退出。

## 9. Integration seams

- 消费：V1-08a `SubagentRuntime`（list_descendants/send_message/interrupt/capacity）、V1-06 `HarnessSessionService`/协议/`create_router`、V1-07 web runtime/store/views。
- 新增 seam：
  - `SubagentRuntime.add_session_listener`（子会话注册）；
  - `create_router(..., subagents=SubagentControlService)` 与 `create_app` 透传；
  - `PROJECTION_KEYS` / contract fixture / web map 的 7-key 扩展；
  - `LineageAuthorizer`（子会话授权回溯父会话）。
- 消费者：`scripts/v1_08b_demo.py`、真实浏览器 trace、未来的 V1-10b cutover。

## 10. Event / metric outputs

- durable：复用 08a 的 `subagent/catalog|descriptor|start|end`、`user/message(source=agent-message|subagent-settled)`；本阶段不新增事件类型。
- demo/browser 指标：面板出现延迟、steer 可见延迟、Stop 后 aborted 传播延迟、冷恢复次数、HTTP 错误码矩阵结果。

## 11. 风险与回滚

- 7-key 协议扩展破坏旧客户端：web/contract 同步更新；Python 与 TS fixture 测试双向锁定；未知 key 拒绝逻辑不变。
- 子会话注册锁竞态：listener 在运行时锁外触发；service.register 幂等（替换 listener）；demo 用单线程 FastAPI + uvicorn。
- 面板侵入 V1-07 页面回归：面板为独立组件，V1-07 web 测试保持绿；≤900px 纵向堆叠。
- 浏览器驱动不稳定：trace 断言语义化（行出现/状态变化），不依赖像素；失败重试一次并记录。
- 回滚：新增文件与可选参数；不接线生产；删除 `api/subagent.py`、面板组件与 key 扩展即可恢复 5-key 契约（需同时回退 fixture/tests）。

## 12. Wiki 反哺项

- 09-subagents.md 未写"UI 停止仅限当前 composer turn、不区分 failure/cancellation/refusal"的边界；本篇 §5 D-38 记录。
- 11-api-client.md 未写投影 key 的扩展流程（extensions → 具体 key、fixture/客户端同步）；由本阶段 §6.1 补充。

## 13. 审查记录

三轮回独立子代理审查（ledger 见 `V1-08b-review-ledger.json`）：
- **Round 1**（blocking_open）：1 项阻塞——`interrupt` 未做树成员校验（跨根中断返回 200 并中止他根子代理、ghost 返回 200）；9 项非阻塞（500 兜底、listener 日志、测试缺口、面板去抖、文档漂移、授权先于配置、delivery 严格性、tree_authorizer 说明、orphaned 判定）。全部修复后转 Round 2。
- **Round 2**（zero_blocking）：B1 关闭（命名空间/跨根探针矩阵）；9 项非阻塞（R2-A 兜底不可达、R2-B/C 测试未固定、R2-D trace 截断、R2-E 文档、R2-H 会话切换去抖、R2-I 面板 DOM 无自动化覆盖）。代码/文档项修复，测试补齐，浏览器产物重放。
- **Round 3**（zero_blocking）：复跑 856 passed/4 skipped + ruff + web 64 + demo 15/15；变异检查确认 R2-B 已固定、B1 探针仍关闭；新发现 6 项非阻塞（R2-A 未固定、R2-C 夹具不判别、R2-H 无自动化、文档 403 残留/场景顺序/S6 指标陈旧）。R3-1（500 兜底测试）、R3-2（孤儿夹具平衡 turn）、R3-4/R3-5/R3-6（文档）当轮修复；R3-3 归入 R2-I 浏览器覆盖。

## 14. S6 自审（2026-12-11）

- **授权**：三条路由统一走 `service.authorize(principal, session_id, read|write)`；默认 owner-only，`tree_authorizer` 提供沿 `parent_session` 回溯到根的 owner 判定（单测覆盖 unknown/越权）。子会话注册不改变授权口径。
- **子会话注册**：`SubagentRuntime.add_session_listener` 在 `_materialize`/`_restore` 的 `session.flush()` 之后、孩子锁内触发；回调只做 `service.register`（服务锁 + session listener + 通知），不回调 runtime，无锁序反转。回调异常被 `_announce_session` 吞掉并保留运行时可用性。
- **协议扩展**：`BASE_PROJECTION_KEYS`(5) + `EXTENSION_PROJECTION_KEYS`(2) 合成 `PROJECTION_KEYS`(7)；V1-06 fixture 的 projections 仍为 5，extensions.activations 记录具体 key/viewSchema/implementedIn；Python/TS 双侧契约测试锁定，V1-06 测试全绿。
- **API**：错误矩阵按 §6.6（404/403/409/400）；子会话 snapshot/pages 复用既有端点并由测试验证；未配置 subagents 返回 404 NOT_CONFIGURED。
- **Web 面板**：列表在 mount、catalog 签名变化、父 cursor 变化（含结算通知 patch）与写操作后刷新，无 interval 轮询；子 transcript 走子会话 mux（第二个连接，选中时创建、关闭/卸载时 dispose）；Stop 仅在子 run status=running 时可用。
- **浏览器证明**：真实浏览器 6 项检查（面板出现、任务 transcript、steer 可见并消费、队列冷恢复 running 纪元、Stop→aborted、Console errors 0），15 个 fetch/xhr 帧与 AX 快照落盘；后端 trace 62.7KB 帧记录（S8 终值；本节 S6 时点原记 5 项/44 帧）。
- **已知偏差**（登记 D-35..D-38）：列表 live 状态非投影内字段，靠事件驱动刷新；跨树目标在 HTTP 层统一 404；非对象 body 由 FastAPI 返回 422；面板不区分 failure/cancellation/refusal 文案（只显示 stopReason）。

## 15. S8 修复（2026-12-11）

- B1：`interrupt` 在 `resolve_name` 后按根 catalog 校验树成员，未知/跨树目标返回 404 `AGENT_NAME_NOT_FOUND`；补跨树 prompt/interrupt 与 ghost interrupt 测试。
- N1：未映射错误码改为 500 `INTERNAL` 并记录 warning/exception 日志。
- N2：session listener 异常记录 warning（含 exc_info），不再静默。
- N4：面板 cursor 刷新去抖 120ms、仅在有子代理时触发，响应带请求序号防旧覆盖；保持无轮询。
- N6：先 authorize 再返回 NOT_CONFIGURED（未授权调用者无法探测配置状态）。
- N7：`delivery` 缺失取默认 `steer`，显式 null/0/未知值一律 400 `INVALID_ARGS`。
- N9：`activationStatus=orphaned` 改为依据 `subagent/end` 的 `diagnostic` 前缀，而非 turn interrupted。
- N3：新增 `tests/test_harness_v1_08b_registry.py`（7-key/registry/extensions/fixture 锁定）与 restore announce、403 write、409 映射、delivery 严格性测试；面板 DOM 由浏览器证明覆盖（无前端单测库）。
- R3-1：`test_unexpected_errors_map_to_500` 固定路由 catch-all（monkeypatch `list_view` 抛 RuntimeError → 500 `INTERNAL`）。
- R3-2：孤儿恢复夹具追加平衡 `turn/end`，使 `interrupted=False`，`orphaned` 判定与 turn 标志解耦可被测试区分。
- R3-4/R3-5/R3-6：修正 §6.2 跨树 403 残留（→404）、§6.5/§7b 场景顺序（先 queue 冷恢复、后 Stop）、§14 浏览器指标终值（6 项/15 帧）。
- R3-3（R2-H 去抖无自动化覆盖）：与 R2-I 同归浏览器证明覆盖，登记不再处理。
