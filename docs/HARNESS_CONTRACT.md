# Harness Contract v0.1

> 状态：开发契约。先按这份契约实现，变更需记录理由。
>
> 核心分工：**模型是策略，harness 是环境。** harness 不替模型决定查什么，
> 只规定能查什么、怎么查、查到什么程度必须收口。

## 1. 角色

- **Model**：决定搜索词、读哪一章、读多少、何时 `finish`。
- **Harness**：提供工具、状态、预算、日志；执行模型的动作；不预选证据。
- **Experiment runner**：按模型/轮次跑固定问题，保存结果；不做检索决策。

## 2. 工具契约

### 2.1 `web_search`（provider-native）

- 由提供商服务端执行，不走本地函数调用。
- 输入由模型决定：搜索意图/关键词。
- 输出：研究简报 + sources（title/url/snippet）。
- 约束：每次运行的第一阶段必须尝试联网搜索；失败则记录 `web_search_unavailable`，
  并明确告诉模型“本轮没有联网结果”，不得伪造来源。

### 2.2 `list_chapters`

```json
{"action":"list_chapters","reason":"..."}
```

返回：

```json
{"book":"射雕英雄传","chapters":[{"seq":1,"title":"第01章 ...","chars":28782}]}
```

### 2.3 `search_text`

```json
{"action":"search_text","pattern":"一阳指","max_hits":20,"reason":"..."}
```

返回：

```json
{"total":16,"hits":[{"chapter":33,"title":"...","line":116,"text":"..."}],"truncated":true}
```

- `pattern`：Python 正则或中文关键词；最长 200 字。
- `max_hits`：1–50，默认 20。
- 行号是**章内行号**。

### 2.4 `read_chapter`

```json
{"action":"read_chapter","chapter":33,"start":110,"end":125,"reason":"..."}
```

返回：

```json
{"chapter":33,"title":"...","start":110,"end":125,"total_lines":196,"text":"110\t..."}
```

- `chapter`：章号（manifest 的 `seq`）。
- `start`：>=1；`end` 省略时按 `max_lines` 截断。
- 单次最多 200 行 / 16000 字符。

### 2.5 `stats`

```json
{"action":"stats","pattern":"黄蓉","reason":"..."}
```

返回按章统计的命中数。

### 2.6 `finish`

```json
{
  "action":"finish",
  "answer":"...",
  "citations":[{"chapter":33,"lines":"116","quote":"..."}],
  "evidence_level":"原著明说|可推断|主观",
  "reason":"..."
}
```

校验：

- `chapter` 必须存在；
- `quote` 非空；
- 事实性回答至少 1 条引用；
- 主观回答必须在 `answer` 中明确标注“主观”；
- 不通过则把错误返回给模型，要求重试。

## 3. 状态机

```
Phase WEB:
  模型联网搜索 → 研究简报 + sources
        ↓
Phase LOCAL:
  模型看到 web brief + 本地工具
  → list_chapters / search_text / read_chapter / stats
  → 反复直到 finish
        ↓
Phase RECORD:
  保存 answer、citations、tool trace、usage
```

Q2 在同一会话中执行，必须带上 Q1 的：

- 问题；
- 回答；
- citations；
- web sources；
- 工具调用摘要。

这样既测试上下文连贯，也测试模型是否会被上一轮锚定。

> 两个 Phase 是 harness 的**协议约束**，不是预选证据：
> 搜索词、读哪章、读多少，仍由模型决定。

## 4. 开发阶段限制

开发阶段不设“小气”的限制，避免误报；但保留防跑飞的硬上限：

- `max_steps`: 100
- `token_budget`: 8,000,000 / 次两问
- `max_output_tokens`: 65,536 / 次调用
- `max_retries`: 10
- `timeout`: 120s
- `max_tool_calls`: 60 / Phase

所有限制都可配置；日志必须记录是否触顶。

### 上下文压缩（所有模型一致）

- 最近 6 条工具观察保持完整；
- 更早的 `read_chapter` 只保留前 300 字，`search_text` 只保留前 3 条命中；
- 模型可以重新调用工具读取全文；
- 压缩事件写入 `events.jsonl`（`context_compacted`）。

这是 harness 的上下文管理策略，不是模型能力差异；所有模型使用同一规则。

## 5. 日志

每次运行：

```
v2/runs/<run_id>/
├── events.jsonl      # 每个 LLM/工具事件
├── result.json       # 最终结果 + usage
└── transcript.md     # 人读版本
```

事件字段：

- `ts`、`run_id`、`model`、`run`、`phase`、`event`
- `request_id`、`tool`、`args`、`observation_summary`
- `prompt_tokens`、`completion_tokens`、`latency_ms`
- `error`（如有）

**绝不记录 API key。**

## 6. 公平性

相同：

- 本地语料（`v1/novels/射雕英雄传/raw`）
- 工具 schema、系统提示、预算、问题
- 评测维度

不同：

- 模型本身
- 提供商的 web search 后端
- 模型自己的检索路径

每个模型跑 2 次；两次都保留，标出更好的一次，用来看稳定性。

## 7. 评测维度

- **检索**：搜索词是否有效、是否找到关键段落、无效搜索次数
- **证据**：引用是否存在、原句是否准确、实体绑定是否正确
- **连贯**：Q2 是否使用 Q1、是否盲目锚定
- **判断**：主观题是否有标准、反方、边界
- **成本**：token、搜索调用、延迟

## 8. 验收标准

### Smoke test

- 模型：`mimo-v2.6-flash`
- 问题：Q1
- 必须发生：web search、至少 1 次本地工具调用、finish 且 citations 有效
- 日志完整

### Full run

- 3 模型 × 2 轮 × Q1/Q2
- 6 组结果全部保存
- 生成对比报告
