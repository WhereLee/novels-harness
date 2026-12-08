# 第一阶段：Token 预算与手动压缩

- 时间：2026-12-08 04:44:04 +08:00
- 分支：`feat/book-map-redesign`
- 范围：harness 第一阶段
- 状态：已实现，待提交与打 tag

---

## 一、这一阶段做了什么

把上下文预算从“字符”改成“token”，并补上：

1. 独立的 token 估算器；
2. 650K 输入预算配置；
3. 用真实 `prompt_tokens` 校准估算；
4. 自动压缩按 token 阈值触发；
5. 工具结果按 token 预算压缩；
6. 手动压缩 API；
7. 会话上下文检查 API；
8. 前端上下文面板与“压缩到现在”入口；
9. 聊天自动滚动：用户上滑后停止跟随，回到底部恢复，新一轮重置。

压缩只影响发给模型的上下文，不删除 session 原始记录。

---

## 二、配置

```text
BOOKFRIEND_CONTEXT_TOKENS=650000
BOOKFRIEND_OUTPUT_RESERVE_TOKENS=65536
BOOKFRIEND_COMPACT_AT_TOKENS=520000
BOOKFRIEND_KEEP_RECENT_TOKENS=120000
BOOKFRIEND_TOOL_RESULT_TOKENS=120000
BOOKFRIEND_COMPACTION_SUMMARY_TOKENS=12000
```

说明：

- `CONTEXT_TOKENS`：单次请求允许的输入预算；
- `OUTPUT_RESERVE_TOKENS`：给输出预留的预算，与当前 `max_output_tokens=65536` 对齐；
- `COMPACT_AT_TOKENS`：达到该估算值触发自动压缩；
- `KEEP_RECENT_TOKENS`：压缩时保留最近对话的原文预算；
- `TOOL_RESULT_TOKENS`：一轮工具结果进入上下文的总预算；
- `COMPACTION_SUMMARY_TOKENS`：生成摘要时的输出上限。

校验规则：

- `compact_at_tokens < context_tokens`；
- `keep_recent_tokens < compact_at_tokens`；
- `tool_result_tokens <= context_tokens`；
- `compaction_summary_tokens < compact_at_tokens`。

不合法配置会在构造预算时直接报错，不静默降级。

---

## 三、Token 估算

新增 `src/bookfriend/context.py`。

### 1. 本地保守估算

不引入 tokenizer 依赖，按字符类型加权：

- 中文、日文、韩文等宽字符：约 1 token/字；
- ASCII 字母数字：约 0.28 token/字符；
- 空白：0.25；
- ASCII 标点：0.55；
- 其他标点：0.9；
- 每条消息加固定开销；
- 工具 schema 单独计入；
- 最终乘 1.06 安全系数。

### 2. 真实 usage 校准

每次主模型调用：

1. 先算 `prompt_estimate_raw`；
2. 调用后拿 provider 的 `prompt_tokens`；
3. 用 `actual / raw` 更新校准倍率（EMA，alpha=0.25）；
4. 校准倍率限制在 `0.55 – 1.6`；
5. `llm_end` trace 记录：
   - `prompt_tokens`
   - `prompt_estimate_raw`
   - `prompt_estimate_tokens`
   - `calibration`

跨轮校准：

- `SessionStore.token_calibration()` 从最近 8 条 `llm_end` 读取
  `prompt_tokens / prompt_estimate_raw`；
- 取中位数；
- 下一次构造 agent 时传入。

估算只用于压缩决策；计费仍以 provider usage 为准。

---

## 四、自动压缩

`BookFriendAgent._maybe_compact(history, usage, system_prompt=..., force=False)`：

1. 估算 `system + history + tool schemas`；
2. 超过 `compact_at_tokens` 才触发；
3. 保留最近 `keep_recent_tokens` 的原文；
4. 更早的对话交给模型生成摘要；
5. 摘要写成 system message，前缀：
   `[早期对话摘要，自动压缩；具体原文可用工具重查]`
6. 原始 session 不删除；
7. 压缩事件写入 trace 和 session 的 `history`。

摘要失败或触发过滤时，使用规则压缩作为 fallback，不阻断当前回合。

---

## 五、工具结果预算

`_compact_tool_messages()` 改为按 token 估算：

- 所有 tool role 消息合计超过 `TOOL_RESULT_TOKENS` 时；
- 从最旧的开始压缩；
- `read_chapter` 文本截断；
- `search_text` 命中数截断；
- `web_search` brief 截断；
- 完整工具结果仍在 session/trace 中保留。

触发时写入 trace：

```json
{
  "event": "tool_result_compacted",
  "before_tokens": 150000,
  "after_tokens": 118000,
  "budget_tokens": 120000,
  "compacted_messages": 2
}
```

