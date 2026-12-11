# V1-08a：Subagent 运行时核心

> 依据 `docs/开发404.md` §2.9 与 S0 拆分裁决（STATE.json `scope_rulings`）。DSH pin `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。
> 本篇覆盖原 V1-08 全范围中除"控制面 API + web-next UI + 浏览器证明"之外的全部内容；后者由 V1-08b 承接。

## 1. 目标

1. 父 Agent 可异步派出子 Agent（spawn 全新 / fork 父已完成 turn 前缀），工具立即返回名字，父继续自己的工作。
2. 子 Agent 是独立 durable Session（`origin=subagent`、`parentSession`、`delegationDepth`），身份/名字/catalog/descriptor 落账，刷新/重启后可发现、可恢复、可判定孤儿。
3. activation 状态机与收据：`runId` 标识一次驻留纪元；`accepted` 决定是否欠父结算通知；`dispose()` 只作用于本次 activation。
4. 结算：统一 stop reason（completed / aborted / error / max-tokens / refusal）+ diagnostic；父通知区分 idle（followup 开新 turn）与 busy（steer 下一步），父树 teardown 时 inject。
5. 控制面服务：`send_message`、`interrupt_agent`、`list_agents`、`wait_agent`；cancel 传播与 dispose 清理顺序对齐 DSH。
6. 容量（每 root 树共享、默认 8）与深度（header 单调下限、默认 maxDepth=1）typed error。
7. structured output（child-scoped 工具 + 两阶段提交）、per-child model/tool-filter/preset 存储 seam。
8. 重启后无 live activation 的 running child 标 interrupted（session 层 synthetic closers + `subagent/end{diagnostic:"orphaned"}`）。
9. 投影扩展点：`subagentCatalog`（父）与 `subagentRun`（子），只在 subagent 注册表启用，不改变 V1-06 默认契约。
10. 脚本消费者证明（`scripts/v1_08a_demo.py`）：并行派研究、steer、interrupt、失败隔离、父 turn 取消不误杀子、重启孤儿标记、fork 上下文。

## 2. 非目标

- 外部进程后端（out-of-process）：不实现，`UNSUPPORTED_CAPABILITY`。
- web-next UI、FastAPI 控制端点、浏览器 trace：V1-08b。
- JobRegistry：V1-09。生产 `server.py`/`agent.py` 接入：V1-10b（`_run_research` 替换按 D-31 延期，见 §9）。
- 维护型恢复（maintenance epoch，不占槽不发事件）：不实现；冷恢复只在 send_message/recover 时按新纪元建立。
- agent-preset 实际挂载（`applyChildComposition`）：只保留 descriptor 存储 seam，V1-10a 消费。

## 3. Wiki 主张（09-subagents.md）

| 页面 | 主张 | 初始可信度 | 核对结果 |
|---|---|---|---|
| 09 §2.1 | activation 是精确收据；dispose 只停止本次 | 高 | 一致（types.ts:56-74） |
| 09 §2.3 | 每树容量池、starting/resident/stopping 占槽、root 不占、满则 `ACTIVATION_LIMIT_REACHED` | 高 | 一致（activation.ts:24-40, types.ts:16-22） |
| 09 §2.4 | 深度 = max(header, runtime)+1，超限 `DEPTH_EXCEEDED` | 高 | 一致（depth.ts:29-37, child-agent.ts:49-58） |
| 09 §3 | 先锁外预留名字，再 per-child lock 内查重/materialize | 高 | 一致（manager.ts:388-438） |
| 09 §6.1-6.2 | 结果取最后非空 assistant；stop reason 映射表 | 高 | 一致（assistant-output.ts:60-64, lifecycle.ts:80-106） |
| 09 §6.3 | 销毁顺序：resident→槽→通知→`subagent/end`→result | 高 | 一致（manager.ts:1305-1319） |
| 09 §6.4 | 仅 accepted+parent delivery 通知；idle queue / busy steer / teardown inject | 高 | 一致（manager.ts:1324-1339） |
| 09 §7 | `lead` 保留；`^[a-z][a-z0-9-]{0,31}$`；兄弟唯一；catalog 在父 session | 高 | 一致（names.ts:12-101, catalog.ts:149-163） |
| 09 §8 | send/interrupt/list/wait 为薄工具；权限在服务层 | 高 | 一致（tool-subagent-control 三文件） |
| 09 §9 | structured output 两阶段提交、失败重开 input | 高 | 一致（structured.ts:19-110） |

## 4. DSH 源码证据（pin da0d9842）

| path | line | 片段/说明 |
|---|---|---|
| `packages/subagent/subagent/src/types.ts` | 16-22 | `SubagentCapacity{running,limit}`；running 可超 limit |
| `packages/subagent/subagent/src/types.ts` | 40-53 | spec：label/name 规则/childId/signal/delivery |
| `packages/subagent/subagent/src/types.ts` | 56-74 | activation 收据：childId/name/messageId/result/dispose |
| `packages/subagent/subagent/src/types.ts` | 103-132 | `subagent/start|end` 载荷：runId/provider/parentSessionId/id/local(+stopReason/lastAssistantMessage) |
| `packages/subagent/subagent/src/types.ts` | 269-291 | `SubagentResult{output,structured?,stopReason,diagnostic?}` |
| `packages/subagent/subagent/src/activation.ts` | 24-40 | `reserve()` 满则抛 `ACTIVATION_LIMIT_REACHED`，release 幂等 |
| `packages/subagent/subagent/src/activation.ts` | 47-77 | ActivationBase：runId/root/ancestors/path/delivery/result/accepted/closing |
| `packages/subagent/subagent/src/activation.ts` | 209-223 | `captureLocalResult`：empty/失败/结构化降级规则 |
| `packages/subagent/subagent/src/manager.ts` | 388-400 | per-child lock、重复 child id → `DUPLICATE_CHILD` |
| `packages/subagent/subagent/src/manager.ts` | 424-438 | 初始 prompt 投递成功后 `establishCatalogChild` |
| `packages/subagent/subagent/src/manager.ts` | 894-900 | materialize 唯一 reserve 位置 |
| `packages/subagent/subagent/src/manager.ts` | 1047-1064 | agents.create/resume 传 seed、parentSource、inheritedEventCount |
| `packages/subagent/subagent/src/manager.ts` | 1253-1270 | dispose：local 先 cancel(parent)、whenIdle、flush，再 capture |
| `packages/subagent/subagent/src/manager.ts` | 1305-1319 | 结算可见顺序 |
| `packages/subagent/subagent/src/manager.ts` | 1324-1339 | notifySettlement：accepted/parent-delivery/live/teardown/inject/queue/steer |
| `packages/subagent/subagent/src/manager.ts` | 1388-1392 | send_message 对冷 child 先 restoreTarget |
| `packages/subagent/subagent/src/manager.ts` | 1431-1449 | restore 必须 fold 到 continuable descriptor |
| `packages/subagent/subagent/src/manager.ts` | 220-254 | interrupt：ancestor authority、exact live caller、同 root、in ancestors、keepInbox |
| `packages/subagent/subagent/src/manager.ts` | 588-604 | sendMessage：steer 投递；直发父时 omitClosingText |
| `packages/subagent/subagent/src/manager.ts` | 824-837 | deliver：closing/结构化关闭时拒收 |
| `packages/subagent/subagent/src/lifecycle.ts` | 80-106 | epochStopReason 映射；未知变体按 error |
| `packages/subagent/subagent/src/names.ts` | 12-25, 82-101 | `lead` 保留、名字正则、`agent-N` 自动命名 |
| `packages/subagent/subagent/src/catalog.ts` | 149-163 | 父 session `subagent/catalog` version 3 |
| `packages/subagent/subagent/src/descriptor.ts` | 50-90 | `subagent/descriptor` version 3 字段集 |
| `packages/subagent/subagent/src/depth.ts` | 29-37 | header 深度是单调下限 |
| `packages/subagent/subagent/src/child-agent.ts` | 49-58 | `resolveChildDepth` → `SubagentDepthError` |
| `packages/subagent/subagent/src/continuation-messages.ts` | 60-96 | agent-message source、结果投递指引 |
| `packages/subagent/subagent/src/continuation-messages.ts` | 106-162 | 结算通知措辞与 subagent-settled source |
| `packages/subagent/subagent/src/assistant-output.ts` | 60-64 | 最后非空 assistant / 累积流 / [] |
| `packages/subagent/subagent/src/structured.ts` | 19-110 | 工具名/指令/两阶段提交/input 关闭 |
| `packages/subagent/tool-subagent/src/index.ts` | 227-234, 350-358 | 委派工具立即返回 name；delivery parent |
| `packages/subagent/tool-subagent-control/src/index.ts` | 75-84, 148-159 | send_message / interrupt_agent 薄封装 |
| `packages/subagent/tool-subagent-control/src/list-agents.ts` | 22-37, 91-108 | status running/inactive；project 过滤非 continuable |
| `packages/subagent/tool-subagent-control/src/wait-agent.ts` | 50-56, 90-99 | 未见过 next-step 输入唤醒；10s-1h 默认 30s |

> 复核方式：逐条 `sed -n` 打开 pin 源码比对；本轮复核范围内 **0 行号漂移**。wiki 未覆盖的取舍（外部后端、维护恢复、UI）登记为差异或非目标。

## 5. 与 wiki 的差异（登记 DECISIONS）

- D-31：V1-08 范围拆分为 08a/08b（S0 裁决）；`_run_research` 生产替换延期至 V1-10b。
- D-32：不实现外部后端与 maintenance epoch；冷恢复只走 send_message/recover 新纪元。理由：本地单进程运行时，外部 seam 无消费者；维护恢复需 durable model selection 投影，V1-08 范围不含。
- D-33：`subagent/catalog|descriptor|start|end` 由本仓库 Session 内核实现，字段对齐 DSH version 3 / run info，但 `subagent/start` 仅记 run info（不含 name/path），名字从 descriptor+catalog 读取。
- D-34：structured output 用 child-scoped `structured_output` 工具 + 工具描述指令，不引入 DSH 的 scoped prompt section 机制（V1-05 的 section 组装无 per-child 入口）；input 关闭语义保留。

## 6. 设计契约

### 6.1 模块与事件

新增 `src/bookfriend/harness/subagent/`：

- `errors.py`：`SubagentError(code, message)`；codes：`INVALID_AGENT_NAME`、`DUPLICATE_AGENT_NAME`、`DUPLICATE_CHILD`、`ACTIVATION_LIMIT_REACHED`、`DEPTH_EXCEEDED`、`INVALID_DEPTH`、`UNAUTHORIZED`、`NOT_RESUMABLE`、`ACTIVATION_CLOSING`、`INPUT_CLOSED`、`UNKNOWN_PROVIDER`、`UNSUPPORTED_CAPABILITY`、`PERSISTENCE_UNAVAILABLE`、`AGENT_NAME_NOT_FOUND`。
- `names.py`：`ROOT_AGENT_NAME="lead"`、`is_agent_name`、`NameReservations`（已提交 catalog 名字 + in-flight 预留；release 幂等）。
- `types.py`：`SubagentCapacity`、`SubagentStopReason`、`SubagentResult`、`SubagentActivationSpec`、`SubagentActivation`、`SubagentRunInfo`。
- `events.py`：catalog/descriptor/start/end 的构造与校验（接入 `session/events.py` 的 `validate_event` 与 `KNOWN_SESSION_EVENT_TYPES`）。
- `runtime.py`：`SubagentRuntime`（§6.2-6.6）。
- `control.py`：`register_subagent_tools(registry, runtime, *, delegate_name="subagent", provider="spawn")` 与四个控制工具。
- `projection.py`：`SubagentCatalogProjection`、`SubagentRunProjection`、`subagent_registry()`。
- `__init__.py` 导出。

事件形状（全部 log-only，不带 surface）：

```json
// 父 session
{"type":"subagent/catalog","data":{"version":3,"childId":"...","childCreatedAt":123,"mode":"continuable","label":"...","name":"agent-1"}}
// 子 session（建立时一次）
{"type":"subagent/descriptor","data":{"version":3,"mode":"continuable","provider":"spawn|fork","label":"...","agentProvider":"p","agentModel":"m","agentReasoningEffort":"...","persona":"...","toolFilter":{"allow":[],"deny":[]}}}
// 子 session（每次驻留纪元一对）
{"type":"subagent/start","data":{"runId":"...","provider":"spawn|fork","parentSessionId":"...","id":"...","local":true}}
{"type":"subagent/end","data":{"runId":"...","provider":"...","parentSessionId":"...","id":"...","local":true,"stopReason":"completed|aborted|error|max-tokens|refusal","lastAssistantMessage":[{"type":"text","text":"..."}]}}
```

`subagent/end` 可带 `diagnostic`（≤4096 字节）。`subagent/catalog` 只由父写；`descriptor/start/end` 只由子写。所有 fold 忽略 `seq < inheritedEventCount` 的继承事件（fork seed 可能包含父的 catalog）。

### 6.2 activation 状态机

```text
reserve name ──> materialize(reserve slot, create child session+descriptor) ──> create child agent
      └─ 失败: release name/slot，未发布则不写 catalog
