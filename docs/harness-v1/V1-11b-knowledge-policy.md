# V1-11b：knowledge 路径迁移到 harness policy 与 DELETE-LIST 清零

> 状态：已完成（2026-12-12，S12 停下）。Round 3 zero_blocking；Round 4 用户复审后修复 usage 合并（[U4-1]，`bd5d431`）。证据在 `bd5d431` 干净树重生成；gate 由 `scripts/v1_11b_gate.py` 在 S12 收尾树干净生成（见 `V1-11b-gate.json`）。阶段范围见 STATE.json 的 `stages.V1-11b`（S0 裁决，2026-12-12）。DSH pin：`da0d9842537f4ce472691d53ad9467eaa5a0b0a8`（0.2.3-alpha.4）。

## 1. 目标

1. knowledge 探针任务（select-prior / eval）的执行从 `BookFriendAgent` 迁到 harness `AgentLoop` + domain pack 工具策略（knowledge policy），使 harness 成为唯一生产 agent 事实源；consolidate 仍走 `LibrarianRunner`（旧实现即客户端直连、无 agent 循环，不在本次迁移范围）。
2. `?async=1` 的知识 job 从 server 内存 `_jobs/_submit_job/knowledge_job` 迁到 harness `JobRegistry`（unowned + book scope），端点与负载保持旧契约（legacy `/legacy` 知识面板以 2s 轮询消费）。
3. 删除 `src/bookfriend/agent.py` 与其专属测试；关闭 D-57、D-65；`DELETE-LIST.md` 全部清零。

## 2. 非目标

- 不改聊天链路（`BookSessionRuntime`、projection、mux）；不改 librarian/probe judge 的算法；不新增前端知识 UI；不引入多实例持久化语义（知识 job 与旧实现一致，重启即失，`JobRegistry` unowned 不写 durable 事件，见 §10）。
- 不迁移 `verify.py/claims.py/context.py` 的公共能力：`context.py` 仍被 `/api/health` 使用；`verify.py/claims.py` 若仅被 `agent.py` 引用则随 agent.py 删除（以实际 import 检查为准）。

## 3. Wiki 主张

| 页面 | 主张 | 初始可信度 |
|---|---|---|
| 06-tools.md | 工具策略以 allow/deny 继承执行：allow 只保留声明项，deny 移除且兜底覆盖 | 高（已在 V1-10a 核验） |
| 10-orchestration.md | `JobSpec.owner` 可选；unowned job 对任意 caller 可见；终态恰一个（completed/killed/failed） | 高（已在 V1-09a/b 核验） |
| 05-agent-loop.md | `followup` = next-turn + wake；idle 状态即一轮结束 | 高（已在 V1-04 核验） |

## 4. DSH 源码证据

| path | line | 片段/说明 |
|---|---|---|
| `packages/core/tools/src/index.ts` | 269-291 | allow/deny 继承执行，deny 兜底；knowledge policy 的 tool_filter 语义基线 |
| `packages/jobs/jobs/src/types.ts` | 185-196 | `JobSpec.owner` 可选；unowned job 对任意 caller；book-scoped 知识 job 的依据 |
| `packages/jobs/jobs/src/view.ts` | 14-19 | job 状态 running → 可选 stopping → 恰一个终态；legacy job 负载映射依据 |
| `packages/core/agent-loop/src/agent.ts` | 168-187 | followup=next-turn+wake、steer/inject 语义；探针一问一答的基元 |
| `packages/core/agent-loop/src/agent.ts` | 154-166 | AgentStatus 仅 idle/running，when_idle 即一轮收尾；探针同步等待依据 |

## 5. 与 wiki / 既有实现的差异（登记 DECISIONS）

