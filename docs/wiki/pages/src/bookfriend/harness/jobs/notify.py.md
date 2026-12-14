# src/bookfriend/harness/jobs/notify.py
- sha256: 2262e74daf47a5d096f4a3fb44f4255853bda86a3fd0e97c55d28241bc289a63
- category: code
- loc: 374
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 生成后台任务完成通知文本：带字节上限的裁剪、stderr 与丢字提示、状态行、上下文摘要。
- 实现 `JobsNotifier`：订阅 `JobRegistry` 的 settled/removed 事件，按去重、模型主动 kill、await 与 teardown 规则决定是否投递通知。
- 决定通知是通过唤醒（`owner.followup`，受连续唤醒预算限制）还是注入（`owner.inject`）送达，并缓存待读取通知供 `job_output` 合并。

## 关键实现
- 常量（L14-L18）：上下文摘要上限 120 字符、默认内联输出 2048 字节、UTF-8 编码常量与 logger 名。
- `_byte_len`（L21-L22）；`_retain_head` / `_retain_tail`（L25-L42）：按字节裁剪并回退到 UTF-8 字符边界（检查 `0xC0`/`0x80` 位），避免半字符。
- `bound_context_summary`（L45-L50）：超过 120 字符截断并加省略号。
- `public_job`（L53-L67）：把 `JobView` 或 dict 转为对外快照，detail 优先取 `progress`，其次 `detail`；finishedAt 仅在非 None 时输出；id/kind/label/status/startedAt 为必需键。
- `status_line`（L70-L76）：`[status: X]` 或 `[status: X, detail]`。
- `render_model_delta`（L79-L94）：过滤 channel=="log" 的块，stdout 与非 stderr 合并、stderr 单独成段（`[stderr]` 前缀）；若 lossy 或存在 `gap_before` 则追加 "some output was dropped" 提示与 spill 路径（无路径时写 "(unavailable)"）。
- `read_body_text`（L97-L102）：delta 与最终 result 以换行拼接。
- `notice_detail`（L105-L112）：取 label 首行（带换行则截断加省略号）生成 ` (kind: 摘要) finished [status...]`。
- `fit_completion_notice`（L115-L136）：按字节上限逐级降级：完整句 → 头部保留 + "[notice truncated]" + 行动提示 → 极简句 → 恢复建议 `background job ended; use job_list for id.` → 最后退化为 `_retain_head("job_list", max_bytes)`。
- `inline_completion_notice`（L139-L151）：有输出时拼 `Output:\n...`，受 max_bytes 与任务自身 outputLimitBytes 双重限制，超限返回 None 表示改为非内联通知。
- `completion_summary`（L154-L157）：`kind label status_line` 的 120 字摘要；`is_user_authored`（L160-L162）：source 非 Mapping 或 kind 为 None/"user" 视为用户消息。
- `JobsNotifier.__init__`（L168-L214）：校验 delivery 取值（quiet|wakeup）、max_consecutive_wakes 为正整数、inline_output_bytes 为非负整数；初始化 `_pending`、`_killed_by_model`、`_released`、`_suppressed`、`_spent`（WeakKeyDictionary 按 agent 计唤醒预算）、`_watched`，并 `registry.subscribe(self._on_event)`。
- `watch_agent`（L218-L225）：对每个 agent 只注册一次 inbox 声明监听；`_on_claimed`（L227-L230）：当被领取消息含用户消息时清空该 agent 的唤醒预算。
- `note_model_kill` / `undo_model_kill`（L237-L243）：标记/撤销模型主动 kill，用于压制其后到达的结算通知。
- `begin_released_read` / `release`（L245-L260）：为同一 job 维护 pending 计数，归零时把 `_suppressed` 中暂存的事件重新投递；`take_pending`（L262-L264）取出并清除待合并通知；`consume_released`（L266-L270）丢弃被读取覆盖的暂存事件。
- `_on_event`（L274-L293）：removed 事件清理 kill 标记与 pending；settled 事件在锁内判定 killed、released、awaited：未 kill、非 awaited 且处于 released 时把事件放入 `_suppressed` 延后；killed 或 awaited 直接丢弃；否则 `_deliver`。
- `_deliver`（L301-L357）：teardown 或 owner 缺失则丢弃；owner 查不到则丢弃；若 inline_output_bytes>0 且输出总字节不超过上限则先读取正文作为 held；构造 role=user、`source.kind="tool-jobs"`、`form="notice"` 的消息，正文优先内联通知否则 `fit_completion_notice`；写入 `_pending`（含 owner、messageId、inline、held）；delivery=="wakeup" 且 owner 处于 idle 时，无预算直接 `followup`，有预算则计数未超预算才 followup，否则落到 `inject`。

## 依赖与契约
- imports：`logging`、`threading`、`uuid`、`weakref`、`typing`，`.registry.JobRegistry`、`.types`（`JobChunk`、`JobView`）。
- 依赖 registry 契约：`subscribe(callback)`（回调签名 `(event, owner_id)`，event 含 type/job/cause/awaited）与 `read(job_id, owner_id)`。
- 依赖 agent 契约：`status`（"idle"）、`followup(message)`、`inject(message)`、`inbox.set_claim_listener(callback)`。
- 消息契约：通知消息含 `id`、`role="user"`、`content=[{type:"text",text}]`、`source={kind:"tool-jobs", form:"notice", summary}`；`_pending` 项含 owner/messageId/inline/held，`controls.job_output` 依赖这些键。
- `__all__`（L360-L374）导出全部公开符号。

## 风险与边界
- `_released` 的 `claim` 字典在 `release` 中先减到 0 再 pop，若同一 job 并发 begin/release，引用计数正确但 `_suppressed` 只保留最后一次事件，前一次被覆盖丢失。
- `_deliver` 先写 `_pending` 再尝试唤醒；若 `inject`/`followup` 抛异常，`_pending` 中会残留一条未被消费的通知，只在 job 被 removed 时清理。
- `fit_completion_notice` 的逐级降级最终可能只输出 "job_list"，丢失 job 信息，仅靠日志可追溯。
- `render_model_delta` 把所有非 stderr 通道（含未知通道）都并入 stdout，新通道会被静默当作标准输出。
- `_read_body` 在 `_deliver` 期间同步读取任务输出，任务输出很大时通知投递路径会被 IO 拖慢（受 inline 字节上限保护）。
- `watch_agent` 用 `id(agent)` 去重（L220），对象被回收后 id 可能复用，新 agent 可能被误判为已注册而跳过监听；`close` 只退订 registry，不清理 inbox 监听。