---

## 六、手动压缩

### API

```text
GET  /api/sessions/{session_id}/context
POST /api/sessions/{session_id}/compact
```

`GET /context` 返回：

- 当前估算 token；
- raw 估算；
- 校准倍率；
- 消息数和轮数；
- 预算配置；
- 最近一次压缩（自动或手动）。

`POST /compact`：

- 同一会话正在流式回答时返回 409；
- 使用同一套压缩器；
- `force=True`，但最近对话仍在保留预算内时返回 `compacted=false`；
- 摘要后变长时不写入，保留原样；
- 成功写入一条 `type=compaction` 记录：

```json
{
  "type": "compaction",
  "manual": true,
  "history": ["..."],
  "before_tokens": 534000,
  "after_tokens": 98000,
  "covered_turns": 12,
  "kept_messages": 6,
  "dropped_messages": 40,
  "summary": "...",
  "summary_chars": 420,
  "mode": "model",
  "model": "mimo-flash"
}
```

### 会话读取

`SessionStore.messages()`：

- 按文件顺序扫描；
- 最新的 `type=turn` 且带 `history`，或 `type=compaction` 记录；
- 用该记录的 `history` 作为前缀；
- 追加其后的 turn；
- 原始 turns 不删除；
- UI 刷新后仍能看到全部历史。

---

## 七、前端

聊天头部新增“上下文”入口：

- 显示已用百分比；
- 面板显示当前 / 650K token；
- 显示压缩线、最近保留、工具结果、输出预留；
- 显示最近一次压缩前后 token；
- “压缩到现在”两次确认；
- 压缩中禁用按钮；
- 压缩后提示 `已压缩：X → Y token`；
- 不删除原始消息。

自动滚动：

- 默认跟随；
- 用户主动上滑后停止跟随；
- 回到底部恢复；
- 新一轮开始时重置为跟随。

---

## 八、验证

### 自动测试

```text
107 passed
```

覆盖：

- 预算默认值与 env 解析（支持 `650K` 写法）；
- 非法预算顺序；
- 中文保守估算；
- 工具 schema 计入；
- usage 校准；
- 自动压缩触发、保留最近、fallback；
- `run_question` 中自动压缩；
- 工具结果 token 压缩；
- 手动压缩 API 与会话持久化；
- 最新 compaction 前缀重建；
- 自动压缩 trace 的回读。

### 真实会话

当前《射雕英雄传》会话：

```text
turns = 2
context tokens = 5,673
budget = 650,000
calibration = 1.0（旧 trace 没有估算字段）
```

临时会话真实提问：

```text
问题：郭靖的师父是谁？只答一句。
耗时：16.3s
LLM 调用：2
工具调用：2
prompt_tokens：9,042
cached_tokens：5,696
```

估算校准：

```text
第 1 次调用：raw 3,884.97 → actual 2,955，calibration 0.9402
第 2 次调用：raw 7,476.61 → actual 6,087，calibration 0.9087
会话回读：calibration 0.7874
```

结论：估算偏保守，校准会随真实 usage 下修；第一次请求没有历史校准时会略高估，这是预期行为。

### 浏览器

- 上下文入口显示 `1%`；
- 面板显示 `5,673 / 650K token`；
- 压缩线 520K、最近保留 120K、工具结果 120K、输出预留 65.5K；
- 二次确认出现并可取消；
- console error 0。

---

## 九、已知限制

1. 估算器是字符加权，不是 tokenizer；只能保证偏保守，不保证逐 token 精确。
2. 还没有用真实的 520K 历史触发过自动压缩；当前通过低阈值单元测试和 `run_question` 集成测试覆盖。
3. 输出预留目前是预算声明，未和模型窗口做动态校验；换模型时需要同步检查。
4. 压缩后必然产生一次前缀缓存 miss，这是预期行为。
5. 手动压缩是同步请求；超长会话生成摘要时，HTTP 请求会等待。
6. 没有做“固定/置顶消息”和“压缩摘要可编辑”。

---

## 十、下一阶段

后续顺序已更新为“知识层优先”，详见：

`docs/KNOWLEDGE_EVOLUTION_20261209-015317.md`

当前计划：

1. 知识层 substrate：Journal / Wiki / 阅读先验；
2. Journal 写入与压缩交接；
3. Librarian 候选抽取；
4. 阅读先验进化选择；
5. 评测飞轮；
6. SQLite 迁移；
7. 多用户/共享知识/业务反哺（未来）。

SQLite 延后到知识层稳定之后；Redis 仍不引入，等出现多实例、队列、锁、限流、跨实例 SSE 时再考虑。