- **D-93（新增）knowledge 运行策略与 job 映射**：
  - 探针为无人值守一次性运行：工具策略为 allow 集，deny `ask_user`、`update_reading_profile`、`research`；`web_search` 仅在 host 可用时允许。理由：无人值守时 ask 会挂起、profile 写入是未审计副作用、research 需要子代理树；旧实现把 ask 计为失败、profile 可被探针改写，属已登记风险。
  - 每个探针使用独立 ephemeral Session（不跨探针复用对话），避免条件评分相互污染；旧实现同一 agent 连续 `run_question` 会有上下文残留。
  - 预算只保留 `turn_time_budget_s`（沿用 `BOOKFRIEND_TIME_BUDGET_S`）；不迁移 `max_steps/max_tool_calls` 旧挫断（DSH 无步数硬上限，D-05）。
  - 探针结果映射：turn 完成/`max-tokens`（截断但已有答案）→`ok`；abort/取消/时间预算→`cancelled`；error→`failed`；答案命中旧 `_REFUSAL_MARKERS` 时按旧语义置 `failed`（不迁移一次 refusal 重试）；`usage` 输出完整 legacy 8 键（`prompt_tokens/completion_tokens/reasoning_tokens/cached_tokens/cache_miss_tokens/llm_calls/tool_calls/web_calls`，含 0 值）；`Usage` 累计的循环外调用（web 等）与事件折叠量逐字段相加后再算 `cache_miss`（R4 修复，见 §6.1）。
  - knowledge async job 使用 `JobRegistry` unowned 作业并携带 `scope={"bookId": ...}`；端点返回 legacy 负载：`completed→succeeded`、`failed→failed`、其余 `running`，`result` 为 JSON 字符串解析后的 dict。
- **D-57/D-65 关闭**：agent.py 删除后 `BookFriendAgent` 不再存在；knowledge job 不再有 server 内存状态机。

## 6. 设计契约

### 6.1 新模块 `src/bookfriend/harness/knowledge/`

> 分层修订（S3 实测）：core harness 纯净守卫禁止 `bookfriend.harness` import app/domain 层，因此组合 BookTools/novel pack/system prompt 的 runner 落在 `src/bookfriend/app/probe.py`；`harness/knowledge/` 只保留 core 的 `policy.py`、`jobs.py`、`ProbeAnswer`/`ProbeAgent`/事件折叠。对外 API 名称不变（`HarnessProbeRunner`/`build_probe_factory`/`knowledge_tool_filter`/`KnowledgeJobs`）。

- `policy.py`
  - `KNOWLEDGE_DENY = ("ask_user", "update_reading_profile", "research")`
  - `knowledge_tool_filter(names: Iterable[str]) -> tuple[str, ...]`：从注册集减去 deny（allow 继承语义）。
- `probe.py`
  - `ProbeAnswer` dataclass：`status/answer/tool_trace/usage/elapsed_ms`（与 evaluation/prior 读取的属性一致，替代 `QuestionResult`）。
  - `HarnessProbeRunner(harness, record, prior_text, prior_id)`：
    - `run_question(question)`：构造 ephemeral `Session`（`SessionHeader(id="probe-<uuid>", cwd=record.root, metadata={"bookId": id})`，`sink=None`）；装配 `BookTools` + novel `DomainPackRegistry.mount` → `ToolRegistry/SystemPrompt`，system section 使用与聊天一致的 `build_book_system_text(record)`（从 `BookSessionRuntime._system_text` 抽出为共享函数，聊天行为字节不变）；
    - `AgentOptions(provider/model/temperature/max_tokens/turn_time_budget_s/route_plan, tool_filter=knowledge_tool_filter(...))`；`AgentLoop.create` → `followup(new_user_message(question))` → `when_idle()`；`prior_id` 仅记录在 runner 上，旧 agent 的 trace 归因字段不迁移；
    - 折叠本轮事件：answer=最后一条非空 `assistant/message` 的文本（与旧 finalize 取最终回答一致，不做跨消息拼接；空答案置 failed）；tool_trace=`tool/call`(name/args)+`tool/result`(observation)；fold 只产出循环内总量——`usage.inputTokens/outputTokens/cacheReadTokens/reasoningTokens` 映射 legacy 键、`llm_calls`=assistant/message 事件数（无论 provider 是否返回 usage，对齐旧 `Usage.add`）、`tool_calls`=tool/call 事件数（含被拒绝/未知工具尝试；旧值只计已执行调用，属已登记差异）；最终 usage = `Usage.as_dict()`（循环外 web/辅助 LLM 累计，含 `web_calls`）与 fold 总量**逐字段相加**，`cache_miss_tokens` 按合并后的 prompt−cached 重算（R4 修复：此前 update 覆盖会丢失 web 用量）；status 由 `turn/end.reason.kind` 映射（completed/max-tokens→ok、abort/cancelled→cancelled、error→failed，空答案或 refusal 文本→failed）；
    - `run_question` 在 finally 内 `agent.dispose()` 并卸载 pack/system section；runner 本身不持有可 dispose 的 agent，可复用（每次 fresh session）。
