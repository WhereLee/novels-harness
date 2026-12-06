# Stage 17：Responses 默认协议与过程面板

## 1. 这版要解决什么

用户要的不是“再修一个 bug”，而是一个不会让人干等的书友：

- 发送后立刻出现“过程”区，默认展开；
- 模型真实的 reasoning 流单独显示，不伪造；
- 查目录、找原文、读章节、整理回答，做一步追加一步，不覆盖；
- 回答结束后自动折叠成 `过程 · N 步 · X 秒`，点开还能看；
- 停止或出错时保持展开，方便看卡在哪；
- 刷新后，已完成轮次的过程还能恢复；
- 最终运行时默认走 Responses；Chat Completions 只做应急回退；
- 不设“每轮最多 / 只保留最近 N 轮”这类内容限制；
- 项目里其他硬编码 LLM 限制一并审计、放宽或改成可配置。

## 2. 协议层

### ResponsesClient

新增 `novel_harness.llm.ResponsesClient`，与 `ChatClient` 保持同一 `chat()` 形状：

- `response.reasoning_text.delta` / `response.reasoning_summary_text.delta` → `on_reasoning`
- `response.output_text.delta` → `on_delta`
- `response.function_call_arguments.delta/done` → `ToolCall`
- `response.output_item.done` → 工具名 / call_id / 参数定稿
- `response.completed` → usage、reasoning_tokens、结束状态

### 无状态工具循环

不依赖 provider 的服务端状态：

- `system` → `instructions`；
- 普通 user/assistant → Responses `input` items；
- assistant `tool_calls` → `function_call` items；
- `tool` 消息 → `function_call_output`；
- 每轮都重发必要历史；本地 session 仍是唯一事实源。

原因：

- MiMo `store: true` 返回 `store=true requires gateway-managed response state and is planned for phase two.`；
- DeepSeek `previous_response_id + function_call_output` 实测 400；
- 无状态 `input` + `function_call_output` 两家都跑通。

### 协议选择

- 默认：`BOOKFRIEND_PROTOCOL=responses`
- 应急：`BOOKFRIEND_PROTOCOL=chat_completions`
- 回退开关：`BOOKFRIEND_PROTOCOL_FALLBACK=chat_completions`
- 回退规则：只在尚未输出任何 reasoning/正文时回退；已经显示内容后不静默换协议，避免重复回答。

## 3. 过程事件契约

### SSE

| 事件 | 负载 |
| --- | --- |
| `process` | `{step: {id, kind, label, detail, status, started_ms, elapsed_ms}}` |
| `reasoning` | `{text}` |
| `delta` | `{text}` |
| `status` | 兼容旧前端的单行状态 |
| `done` | `answer, status, elapsed_ms, usage, ask, citations, process, reasoning, timings, protocol, profile_version, fallback_reason` |
| `cancelled` | `{process, reasoning}` |
| `error` | `{message, detail, process, reasoning}` |

### 过程步骤

Agent 在真实动作发生时推送：

- 理解问题；
- 在翻书 / 接着看；
- 在看目录；
- 在找“关键词”；
- 在翻第 X 章；
- 在数一数；
- 在翻人物卡；
- 在查书外资料；
- 在串几条线索（research）；
- 记一下你的偏好（profile）；
- 想问你一件事（ask_user）；
- 收个尾 / 整理回答。

每一步包含开始、结束、状态、耗时。前端按 `id` upsert，不覆盖其他步骤。

## 4. 持久化

- `QuestionResult` 新增 `reasoning`、`process`、`timings`、`protocol`；
- `SessionStore.append()` 完整写入，不截断 reasoning，不限制轮数；
- `SessionStore.messages()` 不再默认只取 12 条；需要裁剪时由调用方显式传 `limit`；
- `/api/sessions/{id}` 返回每轮的 `process`、`reasoning`、`timings`、`protocol`、`status`；
- 刷新后前端从 turn 恢复过程面板；
- 模型上下文与存储分离：reasoning 只进 UI/磁盘，不回灌模型上下文；工具结果在上下文里按字符预算压缩，但 session 记录保留。

## 5. 前端

`ProcessPanel` 位于回答上方、消息流内：

- 流式时默认展开；
- 当前步骤有进行中圆点；
- reasoning 单独区域，弱化字体，可滚动；
- 完成后自动折叠；
- 点击 `过程` 行展开/收起；
- 停止/错误消息 `forceOpen`，保持展开；
- 流式 reasoning 和正文分别用 rAF 合并更新；
- 只有用户本来在底部时才自动滚动；
- 移动端不遮挡输入框，步骤详情换行显示。

## 6. LLM 限制审计

原则：

- 内容保存不设人为上限；
- 模型上下文只受模型窗口约束；
- 安全/性能限制必须命名、可配置、可观测；
- 不把“省 token”当默认产品行为。

