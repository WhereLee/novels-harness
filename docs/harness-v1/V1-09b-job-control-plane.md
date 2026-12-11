# V1-09b 后台任务控制面（jobCatalog 投影 + unary 读 + Web 面板）设计

> 阶段：V1-09b（S0 拆分裁决见 STATE.json scope_rulings / D-39）。依赖 V1-09a、V1-06、V1-07。
> DSH pin：`da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。证据：`V1-09b-evidence.json`。

## 1. 目标

把 V1-09a 的 JobRegistry 暴露为可观察、可操作的控制面，补齐 404 §2.10 的界面退出标准：

1. `jobCatalog` 投影：从会话日志的 durable `job/registered` / `job/settled` 折叠出本会话的任务名册（first-wins），注册为 `EXTENSIONS.jobs` stateVersion 1；页面重开、服务重启后列表仍可见（重启后 running job 由恢复逻辑写成 failed/orphaned 结算）。
2. unary 读端点：`GET jobs`（live 注册表 + durable 投影合并名册，支持 status 过滤）、`GET jobs/{id}`（detail）、`GET jobs/{id}/output?from=N`（非消费读取 output ring）。人工 kill：`POST jobs/{id}/kill`（reason 固定 `cancelled by the user`，非模型 kill，完成通知仍送达 owner）。
3. web-next `/harness/:sessionId` 新增后台任务面板：名册（状态/进度/label/kind）、过滤（全部/进行中/已结束）、输出查看（unary 读取 + 手动刷新）、两击确认的 kill 按钮；名册更新由投影推送（registered/settled）驱动 + 动作后单次刷新，无轮询。
4. 脚本 demo（TestClient，进程内）+ 真实浏览器接线证明（G5），C10 从运行时升级为浏览器级。

## 2. 非目标

- 不改 V1-09a 运行时语义（状态机、ring、通知、恢复）；不替换生产 `_run_research()`（→ V1-10b）；不改旧 `server.py` / `agent.py`。
- 不做输出/进度的流式订阅（DSH `job.follow` 的双向流）；本仓库以 unary 读 + 投影推送等价表达（D-39 已裁决「unary 读」）。
- 不做前端轮询；不做 DSH 的 panel slot 系统，以 `/harness` 页面右侧栏第二面板等价表达（同 D-37 先例）。
- 不做跨进程 / external backend（D-32）；不做 job 分页（ring 保留上限已约束体积）。

## 3. S0 范围裁决（D-39 复述）

| 原 V1-09 完整范围项 | 本阶段处理 |
|---|---|
| job 提交/状态机、owner fence、output ring、cancel/kill、通知去重/唤醒预算、并发限制、重启恢复、flush | V1-09a 已完成，本阶段不改 |
| list/filter/detail | 本阶段：jobCatalog 投影 + `GET jobs`（status 过滤）+ `GET jobs/{id}` |
| 页面关闭再打开能看到 job | 本阶段：投影从 durable 事件重建 + 浏览器证明（reload 后仍在） |
| 服务重启后 running job 不静默消失 | V1-09a 恢复写 orphaned 结算；本阶段投影呈现（脚本证明） |
| 取消能真正停止 | V1-09a kill；本阶段人工 kill 端点 + 面板按钮（浏览器证明） |
| 完成通知不靠前端轮询 | V1-09a 模型通知；本阶段名册推送同样不轮询（投影 patch） |
| 输出不无限增长 | V1-09a ring 上限；本阶段 unary 读受 `earliest/total` 约束 |

**S3 确认**：按用户持续授权（40 轮连续执行，除 Gate NO-GO、连续两轮阻塞、改变已裁决范围外不停），本阶段范围与退出标准在此复述后连续执行，不另行等待。

## 4. Wiki / DSH 源码证据（pin da0d9842，明细见 evidence JSON）

| 主张 | 锚点 |
|---|---|
| Session panel 的 background-jobs section（order 300，子代理 200 之后）读 jobs 服务快照，无自带传输状态 | `packages/client/ui-jobs/src/client/index.ts:93-114` |
| 名册 = 本会话自己的 + 全部 unowned job；生命周期提交后整集替换 | `packages/api/job-controller/src/types.ts:22-31`、`rows.ts:26-49` |
| 名册在 registration/progress/stopping/settlement/removal 后刷新，output 追加不刷新，`flushMs` 聚合 | `packages/api/job-controller/src/rows.ts:26-49` |
| `job.follow`：opened 锚点 → output 批次 → 结算且 ring drain 后 terminal status 关闭 | `packages/api/job-controller/src/types.ts:58-90`、`observe.ts:55-87` |
| follow 为非消费读取（`readAt`，不触碰模型 cursor/notice） | `packages/api/job-controller/src/observe.ts:73-77` |
| `job.kill` unary：`requested`/`already-finished`；不可见/未知 job 统一 `job/not-found`；reason 固定 `cancelled by the user`，非模型 kill | `packages/api/job-controller/src/index.ts:102-129` |
| UI 两击确认 kill（3s 后解除），行可观察条件 = live 或有保留输出；settled 行折叠 5 条 | `packages/client/ui-jobs/src/client/JobsSection.tsx:53-72/176-181/392` |
| JobView 字段：status/progress/detail/exitCode/startedAt/finishedAt/output{total,earliest} | `packages/jobs/jobs/src/view.ts:14-19/79-100` |
| 可见性 = `owner === undefined || owner.id === caller`；跨 owner 读写抛 `JOB_FOREIGN_SESSION` | `packages/jobs/jobs-local/src/index.ts:325-327/427` |
| job 状态映射为 Session activity：running/stopping/done/failed | `packages/client/ui-jobs/src/client/index.ts:39-45` |

## 5. 本地适配裁决

| # | 裁决 | 理由 / 与 DSH 差异 |
|---|---|---|
| D-43 | `jobCatalog` 为 durable 投影：只折叠 `job/registered`/`job/settled`（同一 jobId first-wins），行含 jobId/kind/label/startedAt/status/finishedAt/cause/detail/producerReported；live progress/stopping 不入投影 | 本仓库投影=会话日志纯折叠（V1-01/V1-06）；DSH 名册是内存 live 流。偏差：面板行的 progress/stopping 来自 unary 刷新而非流；registered/settled 生命周期仍推送。 |
| D-44 | unary HTTP：`GET jobs`（合并名册+`status` 过滤）、`GET jobs/{id}`、`GET jobs/{id}/output?from=N`、`POST jobs/{id}/kill`；kill reason 固定 `cancelled by the user`，不调用 `note_model_kill` | DSH 以 Remote stream/unary 表达；本仓库以 HTTP 表达（同 D-35 先例）。人工 kill 与模型 kill 的语义差（通知仍送达）与 DSH 一致。 |
| D-45 | 输出读取走 `registry.read_at`（非消费）；`from` 低于 `earliest` 时 `lossy=true`；durable-only 行（重启后无 live 记录）输出返回 404 `JOB_OUTPUT_UNAVAILABLE` | 投影不持久化字节；与 DSH「follow 只对 live registry」一致。模型 `job_output` 的消费游标不受影响。 |
| D-46 | 名册合并：live `registry.list(session)`（own+unowned）优先，durable 投影行按 id 补缺（`source:"durable"`）。live 行保留 JobView 全字段（progress/exitCode/output 等）；durable 行只为 `{id,kind,label,status,startedAt,finishedAt?,cause?,detail?,producerReported?,source}`。**去重固定用未过滤的 live id 集**：状态过滤只筛显示，不得让 durable 旧状态复活同名 live job | 重启后未恢复/已恢复 orphaned 的 job 在 live 表中消失，必须由 durable 行承担「不静默消失」；unowned job 无会话日志，只能 live 呈现（DSH 同样）。 |

## 6. 架构与接口

### 6.1 投影（`src/bookfriend/harness/jobs/projection.py`）

- `JobCatalogProjection(key="jobCatalog", state_version=1)`：
  - `init` → `{"inherited": N, "jobs": []}`
  - `apply`：`seq < inherited` 跳过；`job/registered` 追加行（重复 jobId 忽略）；`job/settled` 仅对未结算行写终态（first-wins），未知 jobId 忽略；其余事件不动。
  - `view` → `{"jobs": [...]}`，行按注册序。
- 注册方式：扩展注册表 `jobs_registry()`（`subagent_registry()` + jobCatalog），控制面启用时使用；demo 直接组合。

### 6.2 合同

- `EXTENSIONS.jobs` → `{"owner":"V1-09","stateVersion":1,"keys":["jobCatalog"],"viewSchemas":{"jobCatalog":"jobCatalog.v1"},"implementedIn":"V1-09b"}`
- `EXTENSION_PROJECTION_KEYS` += `jobCatalog`（后端 protocol.py / 前端 contract.ts）；传输层自动订阅全部 `PROJECTION_KEYS`，store 校验同步放行。

### 6.3 端与服务（`src/bookfriend/harness/api/jobs.py`）

`JobControlService(registry: JobRegistry | None, service: HarnessSessionService)`：

- `list_view(session_id, status=None)`：`service.snapshot` 取 jobCatalog 行；`registry.list(session_id)` 取**未过滤** live 集，去重 id 集固定；显示层按 status 过滤 live 行，durable 补缺同样按 status 过滤且不得复活 live id；返回 `{"jobs":[...,"source":"live"|"durable"]}`。
- `detail(session_id, job_id)`：live `get` → live 行；否则 durable 行；否则 `JOB_NOT_FOUND`（HTTP 404）。
- `output(session_id, job_id, from_byte)`：live 才可读：`read_at` → `{"job":live,"chunks":[...],"next":N,"lossy":bool}`；无 live 时 durable 行存在 → `JOB_OUTPUT_UNAVAILABLE`，否则 `JOB_NOT_FOUND`；`from<0` → `INVALID_ARGS`。
- `kill(session_id, job_id)`：`registry.get(job_id, session_id)` 先行 fenced 查找（跨 owner/未知统一 `JOB_NOT_FOUND`），再 `registry.kill(job_id, session_id, "cancelled by the user")`；返回 `{"outcome":"requested"|"already-finished","job":live|null}`（admission 后记录被 teardown 移除时 job 为 null）；producer cancel 抛错按原契约传播（job 状态不变）。
- 路由（`register_job_routes`）：读端点 `read` 授权、kill `write` 授权；未配置 → 404 `NOT_CONFIGURED`；错误映射表：`NOT_FOUND`→404、`JOB_NOT_FOUND`/`JOB_OUTPUT_UNAVAILABLE`→404、`ACCESS_DENIED`→403、`INVALID_ARGS`→400、`JOB_LIMIT_REACHED`→429、`JOB_DISPOSED`/`JOB_OWNER_NOT_LIVE`/`JOB_OWNER_REGISTRY_UNAVAILABLE`→409，未映射→500（同 subagent 端点风格）。跨 owner/未知 job 在 service 层先归一为 `JOB_NOT_FOUND`（不向 HTTP 暴露 fence 细节）。
- 会话存在性：`GET jobs` 需要已注册会话（投影快照 404 `NOT_FOUND`）；unowned job 的 detail/output/kill 以调用会话为 caller，不要求该会话在本服务注册（DSH 的 unowned job 对任意 caller 可见/可停止）。detail/output 对未注册会话会在取 durable 行时先抛 `NOT_FOUND`（404 `NOT_FOUND`）；kill 先做 fenced live 查找，未注册会话对未知 job 得 `JOB_NOT_FOUND`。
- `fastapi.create_router/create_app` 新增 `jobs: JobControlService | None` 参数并注册路由；`api/__init__` 导出。

### 6.4 Web

- `JobsPanel`（右侧栏第二面板）：
  - 行数据：`jobCatalog` 投影（`source:"durable"` 语义）∪ `GET jobs` 刷新结果（live 优先）；投影 cursor 变化后 120ms 防抖刷新一次（同 SubagentPanel 模式），另有手动刷新。
  - 过滤：全部 / 进行中（running|stopping）/ 已结束。
  - 输出：展开行 → `GET output?from=0`，显示 chunks 文本（`gapBefore` 处插入丢失标记）、lossy 提示；「读取新输出」按钮按 `next` 增量读取；durable-only 行显示「输出未持久化」。
  - kill：两击确认（3s 解除），仅 live running/stopping 可点；成功/已结束分别提示并刷新名册。
  - 无轮询：无 setInterval；名字/状态更新来自投影 patch。
- 页面布局：`harness-body` 右侧列改为容纳两个 aside（子代理 + 后台任务），窄屏堆叠。

## 7. 测试与证明计划

- 单测（Python）：投影折叠（running→settled、first-wins、inherited 前缀跳过、重复 registered 不同载荷、未知 settled）；合同键与 stateVersion；合并名册（live 覆盖、durable 补缺、未过滤 id 去重、status 过滤不复活 live job、unowned 可见）；detail/output（from 偏移、lossy、durable 404 `JOB_OUTPUT_UNAVAILABLE`、未知/foreign `JOB_NOT_FOUND`、非负校验）；kill（requested/already-finished/foreign 404/写权限）；恢复场景（重启后名册仍有行、orphaned failed）；授权（403）；未配置（404）。
- 回归：既有测试套件 + ruff。
- 前端（vitest）：contract 新键校验；views 合并；jobsApi fake fetch（list/output/kill/错误码）。
- 脚本 demo：`scripts/v1_09b_demo.py`（TestClient，16 checks，落 `V1-09b-demo.json`；`--serve` 供浏览器证明）。
- 浏览器证明：in-app browser 驱动 `--serve` 世界：面板出现运行中 job → 输出可见 → reload 后名册仍在 → 两击 kill → 状态 killed；落 `V1-09b-browser.json` / `-browser-snapshot.txt` / `-trace.jsonl`。

## 8. 退出标准映射

| 404 退出标准 | 证明 |
|---|---|
| 页面关闭再打开能看到 job | 浏览器 reload 后 durable 行仍在（投影重建） |
| 服务重启后 running job 不静默消失 | 脚本：新 service + 同 session 日志，recover 后名册显示 failed/orphaned |
| 取消能真正停止 | 面板 kill → registry.kill → killed 结算（浏览器 + demo） |
| 完成通知不靠前端轮询 | 名册由投影 patch 推送；无 setInterval（代码审查 + 浏览器网络 trace 无轮询） |
| 输出不无限增长 | ring 上限 + `earliest/total` 约束的 unary 读（单测断言 settle 裁剪后 reread `lossy` 与 from 偏移；demo 断言非消费重复读） |

## 9. 风险

- 投影只含 durable 事件：live progress 需 unary 刷新才可见（D-43 已文档化）；settled 后行状态与 live 表一致（同一 settled 事件源）。
- 人工 kill 并发：与模型 kill 共用 registry 锁与 first-wins 结算；通知去重只对模型 kill/awaited/released-read 生效，人工 kill 不触发去重（DSH 一致）。
- 输出读取体积：ring 保留 256KiB/16KiB，unary 响应有界；panel 只按需增量读取。

## 10. 审查记录

三轮独立子代理审查（ledger 见 `V1-09b-review-ledger.json`）：
- **Round 1**（blocking_open）：F1 status 过滤用被过滤的 live 集构建去重集合，会让 live job 的旧 durable 状态以 `source:"durable"` 复活；F2 inherited 前缀守卫未被任何测试真正执行（删守卫变异存活）；F3 output 对未知/foreign job 的 `JOB_NOT_FOUND` 映射未测（全映射为 `JOB_OUTPUT_UNAVAILABLE` 变异存活）。非阻塞：F4 kill 写权限未钉、F5 重复注册判别性不足、F6 文档漂移、F7 面板 durable 行可点 kill/`job:null` 竞态/gap 标记缺失。
- **Round 2**（zero_blocking）：F1-F7 全部关闭且变异 CAUGHT；新 R2-F1..F6：§6.1/§6.3/§8 残余漂移、durable-only running 行应显示「输出未持久化」、kill teardown 竞态 `job:null` 无钉、durable 行 status 过滤无钉、STATE 注记、重复 `data-job-count` 与 `jobCatalogSignature` 死代码。
- **Round 3**（zero_blocking）：R2 全关闭；累计变异矩阵（M1-M13/N1-N5/R2 pins）除两个等价 mutant（本地 from 守卫、view 别名）外全部 CAUGHT；仅 3 nit——浏览器产物相位标注、按钮名「读取新输出」与未注册会话错误码措辞、面板判定无自动化钉——全部修复（`jobRowObservable`/`jobRowKillable` 抽取并单测）。

## 11. S8 修复

- F1：`seen` 从未过滤的 `registry.list(session_id)` 构建，显示层再按 status 过滤；新增 stopping-live + running-fold pin。
- F2/F5：inherited 前缀真正折叠（seq 0 + inherited=1），重复注册使用不同 label/startedAt；两 mutant CAUGHT。
- F3/F4：output 未知/foreign → 404 `JOB_NOT_FOUND` pin；kill 写权限用只读 authorizer pin；两 mutant CAUGHT。
- F6/R2-F1/R3-F2：设计 §5/§6.1/§6.3/§6.4/§7/§8 与 `jobs.py`/demo 对齐；D-43..D-46 落档 `DECISIONS.md`。
- F7/R2-F2/R2-F3/R2-F4/R3-F3：kill 仅 live-source 行、`gapBefore` 丢失标记、kill `job:null` 容忍与 pin、durable status 过滤 pin、`jobRowObservable`/`jobRowKillable` 抽取并单测、单一 `data-job-count`、`jobCatalogSignature(entries)` 复用。
- R2-F5/R3-F1：STATE 注记更新；浏览器产物补充相位说明（两次采集均在 reload 后 gen 5，初始加载为 gen 4）。
