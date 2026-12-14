# DeepSeek Harness (DSH) 对照

> 历史记录（2026-12-11 快照）：下文"我们当前"列已被后续 V1 迁移超越；现状以 `docs/dsh-wiki/` 正式调研与代码为准。本文仅保留设计理由。

## 我们看的是什么

- 仓库：`deepseek-ai/deepseek-harness`（MIT，developer preview）
- 架构：Cordis 的“everything is a plugin”；profile / bundle / patch 组合
- 核心：durable session log、agent loop（turn/step）、tool pipeline、goal/todo/plan、compaction、subagent
- 规模：2.5 万+ 文件，30k+ commits；它解决的是平台级问题，不是单产品问题

我们只读源码和文档，不运行 DSH，也不把它的架构搬进来。

## 对照表

| DSH | 我们当前 | 结论 |
| --- | --- | --- |
| Durable session log：模型可见即记录 | `result.json` / `trace.json`，对话状态在内存 | **借鉴**：轻量 JSONL 会话日志 |
| Goal：每个 session 一个持久目标 | `state.topic` / `turn` | **借鉴**：一句话 goal |
| Todo：session 任务清单 | 无 | **借鉴**：内部 2～5 条 todo |
| Compaction：summary + 最近窗口 | 只压缩旧工具结果 | **借鉴**：阈值触发摘要 |
| Tool pipeline：policy/guard/timeout/parallel | 直接函数 + 工具次数上限 | 部分借鉴：保留轻量 guard，不做完整管线 |
| Subagent tree / Agent Teams | 一次性同步 research 调用 | **已落地**：运行时在 `src/bookfriend/harness/subagent`，调研见 `docs/dsh-wiki/09-subagents.md` |
| Cordis / plugins / profiles / bundles | 两个 Python 包 | **不借鉴** |
| Goal auto-rounds / plan mode | 无 | **不借鉴** |

## 3 条值得借鉴

### 1. Durable session log

DSH 的硬规则是“模型可见即记录”：每个 turn/step、assistant 消息、tool call/result 都进 append-only log，历史从 log 派生，不靠内存拼。

我们现在的 `dialogue.json` 只是结果快照，不能 resume、fork、回放。建议加一个轻量 `session.jsonl`：

```text
turn/start
user/message
assistant/message
tool/call
tool/result
goal/change
todo/write
compaction/summary
turn/end
```

不做到 DSH 那种事件溯源平台，只做到：**可恢复、可回放、可审计**。

### 2. Goal 和 Todo 分开

DSH 把两者分得很清：

- **Goal**：一个 session 一个长期完成目标，有 active/paused/blocked/complete 四态，跨重启保留。
- **Todo**：一个 session 的任务清单，`todo_write` 整表替换，单 owner，可选 stale reminder。

我们的 `state` 只有 topic/turn，没有“这次对话到底要解决什么”。建议：

- `goal`：一句话，例如“帮用户形成对黄药师的多面判断，而不是说服他”。
- `todos`：只在复杂题内部用 2～5 条，例如“查弟子事件 / 查旋风扫叶腿 / 查黄蓉死讯 / 组织判断”。
- **不显示给用户**，也不做自动 continuation；它只是主 Agent 的工作台。

这能防止复杂题散查，也能让“先短后深”有落点。

### 3. Compaction

DSH 的 compaction 是正式能力：按 token 压力把旧历史压成一条 summary，保留最近窗口，summary 也进 log；还支持 overflow 后压缩重试。

我们现在只截断旧工具结果，对话历史仍会无限增长。建议：

- 到 prompt 预算的 60%～70% 时触发；
- 把较早的 user/assistant/tool 压成一段“对话摘要 + 已确认事实 + 未解决问题”；
- 保留最近 6 轮；
- summary 写进 `session.jsonl`，可回放；
- 用 thinking disabled 的模型调用做摘要，避免又变成深度思考。

## 3 条不借鉴

### 1. Cordis / everything-is-a-plugin

DSH 把模型适配器、工具注册、session log、agent loop 全部做成可替换插件，配 profile/bundle/patch/HMR。这是平台级设计，适合多产品、多宿主、多团队。

我们只有一个书友场景、一个主 Agent、六个工具。现在上插件树，会把时间花在配置、生命周期、热重载和依赖治理上，而不是对话质量。**不抄。**

### 2. Subagent tree / Agent Teams

> 2026-12-11 决定修正：这一项不再“不借鉴”。产品明确要求做完整的子 Agent
> 生命周期；现有 `research` 只是一次性同步调用，不是 DSH 那种 managed
> activation。详细差距、目标架构和分期在
> [`dsh-wiki/09-subagents.md`](dsh-wiki/09-subagents.md)。Team / Workflow
> 仍按需求后再加，不先铺平台。

DSH 有 subagent provider seam、depth/capacity、local/external children、agent teams。它适合并行研究、长任务、代码库探索。

我们的多轮对话目前单 Agent 19～36s，瓶颈是模型生成，不是并行度。现在拆子 Agent 会增加上下文交接、延迟和成本，还会让“书友感”变差。**等出现真正的并行研究需求再说。**

### 3. Goal auto-rounds / plan mode

DSH 的 goal 可以自动 continuation，plan mode 会先探索、设计、等用户批准。

书友产品不应该在用户没说话时自动继续烧 token；plan mode 也容易把回答推向“报告/方案”格式。我们保留“用户说一句，书友回一句”的节奏。**不抄。**

## DSH 验证了什么

- 持久 log 是长会话的基础，不是可选项。
- goal 和 todo 是两种不同状态，不能混成一个“任务列表”。
- compaction 必须是策略，不是随手截断。
- 工具需要 policy/guard；我们现在的“最多 N 次工具 + 可选 verifier”是它的轻量版。
- 平台复杂度应该由产品需求驱动，不是由“看起来 agentic”驱动。

## 给我们的结论

**先补三件基础设施：session log、goal/todo、compaction。**  
不加 Cordis、不加自动 continuation；子 Agent 生命周期已转为“要做”，按
`dsh-wiki/09-subagents.md` 的分期推进。

这三件做完，再决定是否做 API/Java 控制面/前端；那时我们才知道要包装的到底是什么。
