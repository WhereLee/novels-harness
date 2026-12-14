# scripts/v1_09a_demo.py

- sha256: 045728e5c4c17d004d73b95b8635bafe9dc52b2efb22550a5ee949805e8c5a3c
- category: code
- loc: 523
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-09a 消费方演示：在纯脚本化 LLM 与内存会话上验证 job 注册表、输出环、通知、控制工具与恢复语义，分 12 组场景，结果写 `docs/harness-v1/V1-09a-demo.json`（含 `verdict`），有任一 check 失败即退出 1 并打印失败明细（L515-L519）。

## 关键实现

- 支撑件（L83-L201）：`DemoAdapter` 按 session 弹脚本、无脚本即断言失败；`gated_run` 返回基于 `Future` 的 `JobRun`（`gate` 或 `cancel` 触发后以 `killed` 结局结算，可分别指定 `final`/`killed`）；`instant_run` 立即结算；`tool_call` 用 `ToolRunContext`+`CancelToken` 直接调用工具；`PlainAgent` 提供无 LLM 的 owner 面（status/inbox/followup/inject）。
- 装配（L204-L225）：`JobRegistry(agents=resolve, pump_poll_ms=10)` + `attach_controller()` + `JobsNotifier(inline_output_bytes=0)` + `register_job_tools`；根会话由 `loop.create` 建真实 agent 并 `watch_agent`。
- 启动/进度/等待（L227-L282）：断言 `start` 在任务仍在跑时返回且耗时 <500ms、`job/registered` 事件带 `jobId` 与 `owner`、`progress == "1/3"` 且 `output_total > 0`、`wait` 超时仍为 running、`inbox` 注入用户消息后 `job_output(wait=True)` 在 2 秒内以 `detail` 含 "user steered" 返回。
- 完成通知与一次性读取（L284-L317）：`gate.set()` 后状态转 completed，根会话收到恰好一条 `source.kind == "tool-jobs"` 的 `user/message`，`registry.read` 首次返回 `chapter 3: 42 lines`，第二次 `result is None` 且 `chunks == ()`。
- 杀停（L319-L357）：`job_kill` 返回 `cancellation-requested`、视图 detail 合并为 `exit code: 130; not needed`、订阅流出现 `stopping`；模型主动 kill 不再作为通知重投；对已结算 job 再 kill 返回 `already-finished`。
- 限制与栅栏（L359-L411）：`max_concurrent_per_owner=2` 时第三个 job 抛 `JOB_LIMIT_REACHED`；跨会话读取抛 `JOB_FOREIGN_SESSION`；`dispose_owner` 使 job 以 `cause == "teardown"` 结算并从 `list()` 移除。
- 源泵、唤醒预算、恢复、保留（L413-L501）：pull 源在结算前把 `pumped text` 全部读入；`max_consecutive_wakes=1` 时第二次空闲完成降级为 inject（followups=1、injects=1）；`recover` 对遗留 `job/registered` 标记为 `failed` 且 detail 以 `orphaned:` 开头；`settled_retain_bytes=4` 时先能读到全部字节，之后 `read_at` 报 `lossy`。
- 工具清单与产物（L503-L519）：注册工具名排序后必须等于 `["job_kill","job_list","job_output"]`；产物含 `suite/dsh_commit/date/checks/verdict`，`date` 为固定字符串。

## 依赖与契约

依赖 `bookfriend.harness.{agent,agent.inbox,jobs,llm,llm.cancel,session,tools}`（L20-L54），`sys.path` 插入 `<root>/src`（L18）。无网络、无凭据、无命令行参数与环境变量；写入仅 `docs/harness-v1/V1-09a-demo.json`（L56、L514），会话为内存对象。`DSH_COMMIT` 为常量（L57），仅写入产物（L509）。

## 风险与边界

- 多处时间断言（`start_ms < 500`、steer 释放 2 秒、`wait_until` 默认 8 秒）对机器负载敏感，超时以 `AssertionError` 抛出，产物不会生成。
- `gated_run` 内部用 `__import__("concurrent.futures", ...)` 动态取 `Future`（L123、L157），并在子线程写结果，依赖 job 控制器轮询节奏（`pump_poll_ms=10`）。
- `gated_run` 中 worker 线程未被 join（L145），`gate` 长期不置位时会残留守护线程；演示结束也未显式 `shutdown`/`dispose` 全部注册表。
- 断言绑定投影/事件字段与固定文本（`"user steered"`、`orphaned:`、`job/settled.cause`），文案或事件结构变更会同时打破多处检查。
