# V1-04：AgentLoop

> 状态：S2 设计已落盘 2026-12-11。DSH pin：`da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。
> 证据：`docs/harness-v1/V1-04-evidence.json`。规范来源：`docs/开发404.md` §2.5、§5、§9。

## 1. 目标

把 V1-01 事件内核、V1-02a/02b LLM runtime、V1-03 tool runtime 接成一条真实可运行的 agent 主干：

- turn/step 状态机与 live driver：内部 phase `idle | maintenance | running`，对外 `idle | running`；
- durable inbox（`agent/inbox/spliced`）：`next-turn` / `next-step`，claim / returnClaims / followup / steer / inject / wakeDriver / keepInbox；
- cancel cause（user/parent/hook/disposed）与 `aborted + cause` 收尾；
- `AgentHandle`（owner dispose）与 `when_idle`；
- 多步工具调用；工具产生的 `additionalContexts` 进入 next-step；`concludesTurn` 结束 turn；
- 删除 `max_steps=12` 硬上限，改为命名、可配置、可观测的 token/时间预算（D-05）；
- durable 落账：`llm/retry`、`llm/retry-started`、`assistant/message`、`assistant/attempt`、`tool/call`、`tool/result`、`approval/asked`、`approval/decided`；
- checkpoint 屏障：模型请求首 chunk 前、顶层工具 body 前、每个 step 前 flush（D-14）；
- 补 D-03：工具 identity 在 dispatch 时复查；step 声明快照。
- system prompt 只调用 V1-05 将提供的组装 seam；V1-04 不实现 section/waterfall。
- 一次真实问题穿过新 loop + tools；至少一个非小说 smoke fixture 跑通同一 loop。

## 2. 非目标

- 不实现 prompt section scope/order/waterfall、token meter、compaction（V1-05）；
- 不实现 projections/API/stream 传输（V1-06）、前端（V1-07）；
- 不实现 subagent activation（V1-08）、JobRegistry（V1-09）；
- 不迁移/删除旧栈（V1-10b）；本阶段不修改 `agent.py` / `server.py` 现有路径；
- 不做审批 UI/策略扩展；只做 durable 审计对与 fail-closed 语义；
- 不引入 SQLite/多进程 lease；
- 不改 DSH pin，不重开 D-04（WebSocket mux 归 V1-06/07）。

## 3. Wiki 主张（初始可信度）

| 页面 | 主张 | 可信度 | 处理 |
|---|---|---|---|
| 05-agent-loop.md | phase 三态；status 只有 idle/running，maintenance 显示 idle | 高（源码直引） | 直接采用 |
| 05-agent-loop.md | inbox 两队列；followup/steer/inject 组合；waking-after-abort 改投 next-turn | 高 | 直接采用 |
| 05-agent-loop.md | claim：next-step 全取 + next-turn 取一条；turn/end 结算 claim | 高 | 直接采用 |
| 05-agent-loop.md | turn/start 先于 claim；reject→blocked；首步空→completed | 高 | 直接采用 |
| 05-agent-loop.md | step 异常补 synthetic tool/result 后写 step/end；max-tokens sticky | 高 | 直接采用 |
| 05-agent-loop.md | 每步从 surface 重建 request；pre-step waterfall | 高 | 采用“重建”，waterfall 留 seam |
| 06-tools.md | tool/call 先于 prepare；result 引用 call seq；abort 补 synthetic result | 高 | 直接采用 |
| 06-tools.md | ToolStep 按对象身份声明；dispatch 前复查 source registry | 高 | 直接采用 |
| 06-tools.md | additionalContexts / concludesTurn 属执行结果 | 高 | 采用，扩展 V1-03 结果类型与 batch 钩子 |
| 12-llm-streaming.md | 每次 attempt 重新 prepare；失败先 attempt 再 request-error；abort 前缀规则 | 高 | 直接采用 |
| 12-llm-streaming.md | llm/retry 在等待前写，retry-started 在等待后写 | 高 | 直接采用 |
| 13-security-runtime.md | approval 成对、turn-enclosed、词表 allowed-once/rejected/cancelled/unavailable | 高 | 直接采用 |
| 05/06/12 | checkpoint 在模型请求、顶层工具 body、pre-step 前 flush | 高 | 直接采用 |

## 4. DSH 源码证据（写死 pin）

| path:line | 片段/说明 |
|---|---|
| `packages/core/agent-loop/src/agent.ts:52-62` | Phase 三态联合 |
| `agent.ts:154-166` | status 只暴露 idle/running；setPhase 仅变化时 emit |
| `agent.ts:168-187` | send/followup/steer/inject 与 waking-after-abort 改投 |
| `agent.ts:189-199` | cancel 清 inbox + finally abort |
| `agent.ts:232-254` | wakeDriver latch / 启动 kick |
| `agent.ts:286-311` | preStep：claim→selection→ToolStep.capture→assemble→waterfall |
| `agent.ts:314-328` | turn/start 在 claim 前 |
| `agent.ts:329-346` | reject→blocked；首步空→completed |
| `agent.ts:347-376` | step/start、ToolCallRecovery、step/end finally |
| `agent.ts:377-384` | max-tokens sticky + turn-stopping |
| `agent.ts:385-421` | aborted/error、returnClaims、turn/end、下一 turn |
| `agent.ts:423-459` | 每次 attempt 重新 prepareRequest |
| `agent.ts:482-521` | interrupted prefix 与 attempt settlement |
| `agent.ts:523-545` | attempt 先写，再 request-error waterfall |
| `agent.ts:548-586` | assistant/message、工具批次、additionalContexts、concluded |
| `packages/core/agent-loop/src/inbox.ts:101-118` | claim.pending 投影规则 |
| `inbox.ts:164-180` | returnClaims / restoreInterrupted |
| `inbox.ts:201-207` | claim 取整个 next-step + 一条 next-turn |
| `packages/core/tools/src/batch.ts:243-265` | tool/call、tool/result + sourceEventSeqs |
| `batch.ts:271-280` | aborted-before-dispatch synthetic result |
| `packages/core/tools/src/step.ts:30-46` | ToolStep.capture / declares 身份比较 |
| `packages/core/tools/src/pipeline.ts:125-145` | dispatch 前 source registry 身份复查 |
| `packages/core/tools/src/contracts.ts:445-470` | additionalContexts / concludesTurn |
| `packages/session/session-checkpoint-policy/src/index.ts:63-82` | 三处 checkpoint |
| `packages/llm/llm-retry/src/types.ts:16-48` | llm/retry、llm/retry-started payload |
| `packages/interaction/user-approval/src/types.ts:32-59` | approval 词表与成对语义 |
| `user-approval/src/index.ts:243-261` | asked → decide → decided，turn-enclosed |
| `packages/core/session/src/known-event-types.ts:48-49` | retry 事件已登记 |

## 5. 与 wiki 的差异（已登记 DECISIONS）

| ID | 差异 | 裁决 |
|---|---|---|
| D-03 | V1-03 registry 扁平、无身份复查 | V1-04 在 dispatch 前复查 source registry；step 声明冻结 |
| D-05 | 无 step 硬上限 | 删除 `max_steps`；预算命名可观测（D-19） |
| D-14 | checkpoint 无 owner | V1-04 在模型请求/工具 body/pre-step 前 flush |
| D-17 | DSH 异步 driver；本项目 Python 同步 + 线程 | 线程化 driver，接口语义对齐，不引入 asyncio |
| D-18 | DSH 无跨 provider fallback 事件 | 显式 route plan 继续；fallback 只由 request/header 变化与 assistant/attempt 可观测，不新增事件 |
| D-19 | DSH 预算不是独立终止 kind | token/时间预算触发 `aborted + hook(reason)`，reason 可观测 |
| D-20 | 项目消息无 `id` 字段 | inbox/用户消息增加顶层 `id`；模型请求转换忽略该字段 |
| D-21 | G1 snippet 判定 | 新 Evidence 块首+末行判定；legacy wiki 沿用既有 verifier 契约，四类计数全 0（详见 DECISIONS） |

## 6. 设计契约

### 6.1 模块布局

```text
src/bookfriend/harness/agent/
  __init__.py      # 公开 API
  errors.py        # AgentError / AgentCancelled / AgentDisposed / AgentBudgetExceeded
  types.py         # AgentStatus, AgentOptions, CancelCause, TurnEndReason, PreStepDecision
  inbox.py         # InboxProjection + AgentInbox（durable splices）
  prompt.py        # PromptAssembler Protocol + StaticSystemPrompt（V1-05 替换）
  stream.py        # AssistantStreamAttempt（live frames + durable settlement）
  tool_step.py     # ToolStep（step 声明快照）
  loop.py          # Agent, AgentHandle, AgentLoop（driver/threading）