| 位置 | 旧行为 | 现在 |
| --- | --- | --- |
| `server._make_agent` | 28 步 / 12 工具 / 240s / 16k tokens | `BOOKFRIEND_MAX_STEPS=80`、`BOOKFRIEND_MAX_TOOL_CALLS=60`、`BOOKFRIEND_TIME_BUDGET_S=900`；输出默认 provider 上限 |
| `BookFriendAgent` | 25 步 / 15 工具 / 96k 字符 / 固定 12 条 | 默认 80/60/180k；`compact_keep_chars=90k` 按字符预算，不再按消息条数 |
| `SessionStore.messages(limit=12)` | 固定最近 12 条 | 默认不裁剪；显式需要时才传 limit |
| `profile._sample_text` | 固定 6 章 / 70 行 / 24k 字 | `BOOKFRIEND_PROFILE_SAMPLE_CHARS=80000`、`BOOKFRIEND_PROFILE_LINES_PER_CHAPTER=80`、`BOOKFRIEND_PROFILE_MAX_CHAPTERS=0(全部)` |
| profile 字段 | cast 12、terms 12、themes 8、boundaries 6、angles 8、overlay 600、summary 1800 | 存储不再截断；summary 默认完整，需要时显式传 `max_chars` |
| `update_reading_profile` | note 160 字 | 只校验非空，不再截断 |
| `state.last_answer` | 1500 字 | 完整传入对话账本 |
| `state` 首轮规则 | 最多 3 段 / 工具 3 次 | 去掉数字，保留“够用就停” |
| `search_text` | 默认 20，最多 40 | 默认 60；`BOOKFRIEND_SEARCH_MAX_HITS` 可调 |
| `read_chapter` | 200 行 / 16k 字 | 默认 1000 行 / 200k 字；`BOOKFRIEND_READ_MAX_LINES`、`BOOKFRIEND_READ_MAX_CHARS` 可调 |
| `research` 子 Agent | 10 步 / 6 工具 / 90s | 30 步 / 24 工具 / 300s |
| prompt 数字限制 | 第一轮 3 段、工具 3 次、复杂 5–8 次、泛搜 2 次 | 改为“够用就停，不设固定次数”；保留“先读原文再引用” |
| `citations[:8]` | 最多 8 条 | 不再截断 |
| `ClaimChecker.max_claims=2` | 只查 2 条 | 默认检查全部；仍可按需传 max_claims |
| `verify` | 6 步 / 5 工具 / 4096 tokens | 24 步 / 24 工具；输出走 provider 上限 |
| `WebSearcher` | 1536 tokens / brief 4000 / sources 6 | provider 上限；brief/sources 不截断 |
| `max_tokens=16384` | 固定输出上限 | `None` → provider `max_output_tokens`（`MIMO_MAX_OUTPUT_TOKENS` / `DEEPSEEK_MAX_OUTPUT_TOKENS` 可调） |
| reasoning 持久化 | 无 | 完整保存，不设每轮字数或轮数上限 |

仍保留的必要安全限制：

- `MAX_UPLOAD_BYTES=80MB`：上传保护，不是 LLM 内容限制；
- 工具循环防死循环上限：可配置，默认放宽；
- 上下文压缩阈值：模型窗口适配，不是删除 session 记录；
- 旧工具观察压缩：仅作用于发给模型的上下文，session 中仍保留 turn/process。

## 7. 稳定性

- **协议回退**：Responses 未输出前失败才回退 Chat Completions；已输出后失败直接报错，不重复回答。
- **离线测试**：Responses 事件映射、无状态 input、fallback、SSE process/reasoning、session 持久化均有单测。
- **真实冒烟**：MiMo flash / DeepSeek flash 各跑单轮、工具多轮；均返回 reasoning、正文和最终回答。
- **数据兼容**：旧 session 没有 `process`/`reasoning` 时前端不渲染过程区，不报错。
- **可观测**：`done` 返回 `protocol`、`timings.first_reasoning_ms`、`timings.first_delta_ms`、`timings.total_ms`、`fallback_reason`。

## 8. 验收结果

- 单测：`90 passed`；
- 前端构建：通过；JS 249.70 kB / gzip 78.47 kB；
- 真实 SSE（MiMo）：首个 `process` 42ms，首个 reasoning 约 0.93s，首个正文约 5.7s，总 11.2s；
- 真实 Agent（MiMo）：工具循环 6 次，reasoning 488 字，process 完整；
- 真实 Agent（DeepSeek）：工具循环 6 次，reasoning 268 字，process 完整；
- Playwright 桌面：首个过程区 42ms、默认展开、步骤追加、完成后折叠、点击展开、刷新后仍可展开；
- Playwright 移动端：无横向溢出，输入框可见；
- 停止：过程区保持展开，显示“已停止”；刷新后取消轮次的过程和 reasoning 仍在，且不进入下一轮模型历史；
- 模拟错误：过程区保持展开，错误条可重试；服务端错误轮次也会持久化过程和 reasoning，且不进入下一轮模型历史；
- Lighthouse：Performance / Accessibility / Best Practices / SEO 均为 100；
- console 0 error。

## 9. 回退

```powershell
$env:BOOKFRIEND_PROTOCOL = "chat_completions"
```

或临时关闭回退：

```powershell
$env:BOOKFRIEND_PROTOCOL_FALLBACK = "none"
```

回退只影响协议，不影响 session、引用、ask、research、process 面板。
