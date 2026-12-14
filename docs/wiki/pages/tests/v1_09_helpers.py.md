# tests/v1_09_helpers.py
- sha256: e867ac7757ab9fb83194981bd4d91d4417517f79f43a75e2c95444f5ecc6128e
- category: test
- loc: 172
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 为后台作业（jobs）测试提供替身代理与确定性生产器。
- 提供轮询等待、输出源、事件收集与 inbox 检查等公共工具。
- 以 threading.Event 实现可门控的生产器，模拟运行中/被杀/完成等结算路径。

## 关键实现
- `wait_until`（L18-L24）：5ms 轮询直到谓词为真，超时抛 AssertionError 并带 label。
- `FakeAgent`（L27-L52）：实现 id/session/status 与 followup/inject 两个 sink；followup 写入 next-turn、inject 写入 next-step，同时记录到列表。
- `instant_producer`（L55-L83）：可选先追加 chunks 与 progress，然后立即 set_result（或 set_exception）；cancel 仅记录原因；返回 JobRun(done, cancel)。
- `gated_producer`（L86-L132）：后台线程先追加 chunks 与 progress，再等待 gate 或 cancel；收到 cancel 时以 kill_outcome 或默认 SIGTERM 结果结算（exit_code=-15），否则返回给定 outcome；支持 delay。
- `buffer_source`（L135-L143）：基于内存字符串的 JobOutputSource，按 from_byte 切分 UTF-8 字节并返回 next_offset。
- `failing_source`（L146-L150）：read 直接抛 RuntimeError，用于错误路径。
- `events_of`（L153-L154）/`collect_events`（L157-L160）：按类型过滤会话事件、订阅 registry 事件到列表。
- `user_message`（L163-L168）：构造 id/role/content 的用户消息字典。
- `all_inbox_messages`（L171-L172）：合并 next_turn 与 next_step 列表。

## 依赖与契约
- 依赖 bookfriend.harness.agent.inbox.AgentInbox、harness.jobs（JobOutcome、JobOutputSource、JobRun、JobSourceRead）、harness.session.Session/SessionHeader。
- 契约：JobSpec.run 接收 handle（append/update_progress），返回 JobRun(done: Future[JobOutcome], cancel: Callable)；channel 取 None 或 "stderr"。
- 仅内存对象，无文件与网络依赖；被 test_harness_v1_09a_notify/tools、test_harness_v1_09b_projection 复用。

## 风险与边界
- `buffer_source.read` 以字节偏移切片后直接 decode，若 from_byte 落在多字节字符中间会抛 UnicodeDecodeError（helper 假设调用方总在边界处读）。
- FakeAgent 并非真实代理，不覆盖调度、取消传播等运行时行为。
- wait_until 默认 5s，重负载下轮询断言可能偶发超时。