```

依赖方向：`agent → session / llm / tools`；session/llm/tools 不得 import agent；core 不 import novel 类型。

### 6.2 新增/扩展 durable 事件

加入 `KNOWN_SESSION_EVENT_TYPES` 并写校验：

```json
// agent/inbox/spliced（非 surface）
{"target":"next-turn|next-step","start":0,"removedCount":1,
 "inserted":[{"role":"user","id":"...","content":[...]}],"outcome":"canceled"?}

// llm/retry（非 surface）
{"retryId":"...","turn":1,"step":1,"provider":"...","mode":"normal",
 "policyKey":"...","retry":1,"maxRetries":5,"delayMs":500,
 "failure":{"message":"...","code":"..."}}

// llm/retry-started
{"retryId":"...","turn":1,"step":1,"retry":1}

// approval/asked / approval/decided（非 surface，成对，turn 内）
{"id":"...","toolName":"...","callId":"...","reason":"..."}
{"id":"...","outcome":"allowed-once|rejected|cancelled|unavailable"}
```

`user/message` 允许顶层 `id`；`llm` 请求转换忽略非 role/content 字段。

### 6.3 Phase 与公开状态

- 内部 `Phase = idle(last_turn) | maintenance(token,last_turn,wake_requested) | running(token,turn,step,wake_requested)`；
- `status`：maintenance 返回 `idle`；
- `set_phase` 仅在公开状态变化时触发 `status_listeners`（V1-06 消费）。

### 6.4 Inbox

- 状态由 `agent/inbox/spliced` 折叠：
  - `step/start` 清 `claim.pending`；
  - `turn/end` 在 `interrupted` 时保留 pending 为 interrupted，否则丢弃；
  - `session/end-seed{inherited:true}` 清 claim；
- `claim(target, turn)`：整个 next-step + （target=next-turn 时）一条 next-turn；返回消息记录；
- `return_claims()`：在 turn/end 前把 pending 放回 next-turn 队首并去重；
- `restore_interrupted()`：resume 时恢复；
- `clear()`：先 next-step 后 next-turn，`claim_discarded=True`，outcome=canceled；
- 消息 `id` 在两队列内全局唯一，重复即拒绝（`splice` 预检 + 折叠复查）；
- 线程模型：`Session.append/append_events` 持可重入锁串行化；`AgentInbox` 复合读改写持 inbox 锁 + session 锁，caller `send/steer` 与 driver 的 claim/splice 可并发。

### 6.5 turn/step 状态机

```text
driver.kick():
  while run_turn(): pass
