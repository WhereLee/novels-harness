# 差异裁决登记（DECISIONS）

> 本文件是 `docs/开发404.md` 的强制产物。每条"项目做法与 DSH 源码不同"都必须在此登记。
>
> 规则：DSH 源码是事实来源；差异可以接受，但必须有 DSH 证据、理由、owner、日期、承接 V1。无承接 V1 的差异不得进入完成判定。
>
> 状态：`accepted`（已裁决）/ `must_fix`（开工前或阶段内必须修）/ `pending`（S0 需用户裁决）。

| ID | 主题 | DSH 事实（源码） | 项目裁决 | 理由 | Owner | 日期 | 承接 V1 | 状态 |
|---|---|---|---|---|---|---|---|---|
| D-01 | LLM fallback | DSH 无自动跨 provider failover；step 准备后 provider/model 固定（`agent-loop/src/agent.ts:617-621`） | V1-02a 采用显式 route plan + 首内容前切换，不自动 failover | 项目需要第二模型容灾；已有界且首内容后不切换 | 已完成 | 2026-12-11 | V1-02a | accepted |
| D-02 | lease | DSH 跨进程 flock + named semaphore、无 expiry（`session-persistence-jsonl/src/lease.ts:1-20`） | V1-01 单进程 `InProcessLeaseManager`，接口位保留 | 单进程部署；SaaS seam 后置 | 已完成 | 2026-12-11 | V1-01 | accepted |
| D-03 | registry 形态 | DSH 有 scope/restriction/shadow、ToolStep 身份快照（`core/tools/src/index.ts:305-321`、`step.ts:30-46`） | V1-03 扁平 registry 是已知简化，不再作为最终形态 | 必须先补身份复查与 scope，才能进 V1-04 | V1-04 | 2026-12-11 | V1-04 | must_fix |
| D-04 | 流协议 | DSH 不用 SSE：单 WebSocket mux + `open/item/end/cancel`、generation、seq 缺口 repair、higher-seq-wins（`api/gateway/src/stream-protocol.ts:7-17/235-258`、`journal-stream.ts:277-330`、`snapshot-stream.ts:67-84`） | **用户已选 B**：放弃 SSE + Last-Event-ID，改用单 WebSocket mux，实现 DSH 的 generation / seq repair / accept-before-replace / higher-seq-wins 语义 | 以 DSH 行为一致性为目标；SSE 的 turn-local 裸 seq 无法表达代次作废与缺口修复，长期多会话/多标签会漏或重复事件。接受 V1-06/07 范围变重、浏览器传输层重写的代价 | 用户 | 2026-12-11 | V1-06/07 | accepted |
| D-05 | step limit | DSH 无 step 数硬上限，靠 completed/max-tokens/aborted/error/blocked + inbox 排空（`agent-loop/src/agent.ts:332-384`） | 删除 `max_steps=12`，改为命名、可配置、可观测的 token/时间预算 | 硬上限是项目分叉，不是 DSH 语义 | V1-04 | 2026-12-11 | V1-04 | must_fix |
| D-06 | compaction 简化 | DSH 有 `compaction/start` durable 锁、shadow price、shrink、stability、三条触发（`compaction/src/region.ts:183-252`） | V1-05 必须实现事务性 compaction，不接受"只做 surface replace 原语" | 原语不等于 compaction；否则并发与坏历史无保护 | V1-05 | 2026-12-11 | V1-05 | must_fix |
| D-07 | presentation | DSH `presentCall/presentResult` 是 card intent，`meta` 落 durable record（`core/tools/src/presentation.ts:42-46`、`session/types.ts:367-377`） | V1-03 计算 view 但 `to_record()` 丢失；必须在 V1-06 接入 record 与 UI | 否则 card 层是死代码，replay 无法重建 | V1-06 | 2026-12-11 | V1-06 | must_fix |
| D-08 | 安全后置 | DSH 稳定产品只有 `owner` principal；sandbox/preset/scope 不是安全边界（`typert/protocol/src/types.ts:450-461`、`02-composition.md:1186-1191`） | 完整审批/沙箱/多租户后置；V1-06 预留 principal/resource seam | 单用户单进程下照搬是过度设计，但 seam 不预留会返工 | V1-06 | 2026-12-11 | V1-06 | accepted |
| D-09 | composition | DSH Cordis/plugin tree/profile/bundle/patch 是受信代码加载机制（`vendor/loader/src/config/entry.ts:104-112`） | 明确不做；替代 seam = V1-10a 的 domain pack registry | 避免把 composition 误当安全边界；domain 仍需挂载点 | V1-10a | 2026-12-11 | V1-10a | accepted |
| D-10 | SQLite / 跨进程 | DSH SQLite 有 trigger 级 append-only、共享 Segment fork、group commit（`session-persistence-sqlite/src/v3.sql:88-98`） | V1 阶段只做 JSONL + 单进程；SQLite/跨进程 lease 后置 | 单进程目标下可接受；V1-11 并发验收只覆盖单进程 | 已完成 | 2026-12-11 | V1 之后 | accepted |
| D-11 | V1 编号 | 项目 wiki 结论：先 subagent、后通用 job（`16:328`、`17:250`）；DSH subagent notice 不经 jobs（`subagent/manager.ts:1324-1339`） | 对调：V1-08 = Subagent activation，V1-09 = JobRegistry；历史文档旧编号见 HISTORY.md | 消除假依赖，避免 P0 子 Agent 生命周期被 job 阻塞 | 已修订 | 2026-12-11 | V1-08/09 | accepted |
| D-12 | 双轨清理 | ADR-003/008 要求每阶段删除清单、双写有截止（`18-decisions.md:104-142/324-362`） | 原 V1 无删除 owner；修订后写入 DELETE-LIST.md，V1-10b 承接 cutover | 新骨架已写、旧骨架仍收功能是当前最大架构风险 | V1-10b | 2026-12-11 | V1-10b | must_fix |
| D-13 | 数据迁移 | wiki 要求影子写 + shadow-diff 逐项关闭（`17-migration-saas.md:88/204-208`） | 原 404 的"双写"只是审查记录双写；修订后 V1-10b 承接数据影子写 | 无对照就没有 parity 保证 | V1-10b | 2026-12-11 | V1-10b | must_fix |
| D-14 | checkpoint | DSH 在模型请求/顶层工具 body 前强制 flush（`session-checkpoint-policy/src/index.ts:29-38/63-82`） | 原 V1 无 owner；修订后 V1-04 承接 | 崩溃后 tool 配对与 step 不可恢复 | V1-04 | 2026-12-11 | V1-04 | must_fix |
| D-15 | conformance 时机 | wiki 逐阶段验收（`17-migration-saas.md:446-454`）；行为一致而非代码相似（`16:556-564`） | 原计划只在 V1-11 做；修订后每 V1 一个 conformance seed，V1-11 只做全量矩阵 | 差异堆到最后返工成本最高；非小说 smoke 前移到 V1-10a | 已修订 | 2026-12-11 | 全部 V1 | accepted |
| D-16 | 旧 LLM/工具栈 | `tools.py:394-404` if/else、`novel_harness/llm.py` 旧客户端仍在生产路径 | 与 404:30 "旧 Phase 1/2 已删除"表述冲突；由 V1-10a/10b 迁移并删除 | 双写会让 harness 永远无法成为唯一事实源 | V1-10a/10b | 2026-12-11 | V1-10a/10b | must_fix |
| D-17 | driver 运行模型 | DSH driver 基于 async/AbortSignal（`agent.ts:271-284`） | V1-04 用同步 Python + 单 driver 线程；token/phase 语义对齐，不引入 asyncio | 与现有 Python 内核一致；竞态由 phase 锁 + 单 driver 约束 | V1-04 | 2026-12-11 | V1-04 | accepted |
| D-18 | fallback 可观测 | DSH 无跨 provider fallback 事件 | 保留显式 route plan；fallback 只通过 `request/header` 变化与 `assistant/attempt` 可观测，不新增事件 | 避免发明 DSH 不存在的 durable 词汇 | V1-04 | 2026-12-11 | V1-04/06 | accepted |
| D-19 | 预算终止 | DSH 终止为 completed/max-tokens/aborted/error/blocked；无独立预算 kind | token/时间预算触发 `aborted + hook(reason="turn-token-budget"|"turn-time-budget")` | 不新增 turn/end kind；reason 可观测、可配置 | V1-04 | 2026-12-11 | V1-04 | accepted |
| D-20 | 用户消息 id | DSH `UserMessage` 自带 `id`；项目 llm `UserMessage` 无 id | 在 session 记录层给 user 消息加顶层 `id`；请求转换忽略非 role/content 字段 | inbox 去重与 claim 需要稳定身份；不改变 llm 类型 | V1-04 | 2026-12-11 | V1-04 | accepted |
| D-21 | G1 snippet 判定 | 404 §5.2 要求 Evidence 块首行与末行都落在引用区间 | V1-04 起新增 Evidence 块执行首+末行判定；`docs/dsh-wiki` 与已完成 V1-01~03 页面沿用项目既有 verifier 契约（至少一条实质行在区间内） | 历史 wiki 有 52 个含省略/摘要行的块，逐条重写会把 V1 预算耗在线号漂移；已用 `scripts/patch_evidence_ranges.py` 扩宽 40 个漂移区间，并由 `scripts/audit_evidence.py` 扫描两目录，四类计数全 0 | V1-11 全量矩阵时统一收紧 | 2026-12-11 | V1-04 起 | accepted |
| D-22 | 并发写边界 | DSH 单线程 async，session append 与 inbox splice 无锁（`agent-loop/src/agent.ts:271-284`、`inbox.ts:101-207`） | Python 线程模型下：`Session.append/append_events` 持可重入锁；`AgentInbox` 复合读改写持 inbox 锁 + session 锁；driver 与 caller `send/steer` 可并发 | 独立审查复现了 4 线程 append 产生重复 seq 与 inbox 丢失；仅在 DSH 无锁处加边界锁，不改变事件语义 | V1-04 | 2026-12-11 | V1-04 | must_fix |
| D-23 | replayState 形状 | DSH 把 `live.replayState` 放进 `message.source`（`agent.ts:548-565`，含 interrupted settle） | durable 记录中 `message.source.replayState` 存 JSON `{response, blocks}`；`request_message` 原样重建为 `ModelMessageSource`，Messages adapter 以 Mapping 读取（`messages_replay.ts:53-118`） | ReplayEnvelope 是传输层 dataclass，不能直接过 `freeze_json`；记录形态与 V1-02b adapter 契约一致 | V1-04 | 2026-12-11 | V1-04 | must_fix |
| D-24 | header `series` | DSH 用 `surface.contentGeneration` 与 pre-step `startsRequestSeries` 产生 `request/header{reason:"series"}`（`agent.ts:644-655`） | V1-04 只实现 `initial/resume/change`；`series` 由 V1-05 在 surface 代次/compaction 落地时补齐（owner V1-05，V1-05 退出前关闭） | V1-04 的 SessionSurface 尚无 generation；缺失只影响 header 观测，不影响请求内容 | V1-05 | 2026-12-11 | V1-05 | accepted |