- `jobs.py`
  - `KnowledgeJobs(registry: JobRegistry)`：
    - `submit(kind, book_id, label, work) -> str`：`JobSpec(kind, label, scope={"bookId": book_id}, run=_producer)`；producer 起线程执行 `work()`，`done` future 置 `JobOutcome(status="completed", result=json.dumps(dict))`；异常置 `failed` + `detail[:300]`；`cancel` 为 no-op（旧 job 不可取消，保持契约）；
    - `poll(book_id, job_id) -> dict`：`registry.get(job_id)` → legacy 负载 `{job_id, book_id, kind, status, result, error, created_at, finished_at}`；`completed→succeeded`、`failed/killed→failed`、其余 `running`；非本 book 抛 `KeyError`。
    - 保留边界：`KnowledgeJobs(retain=50)` 在每次提交后按最旧优先移除已结算 job（等价旧 `MAX_JOBS=50`），不驱逐仍在运行的 job；非预期异常写 `log.exception` 后再截断 detail。

### 6.2 JobSpec/JobView 扩展（向后兼容）

- `JobSpec.scope: Mapping[str, Any] | None = None`；`_TrackedJob.scope`；`JobView.scope` 并在 `to_dict()` 输出；owner job 的 durable `job/registered|settled` 记录同样携带 scope。缺省 None 不改变现有序列化。

### 6.3 改动点

- `app/runtime.py`：抽出 `build_book_system_text(record)` 供聊天与探针共用；`ProductionHarness` 增加 `self.jobs = JobRegistry(max_concurrent_per_owner=…)` 并在 server 启动时 `attach_controller()`（unowned knowledge jobs 需要 controller 在位）；`BOOKFRIEND_JOB_LIMIT` 默认 64（旧实现无显式并发上限，只保留 50 条已结算 job），`max(1, _env_int(...))` 防止 0/负值/非数字破坏启动。
- `server.py`：
  - `_make_agent` → `_make_probe_runner`（使用 `production_harness.llm/route_plan/temperature/max_tokens/time_budget_s`）；
  - `_submit_job/_jobs/_jobs_lock/prune/MAX_JOBS/knowledge_job` 旧实现删除，改由 `production_harness.jobs` + `KnowledgeJobs`；
  - 三个 `?async=1` 端点保持 409 busy 语义（`_begin_knowledge_run`），job 结束时 `_end_knowledge_run`；
  - `GET /api/books/{id}/knowledge/jobs/{job_id}` 返回 legacy 负载（旧前端不改）。
- `evaluation.py/prior_selection.py`：`BookFriendAgent` 类型与 import 换成 `ProbeAgent` Protocol；CLI `main()` 的 factory 改为 `HarnessProbeRunner`（模型/provider 走 harness LlmRuntime/RoutePlan）。
- 删除：`src/bookfriend/agent.py`；其专属测试（`test_agent_internals/test_agent_guards/test_claims/test_evidence/test_generic/test_no_tool_request/test_python_java_fixes/test_quotes/test_reader/test_compaction` 等按 import 实测清单）；`scripts/v1_10b_shadow.py`（一次性证据脚本，不能 import 已删模块）；**删除后实测无生产 import 的 `src/bookfriend/claims.py`/`verify.py` 及其剩余专项测试**（`test_claims_rules/test_verify`）；`test_evaluation/test_prior_selection/test_context_budget` 中的 `QuestionResult` 引用改为 `ProbeAnswer`/本地 stub。`evidence.py` 仍被 `app/citations.py`/`app/legacy.py` 消费，新增 `tests/test_evidence.py` 补回被删专项测试的覆盖面。
- DELETE-LIST：V1-09 行（`_jobs/_submit_job/knowledge_job`）标记完成；D-57/D-65 行更新关闭；"已完成 V1 的删除状态" 增补 V1-11b。

## 7. 验收标准