run_turn():
  turn = last_turn + 1; append turn/start
  target = next-turn; turn_ends = None
  loop:
    claimed = pre_step(target, {turn, step})
    if reject: turn_ends=blocked; break(no step)
    if turn_ends and claimed empty: break
    if step==0 and claimed empty: turn_ends=completed; break(no model)
    append step/start
    recovery = ToolCallRecovery()
    try: step_end = run_step(claimed)
    except: append recovery.results(); raise
    finally: append step/end
    if turn_ends is None or turn_ends != max-tokens: turn_ends = step_end
    if turn_ends and next_step empty: run turn_stopping hook
    if turn_ends and next_step empty: break
    target = next-step
  catch: aborted+cause | error(failure|UNKNOWN)
         return_claims()
  finally: append turn/end(reason)
  if inbox.has_pending: reset step/token; return True
  return False
```

- `pre_step`：checkpoint(flush) → claim → pre_step hook（默认 enter）→ ToolStep.capture → prompt_assembler.assemble → 注入 runtime context（V1-04 为空）。
- `run_step`：
  1. 每次 attempt 重新 `prepare_call`（provider/model 固定，controls 可来自上次 header）；
  2. 写 `request/header`（initial/resume/change）与 `request/context`（变化时）→ flush（checkpoint）→ dispatch；
  3. 首次 attempt 写 system/message（如有变化）与 claimed user/message；retry 只写 system 重建（V1-04 为空）；
  4. `derive_messages()` 重建请求；Start Fallback/Retry executor；
  5. 消费 frames：`RetrySchedule`→append llm/retry；`RetryStarted`→append llm/retry-started；`AttemptChunk`→live frame 回调；`AttemptEnd`→settle；
  6. Success：append assistant/message（`source.replayState` 原样落账）；max-tokens→`{max-tokens}`；无 tool-call→`{completed}`；否则执行工具批次：tool/call→（checkpoint）→dispatch→tool/result（引用 call seq）→additionalContexts 进 next-step→concluded ? completed : None；
  7. Failure：append assistant/attempt，继续（executor 决定 retry/fallback）；耗尽→raise LlmError；
  8. Aborted：有可见前缀→assistant/message(interrupted)（含 replayState）+ usage/stream；否则 assistant/attempt；raise AgentCancelled。
- `turn_stopping_hook(session, turn)`：`turn_ends` 且 next-step 为空时调用一次；hook 写入 next-step 后重新检查，若有消息则继续 step。
- 不设 step 硬上限；终止只来自 completed/max-tokens/blocked/error/aborted + inbox 排空 + 预算取消。

### 6.6 Prompt seam（V1-05 承接）

```python
class PromptAssembler(Protocol):
    def assemble(self, *, session, turn, step, tools) -> PromptAssembly: ...
