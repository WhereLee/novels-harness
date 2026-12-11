# V1-09 JobRegistry：通用后台执行层

> 阶段：V1-09（S0 拆分裁决 → 09a 运行时核心 / 09b 控制面）。DSH pin `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。
> 计划来源：`docs/开发404.md` §2.10；DSH 行为来源：`docs/dsh-wiki/10-orchestration.md` §1（jobs）+ 源码锚点。

## 1. S0 范围裁决（2026-12-11）

**裁决：拆分为 V1-09a 与 V1-09b，全部原定范围保留。**

- **V1-09a 运行时核心**（本阶段）：job 提交/状态机（running→stopping→completed|killed|failed，first-wins）；持久化（owner session 的 `job/registered`/`job/settled`）；owner fence（live Agent 解析 + `JOB_FOREIGN_SESSION`）；output ring（绝对 UTF-8 字节偏移、live/settled 保留策略、gap 标记、model cursor + result 一次性交付）；pull source pump；cancel/kill；完成/失败/取消通知（去重 + idle wake 预算）；`job_output`/`job_list`/`job_kill` 工具面；并发限制（每 owner 10）；重启恢复（本地适配，见 D-40）；副作用前 flush；脚本消费者证明（`scripts/v1_09a_demo.py`）。
- **V1-09b 控制面**（后续）：`EXTENSIONS.jobs` 落为具体投影 key（`jobCatalog`）+ unary 读端点（list/detail/output）+ `/harness` 页面 jobs 面板 + 真实浏览器证明。满足 404 退出标准"页面关闭再打开能看到 job"。

理由：与 V1-08a/08b 完全同构（运行时 + 控制面分别可审查）；V1-06 的 `extensions.jobs` 明确 owner=V1-09，投影扩展属于控制面而非 registry 本身。生产无既有 job 系统，不涉及 cutover（D-12/D-13 不受影响）。

## 2. 范围

### 2.1 V1-09a

- `JobSpec`：kind（id 前缀）、label、owner?（SessionId，解析为当前 live Agent）、outputLimitBytes?、run(handle)、toolCall?、output?（pull sources）。
- 状态机 + 结算：`running` → 可选 `stopping` → 恰好一个终态；`settle()` 只接受第一次；killed 合并 killReason 进 detail（producer 事实在前）。
- Ring：`append` 按 UTF-8 字节推进 `total`；`trim(cap)` 丢最老整块，单块超 cap 保留 UTF-8 安全尾部并置 `gapBefore`；`readFrom(from)` 返回相交 retained chunks、`next=total`、`lossy`。
- 保留策略：live 256 KiB、settled 16 KiB；结算时 `trim(max(settled, total - modelCursor))`；终态后首次 `read` 交付 producer `result` 一次并把 ring trim 到 settled cap。
- 并发：每 owner 活跃（running/stopping）上限 10 → `JOB_LIMIT_REACHED`。
- Kill：先调用 producer `cancel(reason)`（抛错时生命周期不变），再置 `stopping`、记录 killReason（后写覆盖）、`settleCause=kill`、发 `stopping` 事件；终态 job 返回 `already-finished`。
- Owner dispose（teardown）：批量 cancel（cause=teardown）→ await settled → drop（发 `removed`）；cancel 抛错时 force-fail；服务 dispose 对全部 job 同语义。
- 通知：settled 事件 → teardown/无 owner 跳过；owner 当前 live Agent 的 idle：`followup` 唤醒（可选 `maxConsecutiveWakes` 预算，超预算降级 `inject`）；running：`inject`。通知文本四档（inline 输出+result → 完整摘要 → 截断摘要 → 仅 id 恢复行，逐级按 UTF-8 字节上限）；pending notice 记录 messageId/held；`job_output` 覆盖 pending 时从 inbox 移除。
- 去重：模型自己 `job_kill` 的结算不通知（killedByModel）；被 live wait 收走的结算（awaited）不通知；wait 被用户 steer 释放且读取未提交时暂存结算，读取提交后不重复；读取未提交则补发。
- 工具面：`job_output`（`wait`/`timeout_ms`；wait 默认 30s、上限 600s；用户 steer（next-step user 消息）释放 wait 并标注 `user steered`；超时返回当前状态而非错误）、`job_list`（不消费 cursor/通知）、`job_kill`；`job:jobs` system prompt section（含 retirement 文案）。
- 持久化：owner session append `job/registered`（jobId/owner/kind/label/startedAt/toolCall?）与 `job/settled`（+finishedAt/status/cause/producerReported/detail）；追写失败只 warning，不阻止结算与 waiter 释放；副作用（producer 线程启动、通知投递）前 flush。
- 重启恢复：owner session 有 `job/registered` 无配对 `job/settled` → append `job/settled{status:"failed", cause:"teardown", producerReported:false, diagnostic:"orphaned: no live job after restart"}`（D-40）。

### 2.2 V1-09b（控制面，后续阶段文档补全）

- `EXTENSION_PROJECTION_KEYS` 增加 `jobCatalog`（stateVersion 1），`EXTENSIONS.jobs` 落 keys/viewSchemas/implementedIn；契约 fixture 同步、Python/TS 双侧锁定。
- unary：`GET .../jobs`（调用者可见 JobView 列表）、`GET .../jobs/{id}`（detail）、`GET .../jobs/{id}/output?from=N`（chunks + next + lossy，只读不消费 model cursor）。
- `/harness/:sessionId` 面板：jobs 列表（id/kind/label/status/progress/detail）+ 输出尾部查看；刷新由 `jobCatalog` 投影 patch 驱动，无轮询。
- 真实浏览器证明：页面关闭重开仍见 job；运行中 job 状态由投影恢复；输出读取可用。C10 升级浏览器级。

## 3. 证据映射（DSH pin）

| 语义 | DSH 锚点 |
|---|---|
| JobSpec/owner/controller 模型 | `packages/jobs/jobs/src/types.ts:185-196`；wiki 10 §1.1 |
| start 校验/并发/注册顺序 | `packages/jobs/jobs-local/src/index.ts:217-231/237`；`packages/jobs/jobs-local/src/index.ts:260-380` |
| owner 解析（live Agent）与 fence | `packages/jobs/jobs-local/src/index.ts:376-387/425-429` |
| 默认配置（10/256KiB/16KiB/150ms） | `packages/jobs/jobs-local/src/index.ts:34-44/130-160` |
| 状态机/first-wins/settle | `packages/jobs/jobs/src/view.ts:14-19`；`packages/jobs/jobs-local/src/index.ts:619-654` |
| ring 偏移/裁剪/gap/readFrom | `packages/jobs/jobs-local/src/ring.ts:55-69/76-93/100-112` |
| model cursor/result 一次交付/settled trim | `packages/jobs/jobs-local/src/index.ts:486-498/641-645` |
| 生命周期事件 | `packages/jobs/jobs/src/types.ts:40-51/59-64`；`packages/jobs/jobs-local/src/index.ts:460-474` |
| kill/stopping/removed/dispose | `packages/jobs/jobs-local/src/index.ts:500-520/660-720` |
| wait 超时/中止/awaited | `packages/jobs/jobs-local/src/index.ts:521-560/646-654` |
| pump | `packages/jobs/jobs-local/src/pump.ts:36-52/60-110`；`packages/jobs/jobs/src/types.ts:108-123` |
| 通知投递/预算/inline | `packages/jobs/tool-jobs/src/index.ts:49-66/372-413` |
| 通知去重（killedByModel/awaited/releasedReads） | `packages/jobs/tool-jobs/src/index.ts:415-432` |
| pending notice 撤销 | `packages/jobs/tool-jobs/src/index.ts:527-536` |
| 工具定义（output/list/kill） | `packages/jobs/tool-jobs/src/index.ts:435-610` |
| attachController 门槛 | `packages/jobs/tool-jobs/src/index.ts:313-314` |

## 4. 本地设计（V1-09a）

模块 `src/bookfriend/harness/jobs/`：

- `types.py`：`JobStatus`、`JobSpec`（dataclass；`run(handle) -> JobRun(done, cancel)`）、`JobHandle`（append/update_progress）、`JobView`/`JobChunk`/`JobRead`/`JobSourceRead`/`JobOutputSource`、`JobSettleCause`、`JobError(code)`。
- `ring.py`：`OutputRing`（append/trim/read_from/earliest/total），UTF-8 字节语义；`utf8_tail` 保证不切断多字节字符。
- `registry.py`：`JobRegistry`（线程锁）：
  - `start(spec)`：owner 需 live（宿主注入 resolver）；controller 已 attach；校验 kind/label/outputLimitBytes；并发上限（活跃 + 在途 starting 计数）；id 生成 `<kind>-<hex16>`；`spec.run(handle)` 在 registry 锁外执行（starter 内联 join producer 不会死锁），`state.job` 绑定即提交（staged 写入保留）；store 注册 → append `job/registered` → **flush** → 发 `registered` → 启动 pump（drain 一次）与 producer 线程（`done` 结算 → 等 pump → `settle(producer)`）。
  - `list/get/read/read_at/kill/wait/remove`、`attach_controller/detach`、`dispose_owner/dispose_all`、`recover(session)`。
  - 事件 hub：`subscribe(listener) -> unsubscribe`，listener 收到 `(event, owner_id)`（本地单进程无 scope layer；订阅者按 owner 自行过滤，notifier 只关心 settled/removed）。
- `notify.py`：`JobsNotifier`（等价 tool-jobs 通知器）：settled 订阅、inline/pending/dedupe/预算；`inbox` claim 监听通过 `AgentInbox.set_claim_listener`（新 seam，见 D-42）重置预算；投递用 `Agent.followup/inject`。
- `controls.py`：`register_job_tools(registry, tools, *, notifier, ...)` 注册 `job_output/job_list/job_kill`；`JOBS_PROMPT_TEXT` 常量供宿主拼 system prompt（渲染对齐 DSH：`statusLine`/`(no new output)`/截断后缀）。
- `projection.py`：09b 使用（fold `job/registered|settled` → `jobCatalog`）。

### 4.1 本地适配（决策）

- **D-39 拆分**：同 D-31 先例；09a 脚本证明，09b 投影/API/浏览器证明。
- **D-40 重启恢复**：DSH registry 纯内存、不做恢复；本地在 `recover(owner_session)` 中把无配对 `job/registered` 追加孤儿结算（failed/teardown/diagnostic 前缀 `orphaned:`），满足 404 退出标准"重启后 running job 不静默消失"。投影侧由 09b 的 fold 显示 orphaned。
- **D-41 producer 模型**：Python 线程 + 协作取消（`cancel_event`）；`kill` 先调用 producer cancel，再置 stopping；producer 在 `done` 上报 outcome。pull source 由 pump 线程按 `pump_poll_ms`（默认 150ms）泵入，结算前最后排空一次；跨 source 顺序只保证在 poll 界内（与 DSH 相同）。demo 使用 scripted producer/source。
- **D-42 wake 预算重置 seam**：DSH 监听 `agent/inbox/claimed` 且 `source.kind=="user"`；本地给 `AgentInbox` 增加 `set_claim_listener(cb)`（claim 成功后回调被 claim 消息），notifier 用其重置 `spent_wakes`。`maxConsecutiveWakes` 缺省 = 无预算（与 DSH 缺省一致）。
- **D-43 控制面形态（09b）**：只加 `jobCatalog` 投影 + unary 读（list/detail/output）；不把输出流写入投影（避免无界投影负载）；HTTP 不提供 kill（kill 维持模型工具面，DSH 一致），面板只读。

### 4.2 通知文本（与 DSH 等价）

1. inline：`background job {id} ({kind}: {label首行}) finished {statusLine}. Output:\n{read}`（≤ min(inlineOutputBytes=2048, outputLimitBytes)，且 total ≤ 2048 才尝试读取）。
2. 完整摘要：`background job {id}{detail}. Read its output with job_output.`（≤ outputLimitBytes）。
3. 截断摘要：`{prefix}\n[notice truncated]\nDone; job_output.` 头部保留 detail。
4. 压缩：`{prefix}\nDone; job_output.`；必要时 `background job ended; use job_list for id.`；再退 `job_list`。

`statusLine` 规则：`running`（含 progress）、`stopping`、`completed`（exitCode/detail）、`killed`、`failed`。

## 5. 状态与事件

```
running --kill--> stopping --producer done--> killed|completed|failed
running --producer done--> completed|failed
running/stopping --teardown--> killed|failed（force-fail 兜底）
```

事件：`registered{job}`、`progress{job}`、`output{id,owner?,total}`、`stopping{job}`、`settled{job,cause,awaited}`、`removed{job}`（仅内部订阅者；durable 只写 `job/registered|settled`）。

错误码：`JOB_OWNER_NOT_LIVE`、`JOB_OWNER_REGISTRY_UNAVAILABLE`（宿主未注入 resolver）、`JOB_CONTROLLER_UNAVAILABLE`、`JOB_FOREIGN_SESSION`、`JOB_LIMIT_REACHED`、`JOB_NOT_FOUND`；工具参数错误走 `ToolArgsError`；wait 中止为 `AbortError`（name）。

## 6. 验收（V1-09a）

1. 脚本 demo ≥12 checks：delegation 即返回；输出/进度可读；wait 超时返回 running；kill→stopping→killed、detail 合并原因；teardown 取消；并发上限；owner fence；重启孤儿恢复；通知 idle 唤醒 / busy inject / 预算降级；去重（kill 自身/awaited）；ring 保留与 gap。
2. 全量 pytest / ruff / 证据审计；C10a 通过。
3. 变异检查：first-wins、settle trim、预算降级、去重分支至少各一条测试可判别。

## 7. 测试计划

- `tests/test_harness_v1_09a_ring.py`：UTF-8 偏移、trim、gap、readFrom、单块超 cap 尾部裁剪。
- `tests/test_harness_v1_09a_registry.py`：start 校验/并发/owner fence/live owner、first-wins（teardown 先于 producer）、kill/stopping/already-finished、dispose/removed、wait 超时与中止、read cursor/result 一次、settled trim、recover。
- `tests/test_harness_v1_09a_notify.py`：idle wake/busy inject/预算降级与重置、teardown 跳过、killedByModel/awaited/released-read 去重、pending notice 撤销、inline 四档文本。
- `tests/test_harness_v1_09a_tools.py`：job_output（wait/steer 释放/timeout）、job_list、job_kill、渲染与错误。
- `scripts/v1_09a_demo.py`：scripted producer/source + 12 checks → `V1-09a-demo.json`。

## 8. Seams

- `AgentInbox.set_claim_listener`（D-42）；`JobRegistry.attach_controller`；`Agent` 注入（owner resolver、followup/inject）；`ToolRegistry` 注册。

## 9. 风险

- 线程 producer 与取消竞争：kill 先 cancel 再置 stopping；settle 幂等锁内判定；await done 前不 trim。
- 通知风暴：预算降级 + inject 合并到下一步。
- ring 内存：默认 caps；pump 失败整体降级为 exhausted（不冻结 job）。
- 09b 投影负载：只投影视图（无输出文本），输出走 unary 分页。

## 10. Wiki 反哺

- 11-api-client 投影扩展流程复用 V1-08 记录；本篇补 jobs read 不消费 cursor 的语义（wiki 10 已写，作为证据锚点冗余）。

## 11. 审查记录

三轮回独立子代理审查（ledger 见 `V1-09a-review-ledger.json`）：
- **Round 1**（blocking_open）：2 项阻塞——通知渲染丢弃 `outputLimitBytes`（DSH 的字节上限从不生效，探针 limit=40 仍发 172 字节）与 first-wins 测试快照早于晚到 producer 结算（变异存活）；8 项非阻塞/nit（teardown 无 stopping 事件、`spec.run` 持锁可被 starter join 死锁、settle-trim/pump-final-drain/released∧awaited 未固定、timeout 有限性、文档漂移等）。
- **Round 2**（zero_blocking）：F1-F10 全部关闭/登记，round-1 变异矩阵 a-g 全部 CAUGHT；新发现 N1-N4 竞态——预约提前释放（超限）、start 与 dispose_owner 竞争提交、失败提交锁内 cancel、stopping 可排在 settled 之后；全部修复并以新 pin 固定。
- **Round 3**（zero_blocking）：N1-N6 验证关闭；kill/settle 200 次锤击 0 次序违规、0 重复结算；start-vs-dispose ×25 全部拒绝；R3-F1（N1 测试判别性）与 R3-F2（dispose_all 先快照后置位）修复并变异验证；R3-F3 接受为 nit（force-fail 无 stopping）。

## 12. S6 自审（2026-12-11）

- **状态机**：`_settle` 锁内 first-wins；killed 合并 killReason（producer detail 在前）；teardown 先 cancel 再 stopping，cancel 抛错 force-fail failed/producerReported=false；`dispose_owner` 等待 `job.settled` 后 drop 并发 `removed`。
- **ring 与读取**：UTF-8 字节偏移、整块裁剪、单块超 cap 的 UTF-8 安全尾部 + `gapBefore`；model cursor 只前进、result 仅交付一次；结算 trim 保 `max(settled, total - modelCursor)`，首次终态读取后再降到 settled cap。
- **并发**：append/progress/read/settle/kill 状态变更都持 registry 锁；`kill` 的 producer cancel 在锁外调用（抛错时生命周期不变）；`wait` 以每 waiter 一个 Event + CancelToken 回调，超时返回视图、中止抛 AbortError；结算释放 waiter 后才发事件并携带 awaited。
- **持久化与恢复**：`job/registered|settled` 追加后立即 flush；追写失败只 warning 不阻止结算；`recover` 只扫 inherited 之后的配对，补孤儿结算 failed/teardown/`orphaned:` 前缀。
- **通知**：teardown/无 owner/owner 已离开跳过；inline 读取在结算时消费 cursor 并把 result 带进通知；pending 记录 messageId/held；wake 预算以 claim 监听重置（用户作者消息）；去重覆盖 killedByModel、awaited、released-read 暂存/补发；quiet 模式恒 inject。
- **工具**：job_output 的 wait 以 200ms 切片检查用户 steer，释放即 claim released read 并在读取后 `consume_released`；超时返回运行中状态；pending notice 在读取时从 inbox 移除并拼接 held；body 在 outputLimitBytes 下截断；job_kill 先 note 再 kill（防异线程结算漏网），非 requested 撤销标记；job_list 不消费。
- **已知偏差**（登记 D-39..D-42）：outputLimitBytes 只约束正文（状态行后缀可能超限；本地无 finalizeContent seam）；pending notice 只靠 job_output 撤销（无 session/event 通知回调，已 claim 的 notice 本就不在队列）；wake 预算重置按 claim 时的“用户作者”消息判定（无 source 或 kind=user），与 DSH source.kind===user 等价近似；重启恢复为本地新增语义（DSH 无）；新增本地错误码 JOB_DISPOSED；inline 通知被 claim/记录后 `_pending` 不清理（F8/N5），若之后 job_output 读取会把 held 正文重放一次——与 DSH 的 logged-notice 清理有细微差异，登记不改。

## 13. S8 修复

- F1：通知 fitter 改用原始视图（含 `outputLimitBytes`），`public_job` 只用于模型输出快照。
- F2：first-wins 测试等待 `late_done` 后断言恰好一条 `job/settled`。
- F3：teardown 在状态锁内发 `stopping`；N4 同锁发布防 settled 先行。
- F4/N1/N3：`spec.run` 与失败路径 `cancel` 在锁外执行；预约（starting）跨提交保留，容量按活跃+在途计数。
- N2/R3-F2：`dispose_owner` 退役 owner（WeakSet），提交复核 live；`dispose_all` 先置 `_disposed` 再快照。
- F5/F6/F7/R3-F1：settle-trim、pump 最终 drain、released∧awaited、预约跨提交/dispose 先置位均有可判别测试（变异 CAUGHT）。
- F9：`timeout_ms` 要求有限正数。F10/N6：API 文案与 evidence 锚点修正（teardown 660-731、dedupe 346-355/415-432）。
- F8/N5：claimed/logged notice 的 `_pending` 残留按文档化偏差接受（§12）。
- R3-F3：force-fail teardown 不发 stopping，接受为 nit（次序不变量仍成立）。

## 14. Conformance seed（C10a）

场景：非小说"全章统计长任务"的模块级 job 生命周期。
- 正向：start→progress/output→wait 超时→完成通知（idle 唤醒）→job_output 读取 result 一次；kill→stopping→killed；teardown→取消；重启→orphaned。
- 反例：跨 owner 读取/控制 `JOB_FOREIGN_SESSION`；11 个并发 `JOB_LIMIT_REACHED`；kill 已终态 `already-finished`；producer done 拒绝 → failed + producerReported=false；ring 超 cap → lossy/gapBefore；预算耗尽 → inject 不唤醒。