- 全量 pytest / ruff / vitest / build 绿；无 `BookFriendAgent`/`bookfriend.agent` 引用。
- knowledge 三任务在 sync 与 async 模式下产出相同 report 结构（`EvalReport`/`SelectionReport`/`LibrarianResult` 字段不变，落盘不变）。
- async job 端点返回 legacy 负载；成功/失败/未知/跨 book 语义与旧实现一致。
- 探针策略：deny 集不进入 `AgentOptions.tool_filter`；若模型仍请求 denied 工具，调用以 `UNKNOWN_TOOL` 错误回喂且不执行；deny 路径有反例测试。
- 反例：探针模型请求 `ask_user` 时不得挂起（工具不可见/拒绝），runner 仍返回终态。
- 非小说 fixture：knowledge 探针在 smoke 书（机械钟表史）上跑通一问一答（脚本消费者）。
- G5 接线：server 端点 + CLI 两个消费者均走 harness runner。

## 8. 测试计划

- 单元：`tests/test_harness_v1_11b_probe.py`（ScriptedAdapter：纯文本答案、真实工具 trace/observation、失败/空答案/refusal→failed、时间预算 abort→cancelled、max-tokens→ok、deny 工具不可见且未过滤前已挂载、异常路径保留部分 trace/usage、cache_miss/reasoning usage、CLI dry-run 接线）。
- job：`tests/test_harness_v1_11b_jobs.py`（submit/poll completed、失败 detail 截断、跨 book KeyError、controller 未 attach 错误、scope 仅非 None 输出、retain=50 边界、registry-friendly `JOB_LIMIT_REACHED`）；`tests/test_server.py`（async legacy 负载、409 忙、HTTP 429 映射、HTTPException detail、submit 失败释放忙标志、created_at 一致、非消费双 poll、runner 接线）；`test_evaluation_cli_wires_harness_factory`（evaluation CLI factory）。
- 回归：`tests/test_evaluation.py`、`tests/test_prior_selection.py`（FakeAgent 换 ProbeAnswer）、`tests/test_server.py`（monkeypatch runner 的最小 server 测试仍过）。
- conformance：C13 增加 `tests/test_harness_v1_11b_*.py` 模式；`CONFORMANCE-SEEDS.md` C13 描述更新。
- lint/build：`ruff check src tests`、`npm run build`（web 无改动亦跑）。

## 9. Integration seams

- 暴露：`build_book_system_text(record)`（app）、`HarnessProbeRunner`（`bookfriend.app.probe`）、`knowledge_tool_filter`、`KnowledgeJobs`、`JobSpec.scope`。
- 消费：`server.py` knowledge 端点、`evaluation.py`、`prior_selection.py`、`ProductionHarness.jobs`。
- 不消费：chat `BookSessionRuntime` 保持原装配（仅改为调用共享 system-text 函数）。

## 10. Event / metric outputs

- 探针不写 durable 事件（ephemeral session，sink=None）；usage 汇总进 `eval_report.json`/`prior_selection.json` 的既有字段。
- knowledge job 为 unowned registry 作业：不产生 `job/registered|settled` durable 事件（与旧内存 job 一致）；`JobRegistry` 的 progress/status 仅在进程内可见。

## 11. 风险与回滚

- 风险：探针提示词/工具集差异导致评分漂移。缓解：`build_book_system_text` 抽出前后聊天 prompt 字节一致；工具 allow 集与原 `_make_agent` 的 knowledge 探针配置对齐（deny 集外全部保留）；不迁移步数硬上限，time budget 承担上限。
- 已登记差异（D-93 修订）：旧 `BookFriendAgent` 的 quote 校验/read-hint 覆盖/tool_mode 门控/refusal 重试属于聊天质量护栏（D-52 质量重写 owner 仍是聊天路径），knowledge 探针只迁移终态语义（refusal→failed、max-tokens→ok）；新探针 prompt 额外包含 novel domain section（harness 生产装配），因此评定的是 harness 生产行为，跨执行器分数不承诺逐题相同。
- 回滚：`git revert` 本阶段提交；知识任务端点契约不变，回滚仅影响执行器与 job 存储。

## 12. Wiki 反哺项

- `06-tools.md`：补充"allow/deny 用于无人值守后台任务"的落地案例。
- `10-orchestration.md`：补充 unowned + scope 的 book-scoped job 用法。

## 13. 审查记录

### S6 自审（2026-12-12，commit 232842a）