# PromptAssembly: system_messages: list[dict]; changed: bool
```

V1-04 默认 `StaticSystemPrompt(text)`：首次 step 写一条 `system/message`；文本变化时追加新的 `system/message`。不实现 section/order/waterfall。

### 6.7 工具批次（扩展 V1-03）

- `ToolResult` 增加 `additional_contexts: tuple[dict,...]`、`concludes_turn: bool`；
- `ToolPipeline` 增加：
  - `source_registry`：dispatch 前 `get(name) is captured_definition` 复查，否则 UNKNOWN_TOOL；
  - `post_execute(execution, result) -> PostToolDecision(additional_contexts, concludes_turn)`；
  - `approval_audit`：`asked(tool, call, reason)->id` / `decided(id, outcome)`，成对、turn-enclosed；审计失败 fail-closed；
- `execute_tool_batch` 增加可选钩子（默认 None，保持 V1-03 行为）：
  - `on_start(call) -> None`：prepare 之前（含 unknown/denied/abort skipped）；异常视为致命批次错误，不伪造未配对结果；
  - `before_dispatch()`：dispatch body 之前 flush；
  - `on_settle(result)`：按模型顺序提交后；
- 并行只允许 `concurrency_safe(args) is True`；exclusive 形成屏障；abort 时未启动调用补 synthetic 结果，保证配对；已预取（已写 tool/call）的屏障调用在 abort 中不重复 `on_start`；
- 屏障候选在 start 前用 `execution_mode_for(call)` 重新分类，非 parallel 直接留给下一轮（不写 tool/call、不 prepare），使 tool/call 与结果顺序对齐 DSH `fillPool`；
- `on_settle`/durable 写失败视为致命步骤错误（上抛），不再转成工具结果；崩溃恢复用 `session.append` 按数据+source seqs 重写，不假设预分配 seq；恢复写自身失败时聚合为 `AgentStepRecoveryError`，原始 step error 作为 `__cause__` 与消息首项（对齐 `agent.ts:369-371`）。

### 6.8 取消与预算

- `CancelCause(kind: user|parent|hook|disposed, reason?)`；
- `cancel(cause, keep_inbox=False)`：清 inbox（可保留）→ abort 当前 token；idle 时只清队列；
- `turn/end.reason = {kind:"aborted", reason:{kind, reason?}}`；
- `AgentOptions`：
  - `max_tokens`（单请求）、`turn_time_budget_s`、`turn_token_budget`、`max_parallel_tools`、`tool_timeout_default_s`（可选）；
  - 超时/超 token → `cancel(hook, reason="turn-time-budget"|"turn-token-budget")`，可观测；
  - 预算不再有 step 数硬上限。

### 6.9 生命周期

```python
class AgentHandle:
    agent: Agent
    def dispose(self) -> None: ...  # cancel(disposed, keep_inbox=False), join driver, release session ownership if owned
