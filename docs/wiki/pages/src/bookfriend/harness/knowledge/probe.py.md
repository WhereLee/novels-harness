# src/bookfriend/harness/knowledge/probe.py
- sha256: 4326f9434fcd98693a36ad853442e805747edf60ff6cb213af1ad063b6788e6e
- category: code
- loc: 128
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 把 harness 会话事件折叠为知识评测（probe）沿用的旧字段：answer/status/trace/usage。
- 定义 ProbeAnswer 数据类与 ProbeAgent 结构协议，作为评测运行器读取的边界。
- 注释说明该模块保持 core-only，装配书籍工具的 harness runner 位于 bookfriend.app.probe，以维持分层。

## 关键实现
- `ProbeAnswer`（L17-L27）：answer、status（默认 failed）、question、elapsed_ms、usage、tool_trace、history、trace 字段。
- `ProbeAgent`（L30-L33）：Protocol，只要求 run_question(question) -> ProbeAnswer。
- `_STATUS_BY_KIND`（L36-L41）：completed/max-tokens 映射 ok，aborted/cancelled 映射 cancelled。
- `fold_events`（L44-L118）：遍历事件；turn/end 取 reason.kind 映射状态（未知为 failed）；assistant/message 用 message_text 更新答案、llm_calls 自增，并从 usage 记录累加 inputTokens/outputTokens/cacheReadTokens/reasoningTokens；tool/call 计数并把参数（字符串尝试 JSON 解析）与名字放入 trace，按 seq 建索引；tool/result 通过 source_event_seqs[0] 回填对应调用的 observation；最后追加 tool_calls 并计算 cache_miss_tokens = max(0, prompt−cached)。
- `_block_text`（L121）：message_text 的别名。

## 依赖与契约
- 依赖 bookfriend.harness.session.events.message_text。
- 契约：事件类型 turn/end、assistant/message（data.usage）、tool/call（data.name/arguments）、tool/result（data.message 且 source_event_seqs 指向调用 seq）。
- 返回四元组 (answer, status, trace, totals)，totals 含 6 个累计键加 tool_calls。

## 风险与边界
- 状态默认 failed，事件流无 turn/end 时结果恒为失败。
- tool/result 只按第一个源 seq 回填；一个结果引用多个调用时其余调用保持 observation 为 None。
- usage 记录非 dict 时被静默跳过，llm_calls 仍计数。