create agent ──> append catalog + subagent/start ──> deliver initial prompt ──> accepted=true
accepted ──> watcher: child idle && inbox empty && !closing ──> settle
closing（dispose/interrupt-teardown）──> cancel(parent) ──> whenIdle ──> flush ──> capture
settle ──> remove resident ──> release slot ──> notify parent ──> append subagent/end ──> resolve result
```

- `runId` 每纪元新生成；`dispose()` 幂等且只关闭本纪元。settle 后 `send_message` 触发冷恢复：open(write)（session 层自动补 open-turn closers）→ append 新 `subagent/start` → `loop.resume` → 投递。
- `accepted=false` 的失败纪元不发父通知。
- watcher 与 `send_message`/`interrupt` 共用 per-child 锁：settle 先移除 resident，后来消息走冷恢复，不会把消息投给已销毁 Agent。

### 6.3 容量与深度

- 每 root 一个池：`dict[root_id, set[slot]]`；starting/resident/stopping 占槽；root 不占；`max_active` 调低后 running 可超 limit，只拒绝新启动。释放幂等。
- 深度：`parent_depth = parent.session.header.delegation_depth`；`child_depth = parent_depth + 1`；`child_depth > max_depth` → `DEPTH_EXCEEDED`。子 header 写 `delegationDepth=child_depth`，成为恢复后的单调下限。
- `list_agents` 返回 `{running, limit}`（本树）；root 行固定 `lead`。

### 6.4 结算与通知

- 捕获窗口 = 本纪元事件（`seq >= epoch_start_seq`，fork seed 不计入输出）。输出 = 最后一条非空 `assistant/message` → 累积文本流 → `[]`。
- stop reason：epoch 最后 `turn/end.reason.kind` → `completed|aborted|interrupted→aborted|error|max-tokens|blocked→refusal`；未知/缺失按 `error`（DSH default）；若 dispose 清空了未跑输入（cleared_input）则降级 `aborted`。错误记录附 `diagnostic`（turn/end error 的 code/message，截断 4096）。
- structured：请求 schema 时子 registry 注入 `structured_output` 工具；最终 `tool/result` 成功且参数通过校验才提交；未捕获且 stopReason=completed → `error`；提交后 input 关闭，最终失败则丢弃并重开。
- 通知（仅 accepted && delivery=parent && 父 live && 同 root）：
  - 父 teardown → `parent.inject`；
  - 父 running → `parent.steer`；父 idle → `parent.followup`；
  - 消息 `source={kind:"subagent-settled",form:"notice",summary,stopReason,senderSessionId}`；正文 = 摘要行 + 关闭文本（仅 text block，空则"no closing message"）+ structured/diagnostic；省略关闭文本仅当本纪元最后一次工具调用是直发父的 `send_message` 且其后无新输入被 claim（`user/message` 出现在该调用之后即视为已 claim；对齐 manager.ts:1107-1115）。
- 委派初始 prompt 在 parent delivery 下追加"结果自动送达"指引（continuation-messages.ts:83-96 同义）。

### 6.5 send / interrupt / list / wait

- `send_message(sender, target, content)`：解析名字 → 非自身 → 同树 → 有 resident 则 steer（closing/structured closed 拒收），无 resident 冷恢复后投递；消息带 `source={kind:"agent-message",form:"relay",senderSessionId}` 前缀 "Agent <name> sent a message:"。每次成功 send 重设发送方 activation 的 `omitClosingText = (target 是发送方的直接父)`（发 sibling/其它目标即清除；manager.ts:588-604 同义）。
- `interrupt(target, authority)`：authority = `{"kind":"user"}` 或 caller 是 exact live ancestor（同 root、在 ancestors、非自身）；closing 直接返回；local child `cancel(keep_inbox=True)`，activation 保留，空闲后自然 settle（aborted）。
- `list_agents`：递归父 catalog（continuable 才可操作，external 不在本实现）；状态 running/inactive；catalog 损坏输出 diagnostic 行并停止该分支。
- `wait_agent`：等待父 inbox next-step 出现"该 rootCallId 未见过"的新输入；不消费；10_000–3_600_000ms，默认 30_000；取消感知。

### 6.6 重启恢复

- `recover(root_id)`：递归 catalog，逐个 open(write)（自动关闭 open turn），fold 自己事件；最后一个 `subagent/start` 无配对 `subagent/end` → 追加 `subagent/end{stopReason:"aborted", diagnostic:"orphaned"}`。不创建 live activation。
- 父 turn 取消（`Agent.cancel`）不级联子；`SubagentRuntime.shutdown()`/`dispose_tree(root)` 才级联 dispose。子失败/取消不改变父 turn/end。

### 6.7 代码接缝修改（最小）

- `ToolRunContext` 增加 `agent: Any | None = None`；`ToolPipeline(agent=...)`；`Agent._execute_tools` 传 `agent=self`（对齐 DSH `exec.agent`）。
- `AgentLoop.create/resume(session, options, registry=None)`；`Agent` 持有可选 per-agent registry；`_pre_step`/`_execute_tools` 使用它。`AgentOptions` 增加 `tool_filter: tuple[str,...] | None` 与 `subagent_depth: int | None`，`ToolStep.capture(registry, allow=None)` 过滤 schema 与 dispatch（未知名字 fail-closed）。
- `JsonlSessionPersistence.create(header, seed_events=(), inherited_event_count=...)`：先写 header 再写 seed 行，构造 Session 时带 seed；用于 fork。修正 V1-01 中 create 无法承载 seed 的缺口（register in DECISIONS 备注）。

## 7. 验收标准

1. 并行委派：两个子同时运行，父在子完成前继续走自己的下一步；工具返回立即（<100ms，无 LLM 等待）。
2. 通知：completed/aborted/error/max-tokens/refusal 五种摘要；idle 时 followup 开新 turn、busy 时 steer 在下一步可见、父 dispose 中 inject 不新开 turn。
3. steer/send：运行中 send_message 在子下一步生效；结算后 send_message 冷恢复新 runId 且恢复中断 inbox。
4. interrupt：祖先可停子，非祖先/自身/跨树 `UNAUTHORIZED`；interrupt 后 activation settle 为 aborted，子 session 有 turn/end interrupted。
5. 失败隔离：子 LLM 错误 → 子 stopReason error + 父通知；父 turn/end 仍 completed。
6. 父 turn 取消：父 turn aborted，子继续运行至完成并通知（不误杀）。
7. 容量/深度：第 9 个子 `ACTIVATION_LIMIT_REACHED`；孙代 `DEPTH_EXCEEDED`；重复 child id `DUPLICATE_CHILD`；非法/重复名字 typed error。
8. 重启：kill 运行中的子后 recover → `subagent/end` orphaned；投影显示 aborted；send_message 可恢复并追加新 start/end 对。
9. fork：子 transcript 含父已完成 turn 前缀；`inheritedEventCount` 正确；父后续新事件不进入子历史。
10. structured：合法提交进入结果；未捕获 completed → error；最终失败重开 input。
11. 投影：父 `subagentCatalog` 列直接子；子 `subagentRun` 显示 runId/status/stopReason；默认注册表不含新 key（V1-06 契约不变）。
12. 证据审计 0 漂移、ruff clean、全量测试绿；脚本 demo 落盘 evidence。

## 7b. Conformance seed（C09）

场景：非小说"派一个只读研究子 Agent"。
- fixture：父 session + 两个子 session（spawn/fork），scripted LLM 按 session_id 路由。
- 正向：父并行派两子并继续；子 A completed 通知附输出；子 B 被 interrupt → aborted 通知；父继续完成。
- 反例：① 父 turn 取消不误杀子（子仍 completed）；② 子失败不污染父（父 completed、子 error）；③ 重复 child id → `DUPLICATE_CHILD`；④ 容量/深度 → `ACTIVATION_LIMIT_REACHED` / `DEPTH_EXCEEDED`；⑤ 非祖先 interrupt → `UNAUTHORIZED`。

## 8. 测试计划

- `tests/test_harness_v1_08a_names.py`：名字正则/lead/自动 agent-N/并发预留/重复。
- `tests/test_harness_v1_08a_runtime.py`：spawn/fork、收据、深度/容量、catalog/descriptor/start/end 形状、重复 child、同树校验。
- `tests/test_harness_v1_08a_settlement.py`：五种 stop reason、空输出回退、structured 成功/未捕获/失败重开、通知 idle/busy/teardown、omitClosingText。
- `tests/test_harness_v1_08a_control.py`：send steer/冷恢复、interrupt 权限矩阵、list、wait 超时/新输入、cancel 传播隔离。
- `tests/test_harness_v1_08a_recovery.py`：孤儿标记、恢复后新 runId、fork seed 与 inherited 边界。
- `tests/test_harness_v1_08a_projection.py`：两个投影 fold，默认注册表不变。
- `tests/test_harness_v1_08a_conformance.py`：C09 全场景。
- `tests/test_harness_v1_08a_review_fixes.py`：S7/S8 回归——最后非空消息输出、运行中 steer 存活、dispose completed、恢复空 allow list、最后 `tool/result` outcome、结算后 interrupt no-op、sibling send 清除 omitClosing、claim 后保留关闭文本、未知名字 typed、descriptor 严格 fold。
- 断言审计：禁止 try/except-pass；每个失败路径断言 code；线程用 `when_idle`/Event 有界等待。

## 9. Integration seams

- 消费：V1-01 Session/JSONL、V1-04 AgentLoop/Inbox/tools、V1-06 projection/controller（V1-08b 用）、V1-05 prompt（不新增入口）。
- 暴露：`SubagentRuntime`（start_activation/send_message/interrupt/list_descendants/capacity_of/recover/shutdown）、工具注册函数、两个投影、事件词汇。
- 消费者：`scripts/v1_08a_demo.py`（S9 脚本证明）；V1-08b API/UI；V1-09 JobRegistry 可复用 activation 收据。
- DELETE-LIST：生产 `_run_research()`（agent.py:2031-2095）替换延期 V1-10b（D-31），本阶段不动旧生产路径。

## 10. Event / metric outputs

- durable：`subagent/catalog`（父）、`subagent/descriptor|start|end`（子）；子 inbox 的 `agent/inbox/spliced` 消息带 `source` 归因；父通知同样落 `user/message`（`source.kind=subagent-settled`）。
- 指标（脚本 evidence）：并行委派数、通知种类、interrupt 延迟、冷恢复次数、孤儿标记数、容量拒绝次数。

## 11. 风险与回滚

- 线程 watcher 泄漏：所有 activation 在 settle/dispose 后 join；`shutdown()` 兜底；测试用有界等待。
- 跨进程写竞争：仍是进程内 lease（V1-01 已知缺口），V1-08a 不扩大承诺。
- 冷恢复历史完整性：descriptor fold 校验版本/字段；损坏 → `NOT_RESUMABLE`，不静默重建。
- 回滚：新模块 + 新事件类型；不接线生产；出问题删除 `subagent/` 包与事件注册即可，旧栈无影响。

## 12. Wiki 反哺项

- 09-subagents.md §3 未写明"settle 后 send_message 触发新纪元"的完整因果；本篇补图（§6.2）。
- 09-subagents.md 未覆盖本地实现的 structured output prompt 替代方案；记入 D-34。

## 13. 审查记录

- **Round 1（S7，commit `2c4297d`）**：`blocking_open`。阻塞 4 项——输出折叠取首条 assistant 消息（应取最后非空）、冷恢复纪元不置 `accepted` 导致通知丢失、watcher 与晚到 steer claim 竞争、dispose 无条件置 `cleared_input` 把 completed 降级为 aborted。非阻塞 N1–N8：descriptor 严格 fold、恢复 toolFilter（空 allow/deny）、send 与结算竞争的 lease 错误、omitClosing 残留、structured 取最后 result、interrupt closed、diagnostic 内容、名字路径。全部修复并补 `tests/test_harness_v1_08a_review_fixes.py`。
- **Round 2（S8 复审，工作区）**：`blocking_open`。round-1 N4 仅修一半：`omitClosingText` 只置不清、结算复核未检查发送目标与后续输入 claim（子发 sibling 后回答、或收到父回复后回答，关闭文本会被错误省略并附带虚假"已发送"说明）。修复：每次成功 send 按目标重设标志（仅直接父为真）；`user/message` 出现在最后一次 `tool/call` 之后即视为已 claim（`runtime-context` 除外）。非阻塞：settle 等待超时改为 typed `ACTIVATION_CLOSING`（含 retry 文案，`SETTLE_WAIT_SECONDS` 可测）；补 descriptor/未知名字/超时测试；两个新测试改为显式 `child_id` 预注册脚本以消除驱动线程竞态。
- **Round 3（复审，工作区）**：`zero_blocking`。逐条对照 DSH `manager.ts:1107-1115/588-604` 验证修复等价；08a 32 项测试 ×4 与全量 837 passed 稳定；两个关闭文本测试经变异验证分别钉住各自修复；`ruff check` 通过。残留非阻塞：hook-reject/cancel 窗口不产生 `user/message`（aborted 子关闭文本被省略，仅 cosmetic）、`_settling` 泄漏不可达、capture 重开为防御分支、5s 超时误报可重试。
- **结论**：三轮回审查收敛为 `zero_blocking`；明细见 `V1-08a-review-ledger.json`。

## 14. S6 自审（2026-12-11）

按 DSH 源码逐项检查：

- **序列化形状**：catalog/descriptor 为 version 3；`subagent/start|end` 只含 runInfo(+stopReason/lastAssistantMessage/diagnostic)，与 types.ts:103-132 对齐；descriptor 未知字段拒绝（对齐 descriptor.ts `assertKnownKeys`）；settlement/agent 消息 source 与 continuation-messages.ts:16-37/148-162 同类。
- **生命周期**：name 预留先于任何 await；per-child RLock 保护 deliver/settle；settle 单赢家（`act.closed`），resident 删除在锁内先于槽释放；顺序为 resident→slot→handle dispose→notify→`subagent/end`→close→resolve；`dispose()` 幂等，只关闭本纪元。
- **边界**：start 失败回滚 slot+name，若已发布 start 则补 `subagent/end{error}`；重复 child id 检查 resident+persistence；restore 走 open(write)（session 层先补 open-turn closers）→descriptor 校验→lineage→新 runId；recover 对未配对 start 追加 aborted/orphaned，幂等。
- **错误路径**：depth/capacity/duplicate/name/authority 均 typed；tool 层把 `SubagentError.code` 转成 `ToolRuntimeError.code`；子错误只进自身 turn/end 与通知，不改父 turn/end。
- **锁序**：统一为 act.lock → runtime.lock → session.lock；`wait_for_input` 用独立 Condition，避免与 session 锁反转。
- **已知偏差**（已登记 D-32/D-33/D-34）：structured 工具不自动 conclude turn（无 per-agent post_execute seam；input 在捕获时关闭）；无 maintenance epoch/外部后端；裸名只解析 root 的直接子代。
- **测试断言审计**：008a 测试无 `try/except: pass`、无空断言；线程等待均有 5-8s 上限；唯一 skip 为 live-LLM 门控（全仓 4 skipped）。