class AgentLoop:
    def create(...) -> AgentHandle
    def resume(handle: SessionHandle, ...) -> AgentHandle  # restore_interrupted()
```

- `Agent.send/followup/steer/inject`：写 inbox splice；wake 时若 idle 启动 driver 线程；
- `when_idle()`：等待当前 activity（跟随替代工作）；
- `run_maintenance(job)`：仅 idle；期间 status=idle，结束后若 wake_requested 且有 pending 再唤醒；
- dispose 后拒绝新 send。

### 6.10 Checkpoint

- `_step` 在首个 LLM chunk 前 `session.flush()`（在 request/header/context 落账之后、adapter dispatch 之前）；
- 工具批次 `before_dispatch` 调 `session.flush()`；flush 失败 → 不执行工具 body，返回结构化失败（fail-closed）；
- 每个 `pre_step` 入口 `session.flush()`；失败 → turn 结构化 error，不 claim、不请求；
- `turn/end` 不 await flush（与 DSH 一致），由 checkpoint 保证请求前持久。
- `request/header` 每个 loop 实例首请求必写：session 已有 header → reason=`resume`，否则 `initial`；后续变化为 `change`。`series`（surface generation 变化，DSH `startsSeries`）归 V1-05。

## 7. 验收标准

1. 一次 turn 内可多次“查证/读原文/再回答”；工具 additionalContexts 在下一步可见；
2. 取消（user/hook/disposed）、重试、继续语义确定；turn/end 结构化；
3. 不依赖旧 `TurnRuntime`；所有模型可见事实都是带 seq 的事件；
4. 删除 step 硬上限；token/时间预算可配置且 reason 可观测；
5. durable 事件齐全且顺序正确：turn/start → step/start → tool/call → tool/result → assistant/message → step/end → turn/end；retry/approval 成对；
6. checkpoint 在请求前/工具 body 前生效；flush 失败不派发；
7. 一条真实问题穿过新 loop + tools（V1-04 的 G5 最小证明）；
8. 非小说 smoke fixture 跑通同一 loop。

## 7b. Conformance seed（C05）

| 场景 | DSH 锚点 | 测试（`tests/test_harness_v1_04_*.py`） |
|---|---|---|
| turn/step 状态机 + inbox claim/return | agent.ts:314-421；inbox.ts:101-207 | `test_harness_v1_04_agent.py::test_inbox_claim_returns_and_interrupted_restore`、`test_turn_completes_without_tools_and_writes_bounded_events` |
| steer/inject 在 step 边界消费 | agent.ts:168-187、377-384 | `test_steer_is_consumed_at_the_next_step_boundary` |
| cancel cause 与 aborted 收尾 | agent.ts:189-199、385-421 | `test_cancel_mid_stream_settles_interrupted_prefix_and_aborted_turn`、`test_cancel_during_tool_body_pairs_aborted_result` |
| maintenance/wakeDriver latch | agent.ts:200-254 | `test_maintenance_latches_wake_until_maintenance_ends` |
| 结构化 turn/end | agent.ts:385-414 | `test_turn_completes_without_tools_and_writes_bounded_events` |
| 无 step 硬上限（预算终止） | D-05/D-19 | `test_no_step_hard_limit`、`test_token_budget_aborts_with_named_hook_reason` |
| 非小说 smoke 多步问答 | CONFORMANCE-SEEDS C05 | `test_harness_v1_04_nonfiction_smoke.py::test_nonfiction_smoke_multi_step_question` |
| 反例：open turn crash 修复 | repair.ts:53-98 | `test_resume_restores_interrupted_claim_into_next_turn` |
| 反例：重复 claim / abort 后 latched wake | inbox.ts；agent.ts:232-254 | `test_inbox_claim_returns_and_interrupted_restore`、`test_maintenance_latches_wake_until_maintenance_ends` |
| 反例：max-tokens sticky | agent.ts:377-384 | `test_max_tokens_is_sticky_at_turn_end` |
| 反例：工具源被替换后 dispatch | batch.ts:243-280 | `test_dispatch_identity_recheck_after_source_replacement` |
| 反例：审批审计写失败 | user-approval/index.ts:243-261 | `test_approval_audit_failure_is_fail_closed` |
| 反例：abort 时屏障候选已预取（不重复 tool/call） | batch.ts:186-201 | `test_harness_v1_04_review_fixes.py::test_cancel_with_prefetched_barrier_keeps_one_call_per_id` |
| 反例：并发 append 与 steer（seq/id 不丢） | D-22 | `test_session_appends_are_serialized_across_threads`、`test_concurrent_steer_messages_survive_the_running_turn` |
| replayState 落账与重建 | agent.ts:548-565 | `test_replay_state_is_persisted_and_rehydrated` |
| 反例：pre-step / request / tool checkpoint 失败 | checkpoint-policy/index.ts:79-82 | `test_pre_step_checkpoint_failure_blocks_the_model_call`、`test_request_checkpoint_failure_blocks_adapter_dispatch`、`test_tool_checkpoint_failure_skips_the_body` |
| 反例：inbox 跨队列重复 id | inbox.ts:51-57 | `test_inbox_rejects_duplicate_ids_across_queues` |
| resume 首请求 header anchor | agent.ts:657-664 | `test_first_request_after_resume_logs_resume_anchor` |
| turn-stopping hook 追加 step | agent.ts:377-383 | `test_turn_stopping_hook_can_steer_another_step` |
| 反例：取消不当作 error；on_start 失败不造未配对结果 | agent.ts:271-283 | `test_user_cancel_is_not_reported_as_driver_error`、`test_batch_start_failure_is_fatal_not_unpaired_result` |
| 屏障候选在并行结果后启动（DSH 顺序） | batch.ts:186-201 | `test_barrier_candidate_starts_after_parallel_results` |
| 反例：恢复写在 review 期间插入并发写 | agent.ts:363-368 | `test_recovery_append_survives_an_intervening_write` |
| 反例：恢复写自身失败仍保留原始 step error | agent.ts:369-371 | `test_double_recovery_failure_keeps_step_error_primary` |

## 8. 测试计划

- 单元：inbox 投影/claim/return/clear；phase 状态；cancel cause；budget；ToolStep 声明；approval 审计对；retry 事件顺序；assistant settlement（success/failure/aborted prefix）；tool 配对与 additionalContexts。
- 集成：FakeLlm（脚本化流）+ FakeTool，多步；retry/fallback 脚本；cancel 中途；resume open turn；checkpoint flush 失败。
- Conformance：C05 场景 + 反例。
- 真实 smoke：`RUN_LIVE_LLM=1` 才跑，默认 skip；记录 provider/model/结果/错误，不记录 key/signature/prompt。
- 回归：`pytest tests -q`、`ruff check src tests`、断言审计（无空断言/`assert True`）。

## 9. Integration seams

- 暴露：`AgentLoop.create/resume`、`AgentHandle`、`Agent.send/followup/steer/inject/cancel/when_idle/run_maintenance`、`PromptAssembler`、`ToolStep`；
- 消费：`Session.append/derive_messages/flush`、`LlmRuntime.prepare_call`、`FallbackExecutor/RetryExecutor`、`ToolPipeline/execute_tool_batch`、`ToolCallRecovery`；
- 消费者：V1-05（prompt/compaction 调用 loop）、V1-06（session controller 调 Agent）、V1-08（subagent 复用 loop）；V1-04 自身用 fake driver + smoke 证明被消费。

## 10. Event / metric outputs

- durable：`turn/start|end`、`step/start|end`、`agent/inbox/spliced`、`system/message`、`user/message`、`assistant/message|attempt`、`tool/call|result`、`request/header|context`、`llm/retry|retry-started`、`approval/asked|decided`；
- 指标（可观测）：turn 数、step 数、tool 调用数/时长、retry 次数/delay、token 用量、预算触发、cancel cause；
- live 帧：assistant stream 帧（attemptId/revision/index/time），供 V1-06 投影。

## 11. 风险与回滚

- 线程化 driver 的竞态：phase 锁 + 单 driver 不足以保护 session 日志；`Session` append 与 `AgentInbox` 复合读改写分别加边界锁（D-22），并以 4×200 append 与并发 steer 测试覆盖。
- 事件词汇扩展导致旧日志读取失败：新类型全部加入 `KNOWN_SESSION_EVENT_TYPES`，旧日志不受影响；读取未知 required 事件仍 fail-closed。
- 工具批次钩子改变 V1-03 行为：默认 None 保持原语义，全量回归；`on_start` 异常按致命错误上抛（不再伪造未配对结果）。
- 回滚：新增模块与事件可独立回退；不触碰生产路径；旧栈仍可运行。

## 12. Wiki 反哺项

- 05-agent-loop.md §3.3 对 claim/pending 的描述与源码一致，无需改；
- 05-agent-loop.md 未写“inbox 双队列 id 唯一”与“interrupted settle 也带 replayState”；反哺时补 `inbox.ts:45-57`、`agent.ts:487-501`；
- 04-persistence.md/13-security-runtime.md 未写 pre-step flush；反哺时补 `session-checkpoint-policy/src/index.ts:63-82`；
- 06-tools.md 未展开 approval 审计与 `sourceEventSeqs`（已由本 V1 补证），反哺时在 06 增加“durable 审计对在 user-approval 包”的指针；
- 12-llm-streaming.md 未覆盖 `llm/fallback`（DSH 不存在），保持不写；
- 13-security-runtime.md 补充“approval 必须 turn-enclosed”的源码锚点（本 V1 已用）。

## 13. 审查记录

| round | reviewer | findings | verdict |
|---|---|---|---|
| 1 | independent-subagent | B1 abort 时预取屏障调用重复写 tool/call；B2 Session/inbox 并发 append 丢 seq；B3 replayState 未写入 durable assistant/message；N1 pre-step checkpoint 缺失；N2 跨队列重复 id；N3 resume header anchor 不可达；N4 turn-stopping 缺失；N5 disposed latch 失效；N6 取消误报 error / on_start 失败造未配对结果 | blocking_open |
| 1→2 | implementer | B1/B2/B3 修复并新增 counterexample 测试；N1–N6 全部修复（除 N3 `series` 交由 V1-05，见 D-24）；全量 676 passed | 已复审 |
| 2 | independent-subagent | 9 项全部 fixed_verified；新增 R1 恢复写与并发写竞态、R2 屏障预取顺序偏差（均 non-blocking） | zero_blocking |
| 2→3 | implementer | R1 改为按数据 append + 反例测试；R2 改为 start 前 `execution_mode_for` 分类；全量 678 passed | 已复审 |
| 3 | independent-subagent | R1/R2 均 fixed_verified（含隔离回退反例）；新增 R3 双重恢复故障掩盖原始错误、R4 gate 计数滞后（均 non-blocking） | zero_blocking |
| 3→4 | implementer | R3 聚合原始错误（DSH agent.ts:369-371）并补测试；R4 刷新 G2/G3 计数；全量 679 passed | 已收敛 |

## 14. S6 自审（2026-12-11）

按 DSH 源码逐项检查：

| 检查项 | 结论 |
|---|---|
| 序列化形状 | `turn/start|end`、`step/start|end`、`assistant/message|attempt`、`tool/call|result`、`request/header|context` 均通过 `Session.append` 校验；`assistant/attempt` 不伪造 surface；`tool/result` 引用 call seq。 |
| 生命周期 | phase 三态 + 单 driver 线程；dispose 先 cancel 再 join；wake 在 maintenance/aborted 上 latch。 |
| inbox | claim 整个 next-step + 一条 next-turn；`turn/end` 结算 pending；`interrupted` 保留并可由 `resume` 恢复；`clear` 置 `claim_discarded`。 |
| 取消 | cause 映射 user/parent/hook/disposed；流末取消由 `RetryExecutor` 的 StopIteration 分支转 aborted；有可见前缀写 interrupted assistant/message。 |
| 工具配对 | prepare 前写 `tool/call`；settle 按模型顺序写 `tool/result`；abort/unknown 也配对；`additionalContexts` 进 next-step；`concludesTurn` 结束 turn。 |
| 审批 | asked/decided 同 id、turn 内成对；审计失败 fail-closed（`APPROVAL_UNAVAILABLE`）；词表 `allowed-once/rejected/cancelled/unavailable`。 |
| checkpoint | pre-step 入口、attempt（header 后 dispatch 前）、工具 body 前均 flush；flush 失败不 claim/不请求/不执行 body。 |
| 并发 | Session append 串行化；inbox 复合读改写持 inbox+session 锁；并发 steer 与 append 测试保 seq/id 不丢。 |
| replay | success 与 interrupted 的 `message.source.replayState` 均为 `{response, blocks}`；请求侧原样重建，adapter 以 Mapping 读取。 |
| 重试 | `llm/retry` 在等待前、`llm/retry-started` 在等待后；每次 attempt 重新 `prepare_call`；`assistant/attempt` 逐次落账。 |
| 身份复查 | dispatch 前 source registry 仍须返回 prepare 捕获的同一对象，否则 `UNKNOWN_TOOL`；step 声明冻结。 |
| 预算 | 删除 step 硬上限；token 预算在 usage 后检查，时间预算由 Timer 直接取消；reason 为 `hook + turn-*-budget`。 |
| 测试缺口 | 已覆盖：turn/step、steer 边界、cancel、retry、approval、unknown/abort pairing、maintenance、resume、预算、无 step 上限、非小说 smoke、并发、checkpoint 失败、replay、turn-stopping。 |
| 已知非阻塞 | D-18 无 fallback 专用事件；D-21 legacy wiki 判定；D-24 `series` 归 V1-05；assistant 流不保存 tool-call delta（内容块已保存）；无 approval provider 时不写审计对。 |

