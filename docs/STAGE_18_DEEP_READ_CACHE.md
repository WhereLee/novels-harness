# Stage 18：整本书阅读、稳定前缀缓存与进度反馈

## 1. 目标

- 不再用 8 万字顺序采样生成阅读档案；
- 每章读一次，并行概写，断点续跑；
- 分层合并成全书小抄，不限制概写/小抄字数；
- 生成期间显示真实阶段、章节进度、耗时和心跳；
- 聊天请求按“稳定前缀 → 动态内容”排列，尽量命中 provider 前缀缓存；
- 观测每轮 `cached_tokens` / `cache_miss_tokens`；
- 回答腔调只先禁“一半”类笼统说法；
- reasoning 尽量中文。

## 2. 整本书阅读

### 流程

```text
上传 / 切章
  ↓
逐章概写（ThreadPoolExecutor，默认 6 路）
  ↓
分层合并（按实际输出长度分组，不截断）
  ↓
全书小抄 book_brief.md
  ↓
结构化 profile.json
  ↓
ready，进入聊天
```

### 章节概写

- 每章独立一次模型调用；
- 只喂当前章原文，不让并行章节互相污染；
- 提示词只要求讲清楚人物、事件、因果、术语、伏笔；
- **不设字数上限**；
- 每章保存 `summaries/001.json` 等；
- `status=error` 的章节下次运行会重试；
- 已完成章节不会重复调用。

### 分层合并

- `BOOKFRIEND_MERGE_INPUT_CHARS` 只决定“每组合并多少输入”，不是内容截断；默认 40000；
- 合并后的块保存到 `summaries/blocks/L{level}_{index}.json`；
- 已完成块按 `source_seqs` 复用，恢复时不会重跑上一层；
- 合并组并行执行；
- 深度阅读默认使用 DeepSeek Chat，关闭 thinking；
  `BOOKFRIEND_DEEP_READ_PROTOCOL=chat_completions`、
  `BOOKFRIEND_DEEP_READ_MODEL=deepseek-flash`；
- 章节概写不设输出上限；合并/最终小抄使用内部安全输出上限
  （`BOOKFRIEND_MERGE_MAX_TOKENS=4096`、`BOOKFRIEND_BRIEF_MAX_TOKENS=8192`），
  防止单次请求无限生成；
- 后台心跳线程每 10 秒更新 `heartbeat_at`；
- 如果全书小抄仍然超模型窗口，再继续分层；
- 最终 `book_brief.md` 全文保存，不截断。

### 进度

`book.json` 新增：

```json
"progress": {
  "phase": "chapter_summary",
  "message": "正在逐章概写",
  "detail": "刚完成第 1 章《车站》",
  "completed": 1,
  "total": 3,
  "failed": 0,
  "elapsed_ms": 42000,
  "started_at": "...",
  "heartbeat_at": "..."
}
```

前端显示：

- 阶段：逐章概写 / 合并段落 / 生成全书小抄 / 整理阅读档案；
- `completed / total`；
- 已用时间；
- 最近完成/失败章节；
- 进度条；
- 失败章节数。

深度阅读完成前不进入聊天。

## 3. 缓存

### Prompt 顺序

```text
固定 harness 规则
  ↓
全书小抄 book_brief
  ↓
结构化阅读档案（含阅读偏好）
  ↓
压缩摘要（需要时）
  ↓
历史对话
  ↓
当前问题和内部账本
```

规则：

- 稳定内容在前；
- 时间、随机 ID、当前问题、动态账本在后；
- 小抄不在每轮重写；
- 移除了旧的“按用户文本自动追加 overlay”启发式，阅读档案只由 agent 的 `update_reading_profile` 修改，避免每轮悄悄改写缓存前缀；
- 阅读档案更新只让后面的前缀失效；
- 工具 schema 顺序稳定；
- 不为缓存额外发预热请求。

### 真实命中

测试前缀：

- `system_chars = 6954`；
- `brief_chars = 3629`；
- MiMo / DeepSeek 各连续发 3 个问题。

结果：

| Provider | 第 1 次 | 第 2 次 | 第 3 次 |
| --- | --- | --- | --- |
| MiMo flash | input 4643 / cached 0 | cached 4608 | cached 4608 |
| DeepSeek flash | input 4349 / cached 0 | cached 4096 | cached 4096 |

真实聊天会话（最终版本，3 次模型调用）：

```json
{
  "prompt_tokens": 18125,
  "cached_tokens": 17792,
  "cache_miss_tokens": 333,
  "llm_calls": 3,
  "tool_calls": 2
}
```

缓存命中率约 **98.2%**；同一轮内三次调用的缓存命中分别为
`5888 / 5888 / 6016` token，`question_start` 的 `prefix_hash` 保持稳定。

