# src/bookfriend/harness/jobs/controls.py
- sha256: 8e5d9e73f4d2fcaf71956acbc1a018d3780fc3533049330bca9959026f2f73aa
- category: code
- loc: 381
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 注册面向模型的后台任务工具：`job_output`（读取/等待输出）、`job_list`、`job_kill`。
- 提供任务对外公开快照 schema（`PUBLIC_JOB_SCHEMA`）与提示词片段 `JOBS_PROMPT_TEXT`。
- 在等待读取时处理用户插话（steering）与完成通知去重，保证模型能读到通知内容。

## 关键实现
- 常量（L24-L34）：`WAIT_DEFAULT_MS=30000`、`WAIT_CAP_MS=600000`；`JOBS_PROMPT_TEXT` 要求模型跟踪 job id、不要轮询/睡眠、最终回答前收齐相关任务。
- `PUBLIC_JOB_SCHEMA`（L36-L52）：id/kind/label/status（running|stopping|completed|killed|failed）/detail/startedAt/finishedAt，required 为前五项中的 id/kind/label/status/startedAt。
- `_typed`（L55-L61）：`JobError` 转 `ToolRuntimeError(name="JobError")`；`_abort_error`（L64-L65）构造 `ABORTED`；`_validate_job_id`（L68-L74）要求非空字符串；`_require_agent`（L77-L85）要求 `context.agent` 存在。
- `_user_steer_queued`（L88-L89）：检查 `agent.inbox.next_step` 中是否存在用户撰写消息（`is_user_authored`）。
- `_bound_body`（L99-L110）：按字节数截断，保留尾部并加 `[result truncated]`；截断起点前移到 UTF-8 字符边界（`0xC0/0x80` 判断），避免产生半个字符。
- `register_job_tools`（L113-L127）：先校验两个等待超时为正值且 default ≤ cap。
- `job_output_execute`（L129-L202）：校验 job_id 与 timeout_ms（正数、有限、非 bool）；先 `registry.get(job_id, caller)` 确认归属；当 `wait is True` 时计算 deadline（取参数或默认，且被 cap 限制），循环中：
  - 取消则抛 abort；
  - 若用户已插话则记 `released_by="user steered"` 并 `notifier.begin_released_read(job_id)` 后跳出；
  - 剩余时间 ≤0 跳出；
  - 调 `registry.wait(job_id, min(remaining,200ms), caller, cancel)`，其 AbortError 转 abort；
  - 若任务已终态跳出。
  之后 `registry.read` 取增量文本（`read_body_text` 处理 lossy/result/spill_paths），若本次是用户插话释放则 `notifier.consume_released`；随后 `notifier.take_pending(job_id)` 取待投递完成通知：从 inbox 移除对应 messageId，并把 `held` 文本前置到 body（L182-L188）；若任务仍在运行则把 `released_by` 追加到 detail（L190-L197）；最后 `_bound_body` 按 `job.output_limit_bytes` 截断并返回 `{text, job}`；finally 释放 notifier 的读窗口。
- `job_output_render`（L204-L209）：空文本渲染 "(no new output)"，再拼状态行 `status_line(job)`。
- `job_list_execute` / `job_list_render`（L224-L237）：返回 `registry.list(agent.id)` 的公开视图；渲染为每行 `id [kind] status — label`，空列表渲染 "(no background jobs)"；该工具 `concurrency_safe=True`（L342）。
- `job_kill_execute`（L239-L262）：校验 job_id 与 reason（可选字符串）；在调用 `registry.kill` **之前**先 `notifier.note_model_kill(job_id)`（注释 L248-L249 说明防止另一线程的结算通知抢在模型自身投递之前）；kill 抛异常或结果不是 "requested" 时 `undo_model_kill`；最终返回 `{"outcome": "cancellation-requested"|"already-finished", "job": public_job(view)}`。
- `job_kill_render`（L264-L274）：已结束渲染 "had already finished" + 状态行，否则 "requested cancellation of job {id}"。
- 三个工具定义（L292-L367）：`job_output`（required job_id，参数 wait/timeout_ms）、`job_list`（无参数）、`job_kill`（required job_id，可选 reason）。
- `fit_notice`（L370-L371）：转调 `fit_completion_notice`；`__all__`（L374-L381）导出常量与注册函数。

## 依赖与契约
- imports：`math`、`time`、`typing`，`..llm.types.TextBlock`、`..tools`（`ToolDefinition`/`ToolOutput`/`ToolRegistry`/`ToolRuntimeError`）、`..tools.errors.INVALID_ARGS`、`.notify`（`DEFAULT_INLINE_OUTPUT_BYTES`、`JobsNotifier`、`fit_completion_notice`、`is_user_authored`、`public_job`、`read_body_text`、`status_line`）、`.registry.JobRegistry`、`.types`（`JobError`、`is_terminal`）。
- 依赖 `JobRegistry` API：`get`、`read`、`wait`、`list`、`kill`；依赖 `JobsNotifier` API：`begin_released_read`、`consume_released`、`take_pending`、`note_model_kill`、`undo_model_kill`。
- 依赖 agent 契约：`agent.id`、`agent.inbox.next_step`、`agent.inbox.remove(messageId)`、`context.cancel.cancelled`。
- 输出契约：`job_output` 返回 `{text, job}`，`job_kill` 返回 `{outcome, job}`，`job_list` 返回公开快照数组，均与 `ToolOutput.schema` 一致。

## 风险与边界
- 等待循环以最多 200ms 的 `registry.wait` 轮询实现（L166-L171），实际是短睡眠循环，CPU 与唤醒开销与超时时长成正比。
- `job_output` 会在读取时消费并删除 pending 通知（L184-L187），若调用方在 take 之后抛错，通知内容只出现在本次未返回的 body 中，存在丢失可能。
- `_bound_body` 保留尾部而非头部（L107-L110），超长输出会丢掉最早的内容，与"输出增量"语义不完全一致。
- `job_kill` 的 note/undo 顺序依赖 notifier 的线程安全；若 `registry.get` 在 kill 之后失败，`note_model_kill` 的效果可能残留。
- `PUBLIC_JOB_SCHEMA.required` 含 startedAt，若某任务未记录开始时间会在校验层被拒（本文件不校验，只在 notify 侧体现）。
- `wait` 参数判定严格 `is True`（L149），字符串 "true" 不会被识别为等待。