- 序列化形状：`JobView.to_dict()` 仅在非 None 时输出 scope，旧 job 负载完全未变；payload 键集合与旧实现逐一对照（job_id/book_id/kind/status/result/error/created_at/finished_at），HTTPException→`KnowledgeJobError` 保留 `detail[:300]`，非预期异常保留 `type: message[:300]`。
- 生命周期：probe 每问一个 ephemeral Session（sink 不落盘），`finally` dispose agent 并卸载 pack/system section；CLI 在 `finally` 关闭 `ProductionHarness`；job producer 线程自我结算，registry controller 未 attach 时提交显式报错。
- 边界：工具 allow 集减去 deny；模型仍请求 denied 工具时 core pipeline 以 `unknown tool` 回喂、不执行、不挂起（反例测试）；跨 book poll 抛 KeyError、未知 job 由 registry 抛 JobError，端点统一 404。
- 错误路径：turn/end reason completed/aborted/cancelled/error 分别映射 ok/cancelled/failed；无 turn/end 默认 failed；runner 内部异常转 failed 并保留 trace。
- 分层：core 纯净守卫（`test_core_harness_does_not_import_domain_types`）要求 runner 组合层落在 `app/probe.py`；已在 §6.1 记录修订。

### S7/S8 独立审查

三轮独立子代理审查（两 lane：job/server parity + probe/lifecycle → job/server verification + probe semantics verification → final adversarial verification + acceptance contract audit），账本见 `V1-11b-review-ledger.json`。

- **Round 1**（实现 232842a）：blocking 2 项——unowned 知识 job 无上限保留（R1A-1）、max-tokens 终态误判 failed（R1B-1）与 refusal 未按旧语义置 failed（R1B-2）；minor/nit 11 项（busy 标志泄漏、limit 默认/钳制、traceback 丢失、死代码、payload 键集/created_at/scope 测试缺口等）。修复 dc282d6/7ccdd5b。
- **Round 2**（实现 dc282d6）：blocking 1 项——submit 通用失败分支未测（R2A-1）；minor 11 项（limit=0 崩溃回归、prune 同毫秒 tie/自驱逐、retain<=0、cache_miss 死键、异常路径部分折叠、空答案→failed、文档偏差登记等）。修复 aa2d690。
- **Round 3**（实现 687ba58）：两 lane 均 **zero_blocking**；minor/nit 10 项（usage 8 键零值补齐、编号行引用定位测试、running job 保留反例、末条非空答案折叠/负 cache-miss 钳制、vitest 证据刷新、sync/async 结构一致性测试、wiki/文档口径）。修复 de6cbd1/35237fc/403a887，S10 关闭文档门。

**终审结论：zero_blocking。** 证据在 `35237fc` 干净树重生成：822 passed/4 skipped、ruff 干净、C01–C13 15/15（C13 34 tests、C08 vitest 72）、17/17 E2E、recovery 22/22、性能 3 采样达标、`audit_evidence` 1390 检查 0 问题。

### S12 后 Round 4（用户复审，2026-12-12）

用户对完成声明做复审，报 blocking 2 项、minor 3 项，账本见 Round 4：

- **U4-1 blocking usage 合并丢量**：`tokens.update(totals)` 覆盖 `Usage.as_dict()`，web/辅助 LLM 的 token 与 `llm_calls` 被丢弃。修复 `bd5d431`：逐字段相加、`cache_miss` 按合并值重算、`web_calls` 保留，新测试钉住 10/5 + 100/20 → 110/25。
- **U4-2 blocking 完成状态未闭合**：STATE 停在 S11/in_progress 且 last_commit 落后、阶段文档头部仍是 S2、gate command 不可复现且 dirty=true。修复：STATE 推进 S12/complete（last_commit=`bd5d431`）、文档头部改为完成态、gate 改由 `scripts/v1_11b_gate.py` 在干净树重生成（dirty=false/dirtyCode=false）。
- U4-3/4/5 minor：`llm_calls` 按 assistant 消息计（无 usage 也计，对齐旧 `Usage.add`）、一致性测试改为双路径真实执行 `EvalRunner`、gate provenance 可复现并区分 dirty/dirtyCode。

修复后终态证据（`bd5d431` 干净树）：823 passed/4 skipped、ruff 干净、C01–C13 15/15（C13 35、C08 72）、17/17 E2E、recovery 22/22、性能 3 采样达标（含 live first token）、`audit_evidence` 0 问题。