### 观测

`Usage` 新增：

- `cached_tokens`
- `cache_miss_tokens`

每个 `llm_end` trace 记录 `cached_tokens`；session turn 的 `usage` 通过 API 返回。

provider 差异：

- MiMo 按 4096 token 块命中；
- DeepSeek 命中粒度更细；
- 缓存是 best-effort，有过期时间；
- 小抄不足 4096 token 时，MiMo 可能无法命中。

## 4. 聊天进度

- SSE 每 2 秒发 `heartbeat`，带 `elapsed_ms`；
- 前端过程区显示 `在翻书 · 42s`；
- 模型长时间不吐字也能看出连接还活着；
- 停止/错误过程保持展开；
- 独立 `queue.get(timeout=2)` 心跳，不丢正式事件。

## 5. 回答腔调

只加了最小禁句：

- “我接受一半”
- “你一半对一半错”
- “接受一半”

没有增加“第一句必须具体”“必须 2–3 段”“禁止小标题/清单”等硬规则。

如果最终回答仍出现这些词，agent 会带一次修正指令重写，而不是直接做字符串替换。

## 6. Reasoning 中文

system prompt 增加：

> 内部推理、工具计划、最终回答都尽量使用中文；如果模型支持 reasoning，reasoning 也用中文。

实测同一条 prompt：

- MiMo：reasoning 161 字，中文汉字 126；
- DeepSeek：reasoning 114 字，中文汉字 77；
- 两者都从大段英文转为以中文为主。

这不是强制保证，模型仍可能夹英文；但没有做伪造翻译。

## 7. 卡住复盘与恢复

第一次整本阅读在合并阶段停住，进度为：

```text
phase = merge
detail = 第 1 层，第 2/4 组
41/41 章概写完成
heartbeat 约 13 分钟没有更新
```

定位结果：

- 41 章概写已全部写盘，没有丢失；
- 第 1 层合并块已生成 12 个；
- 原合并组约 11–12 万字符，单次请求过大；
- 合并是串行的，一组慢会阻塞全部；
- 合并调用期间没有独立心跳，只有调用前更新一次进度；
- 输出没有上限，模型可能长时间生成，看起来像彻底卡死。

修复：

- 合并输入默认降到 4 万字符；
- 合并组并行，已完成块按 `source_seqs` 复用；
- 增加独立心跳线程；
- 概写/合并/小抄改成流式调用；
- 深度阅读工具调用改用 DeepSeek Chat，关闭 thinking；
- 合并输出 4096 token、最终小抄 8192 token 的内部安全上限；
- 章节概写本身仍不设字数上限。

实测同一 3.5 万字符组：

- MiMo：63 秒，且顶到 4096 输出上限；
- DeepSeek：14.9 秒。

恢复结果：

- 复用 12 个第 1 层块；
- 第 2 层 4 组约 40 秒完成；
- 全书小抄 + 档案生成完成；
- 恢复总耗时 63.6 秒；
- `status = ready`，`book_brief.md` 21,891 字节。

## 8. 验证

### 单测 / 构建

- `98 passed`
- 前端构建通过：JS 251.79 kB / gzip 79.11 kB

### 真实阅读

- 3 章测试书：170.9 秒，3 章概写、全书小抄、结构化档案全部完成；
- 1 章测试书走真实 `_profile_task`：136.5 秒，状态 `ready`，`book_brief.md` 2,437 字；
- 失败章节可继续，已完成章节不重跑（单测覆盖）；
- 深度阅读的 token 用量写入 `deep_read_usage.json`。

### Playwright

- 深度阅读进度页：阶段、`1 / 3 章`、42s、进度条、四个阶段；
- 聊天：首个过程区 42ms，默认展开，reasoning 可见；
- 心跳：过程标题出现 `在翻书 · 2s`；
- 完成：折叠为 `5 步 · 14.4s`，点击可展开；
- 恢复后的《射雕》实聊：首个过程区 45ms，`在翻书 · 1s`，
  折叠为 `8 步 · 44.8s`，展开正常，console error 0；
- 刷新：过程仍在，可展开；
- 停止：过程保持展开；
- 模拟错误：过程保持展开，错误条可重试；
- 移动端：无横向溢出；
- console error / page error：0；
- Lighthouse：Performance / Accessibility / Best Practices / SEO 均 100。

## 9. 边界

- 超长单章的分块阅读尚未做；当前按“整章一次”处理；
- 已有旧书不会自动重读，需要重新上传才会走新流程；
- 深度阅读成本是每本书一次，不能和 8 万字采样相比；
- provider 缓存 TTL 和命中率仍由 provider 控制，项目只负责稳定前缀和观测。
