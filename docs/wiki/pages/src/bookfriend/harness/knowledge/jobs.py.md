# src/bookfriend/harness/knowledge/jobs.py
- sha256: 345e3f1808e60db1b7ceed2b1887ea1aacfffec55cb7f507a8133f289d91affd
- category: code
- loc: 165
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 在 harness JobRegistry 之上提供按书（book-scoped）隔离的知识任务适配层。
- 把登记表视图映射为旧版 `/knowledge/jobs` 面板消费的载荷格式。
- 用 retain 上限清理已结算任务，防止上报结果无限累积。

## 关键实现
- `KnowledgeJobError`（L25-L26）：生产者失败时消息可直接作为用户可见 detail。
- `_iso`（L29-L32）：毫秒时间戳转 UTC ISO 字符串，None 返回空串。
- `KnowledgeJobs.__init__`（L44-L48）：持有 registry、retain（最小 1）、线程锁与按提交顺序的 OrderedDict。
- `submit`（L50-L96）：在 producer 中启动守护线程执行 work，成功时 done 设为 completed 且 result 为 JSON 序列化结果；失败时 KnowledgeJobError 取 str，其他异常记录 log.exception 并以 `类型: 消息` 形式截断至 300 字符；JobRun 的 cancel 为空操作；以 scope={"bookId": book_id} 登记并 prune。
- `poll`（L98-L130）：校验 scope 中 bookId 匹配否则 KeyError；状态映射 completed→succeeded、failed/killed→failed、其余 running；completed 时读取并解析 result，仅接受 dict；error 取 failed/killed 的 detail；输出含 job_id/book_id/kind/status/result/error/created_at/finished_at。
- `_prune`（L132-L162）：在锁内计算超限数，先收集注册表中缺失的 id 与按 started_at 升序的终态任务，优先删除缺失项和最早的已结算任务；remove 抛 JobError 时只从本地顺序表移除，ValueError 时保留。

## 依赖与契约
- 依赖 bookfriend.harness.jobs（TERMINAL_STATUSES、JobError、JobOutcome、JobRegistry、JobRun、JobSpec）。
- 载荷契约：snake_case 键（job_id/book_id/created_at/finished_at），status 三值制，与 harness 注册表状态不同名。
- 取消语义：知识任务不支持取消，killed 仅在注册表控制器介入时出现并视为失败。

## 风险与边界
- `_prune` 的 `except ValueError: continue` 会让该任务既不删除也不从 `_order` 移除，可能反复出现在超限统计中。
- submit 明确不保留线程引用，无法 join 或跨进程控制。
- 未发现其他显式风险。
