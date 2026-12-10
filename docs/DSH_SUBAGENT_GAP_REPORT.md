# DSH 子 Agent / Agent Teams 调研与差距报告

> 2026-12-11 后续：本报告是子 Agent 专题的早期版本。Harness 全量源码调研（含每页 DSH 源码证据）
> 已迁移到 [`docs/dsh-wiki/`](dsh-wiki/README.md)。本文件保留为子 Agent 专题附录/历史输入。

Status: research complete, implementation not started  
Date: 2026-12-11  
Reference: `C:\Users\lrs\Desktop\btxt\dsh-src` (DSH developer preview)  
Decision: 子 Agent 生命周期要做完整；本文冻结 DSH 对照、当前差距、目标架构和分期。

## 0. 一句话结论

当前项目**有一个 `research` 工具调用，没有子 Agent 生命周期**。

- `research` 是同步函数：父 Agent 阻塞，子 Agent 跑完即销毁，只返回一段 brief。
- 没有子 Session、没有名字/ID、没有状态机、没有 catalog、没有消息、没有中断、没有恢复、没有容量、没有 UI。
- 产品上还默认关闭，system prompt 明确劝模型不要用。
- DSH 的 `subagent` 是一个 **managed activation tree**：子 Agent 有 durable Session、稳定身份、异步完成通知、可继续对话、可被发现/中断/恢复；Team 和 Workflow 是在这层之上的协调层。

所以差距不是“加一个 parallel 调用”，而是**补一套 agent runtime 的生命周期**。

## 1. DSH 到底提供了什么

### 1.1 Subagent service：统一 activation

DSH 的核心不是某个工具，而是 `@deepseek-ai/dsh-subagent` 这个服务：

- `startActivation()` 接受 provider、label、name、prompt、parent、signal、delivery。
- 返回值是 `{ childId, name, messageId?, result, dispose }`。
- 本地子 Agent 有 durable Session；外部 backend（ACP / Codex / Claude Code / DSH SDK）执行一次，不支持后续消息。
- `result` 在 teardown 和通知之后结算；`dispose()` 只取消这一**次 activation**，不是取消某个 session。
- 子 Agent 有稳定身份：`SessionId` 是执行/授权/持久化身份，`name` 是模型可读名字；根叫 `lead`，子叫 `reviewer`、`reviewer/checker`。
- 默认 `maxDepth=1`、`maxActiveSubagents=8`；容量按整棵 subagent tree 共享，启动/空闲驻留/停止中都占槽。
- 子 Agent 可以 cold resume：从自己的 Session log 恢复 composition、model、permission policy。
- 有统一的 stop reason：`completed` / `aborted` / `error` / `max-tokens` / `refusal`，并带 partial output 和 diagnostic。

关键点：**delegation 是后台 activation，不是一次同步函数调用**。工具调用只等到“子 Agent 已接受任务”就返回。

证据：

- `dsh-src/packages/subagent/subagent/README.md`
- `dsh-src/packages/subagent/subagent/src/types.ts`
- `dsh-src/packages/subagent/subagent/src/manager.ts`
- `dsh-src/packages/subagent/subagent/src/activation.ts`

### 1.2 模型面工具：开始、发现、消息、中断、等待

DSH 把生命周期拆成几组模型工具：

| 工具 | 作用 |
| --- | --- |
| `subagent` / `subagent_fork` | 启动一个子 Agent，立即返回名字；不等结果 |
| `list_agents` | 列出整棵树、容量、每个成员的 running/inactive 状态 |
| `send_message` | 给树内另一个 Agent 发消息；运行中作为 Steer 输入，空闲则启动一轮 |
| `interrupt_agent` | 只停止某个后代当前 turn；子 Agent 仍可继续接消息 |
| `wait_agent` | 等调用者自己的 next-step inbox；不消耗消息、不启动 Agent |

完成时不是父 Agent 轮询，而是 runtime 发 **completion notice**：

- 父 Agent 在线：通知作为一条 user-role 状态消息进入父 Session。
- 父 Agent 空闲：通知会启动父 Agent 的新 turn。
- 父 Agent 忙：通知等下一次输入边界。
- `delivery: 'caller'` 时由 workflow 等程序消费者直接 await，不发父通知。

这就是 DSH 可以“派完继续干别的”，而不是“派完卡住等 90 秒”的原因。

证据：

- `packages/subagent/tool-subagent/README.md`
- `packages/subagent/tool-subagent-control/README.md`
- `packages/core/agent-loop/README.md`（turn/step/inbox、steer、cancel）

### 1.3 子 Agent 的组合与权限

DSH 的子 Agent 不是“同一个 Agent 换个 prompt”：

- `spawn`：全新上下文；继承父的 cwd、provider、model、reasoning effort、output-token limit，可用 `agentOptions` 覆盖。
- `fork`：把父的**已完成 turn** 作为 seed；当前进行中的 turn 不进入子 Agent。
- `agentPreset`：子 Agent 可以有自己的 persona、工具集、权限；spawn 支持独立 preset，fork/外部 backend 不支持。
- 子 Agent 的 permission scope 在启动时固定，不能从子 Session 内部扩大。
- 子 Agent 可以有 `outputSchema`，返回经过校验的 structured output。
- 子 Agent 的模型选择记录在子 Session 的 `model/selection` 事件里，父后续换模型不会改它。

证据：

- `packages/subagent/subagent-spawn-in-process/README.md`
- `packages/subagent/subagent-fork-in-process/README.md`
- `packages/subagent/subagent/README.md` 的 “Child presets / Child model choices / Restoring child composition”

### 1.4 Agent Teams：在 subagent tree 上加共享任务板

`@deepseek-ai/dsh-agent-team` 不创建新的 agent 机制，它复用同一棵树，只加：

- durable shared task board；
- task 的 claim / complete / release / reopen / reassign；
- 依赖 DAG：依赖未完成不能 claim；
- compare-and-set revision，防止 stale overwrite；
- `writeScopes` 重叠警告（advisory，不是锁）；
- Lead 可以给任意可达的 continuable descendant 分配任务；
- Team mode 默认关闭，开启后所有成员拿到同一套 task tools 和 policy。

这说明 DSH 的“多 Agent”不是靠一个巨大的 orchestrator prompt，而是：

1. subagent tree 提供身份、消息、生命周期；
2. Team 提供共享任务状态；
3. Workflow 提供脚本化 fan-out。

证据：

- `packages/team/agent-team/README.md`
- `packages/team/tool-agent-team/README.md`

### 1.5 Workflow：脚本化 fan-out

`@deepseek-ai/dsh-workflow` 让模型写一段 JavaScript：

- `agent(prompt, opts)` 启动子 Agent 并 await 结果；
- `parallel()` / `pipeline()` 组合；
- `phase()` / `log()` 给观察者进度；
- 前台 workflow 阻塞父 turn，后台 `run_in_background` 注册成 job；
- 有 agent 数、并发、结果长度上限；
- 但**没有 journal/resume**，进程重启不能继续 workflow。

它不是“更高级的 subagent”，而是 subagent 之上的批处理编排层。

证据：

- `packages/workflow/workflow/README.md`
- `packages/workflow/tool-workflow/README.md`

### 1.6 支撑这层生命周期的 harness 能力

DSH 的 subagent 能成立，靠的不是单个包，而是这些基础设施：

| 能力 | DSH | 作用 |
| --- | --- | --- |
| Durable session log | `packages/session/*` | 子 Agent 可 resume、fork、回放；模型可见即记录 |
| Jobs | `packages/jobs/jobs` | 后台工作有 id、owner、输出 ring、`job_output/job_list/job_kill`、完成通知 |
| Compaction | `packages/compaction/compaction` | 长会话按 token 压力压缩，summary 进 log；子 Agent 也受益 |
| Goal | `packages/goal/goal` | 一个 Session 一个长期目标，跨 turn/restart |
| Todo | `packages/todo/tool-todo` | 单 Agent 的任务清单；不是 Team 共享板 |
| Inbox / Steer | `packages/core/agent-loop` | 运行中的 Agent 可在 step 边界接收新输入 |
| Session fork / checkpoint | `packages/session/*` | 子 Agent fork、会话分支、恢复 |
| Tool pipeline | `packages/core/tools` | 并发、取消、超时、结果记录、policy |

这些不是“平台洁癖”：没有 durable child Session，就没有 cold resume；没有 inbox，就没有 `send_message`；没有 job/notice，就没有异步完成；没有事件日志，就没有可靠 fork。

## 2. 当前项目实际有什么

### 2.1 主 Agent

`src/bookfriend/agent.py` 的 `BookFriendAgent` 是唯一的 Agent 实现：

- 单轮 `run_question()`，内部 step/tool loop；
- 工具有目录、检索、读章、统计、book memory、wiki、web、ask_user、profile；
- 有 turn 级持久化（`turn_start` / `turn_snapshot` / `turn`）；
- 有手动压缩、token 预算、超时、引用校验、retry；
- 有 SSE、多标签 attach、服务重启 interrupted 收尾。

这部分在“单 Agent 可靠性”上是成熟的，不需要推翻。

### 2.2 现有 `research`

`src/bookfriend/agent.py:_run_research()` 的真实行为：

```python
child = BookFriendAgent(
    self.book, self.provider, self.model,
    max_steps=8, max_tool_calls=6, time_budget_s=90.0,
    mode="research", depth=self.depth + 1, max_depth=self.max_depth,
)
result = child.run_question(task, max_tool_calls=24)
return {"brief": ..., "status": ..., "tool_trace": ..., "usage": ...}
```

它具备的：

- 子 Agent 有独立 system prompt（`build_research_prompt`）；
- 工具被限制到只读原文集合；
- 有独立 step/tool/时间预算；
- usage 会折回父 usage；
- 返回 brief、status、tool_trace、usage。

它不具备的：

- 没有 child id / name / session / catalog；
- 没有 activation 状态机；
- 没有独立 transcript 持久化；
- 没有异步：父 Agent 在 tool call 里同步等子 Agent 结束；
- 没有 completion notice / idle wake；
- 没有 `send_message` / `list` / `interrupt` / `wait`；
- 没有 cold resume；
- 没有 structured output schema（brief 只是字符串）；
- 没有 per-child model / preset / permission；
- 没有 capacity / 并发；
- 父 Agent cancel 不传入子 Agent（`run_question` 没收到 `cancel_check`），所以点“停止”后子 Agent 可能继续跑到 90 秒；
- 子 Agent 死亡/异常没有统一 stop reason；
- 没有 UI，只有一行“在串几条线索”；
- 没有 per-child metrics/trace 留存。

### 2.3 产品上等于关闭

- `BOOKFRIEND_ENABLE_RESEARCH` 默认 `off`（`agent.py` 构造器）。
- `prompts.py` 明确写“本产品默认不派 research 子 Agent；search_text/read_chapter 足够串多章”。
- `max_depth` 默认 1，子 Agent 不能再派。
- 文档里也把它描述为“默认关闭，按需开启”。

结论：现在不是“子 Agent 做得不够好”，而是**还没有把它当成产品能力**。

### 2.4 当前已经有的、可以复用的地基

不要从零造：

- `TurnRuntime`：单 turn 的事件日志、SSE、取消、快照、attach；
- `SessionStore`：append-only JSONL、final turn、active turn、compaction；
- `SessionManager`：一本书下的多会话、meta、列表；
- `BookPage` / `useTurnStream`：刷新恢复、active turn attach、停止/重试；
- `_recover_interrupted_turns()`：服务重启把 open turn 收尾为 interrupted；
- `research` 子 Agent 的只读工具过滤和 research prompt。

这些可以直接升级成“子 Agent 也是一个 Session + 一个 TurnRuntime”，不需要另起一套运行时。

## 3. 差距矩阵

严重度：

- **P0**：没有它就不能称为“子 Agent 生命周期”；
- **P1**：标准能力，缺了会明显不好用；
- **P2**：平台/规模化能力，可以按需求后置。

### 3.1 核心生命周期

| 能力 | DSH | 当前 | 差距 | 优先级 |
| --- | --- | --- | --- | --- |
| 子 Agent 身份 | durable SessionId + name | 无 | 每次调用临时对象 | P0 |
| Activation 状态机 | starting/resident/stopping/settled，start/end 事件 | 无 | 只有同步函数调用 | P0 |
| 异步 delegation | 工具立即返回 name | 父 Agent 阻塞 | 父 turn 被 90s 子任务拖住 | P0 |
| 完成通知 | completion notice，idle 父可被唤醒 | 无 | 只能同步拿返回值 | P0 |
| 取消传播 | signal 绑定 activation；dispose 等清理 | 父 cancel 不传子 | 停止不彻底 | P0 |
| 失败语义 | completed/aborted/error/max-tokens/refusal + diagnostic | `status` 字符串 | 没有统一映射 | P1 |
| 生命周期事件 | `subagent/start` / `subagent/end` | 无 | UI/指标无法观察 | P1 |
| 容量 | 整棵树共享 `maxActiveSubagents=8` | 无 | 可无限/不可控 | P1 |
| 深度 | 默认 1，工具可在 cap 处报错 | `max_depth=1` | 有雏形，但没有 runtime notice/绝对 cap | P1 |
| 恢复 | cold resume 子 Session | 无 | 进程重启子 Agent 消失 | P1 |

### 3.2 控制面

| 能力 | DSH | 当前 | 差距 | 优先级 |
| --- | --- | --- | --- | --- |
| 列表/发现 | `list_agents` 返回树、容量、状态 | 无 | 用户/父 Agent 都看不到子 Agent | P0 |
| 发消息 | `send_message`，运行中 Steer / 空闲启动 | 无 | 不能追问、不能纠偏 | P0 |
| 中断 | `interrupt_agent` 只停当前 turn | 无 | 只能等或杀进程 | P0 |
| 等待 | `wait_agent` 等自己的 inbox | 无 | 没有 inbox 概念 | P1 |
| 命名 | 根 lead，子 name 唯一，路径名 | 无 | 无法引用 | P1 |
| 权限 | 树内 authority，祖先才能中断 | 无 | 没有授权模型 | P1 |
| UI | 子 Agent 树/任务板/子 transcript | 一行状态 | 不可观察、不可操作 | P0 |

### 3.3 上下文与组合

| 能力 | DSH | 当前 | 差距 | 优先级 |
| --- | --- | --- | --- | --- |
| spawn / fork | 新上下文 / 父已完成 turn seed | 只有 fresh（同 book 对象） | 不能基于当前对话派子任务 | P1 |
| 独立 preset | persona、工具、权限 | 固定 research prompt + 只读 allowlist | 子 Agent 类型不可扩展 | P1 |
| 模型选择 | 子 Session 记录 provider/model/effort | 跟父同一个 model | 不能“便宜模型做检索” | P2 |
| 结构化输出 | JSON Schema 校验 | brief 字符串 | 父 Agent 要自己解析 | P1 |
| 上下文边界 | 子 Agent 默认看不到父对话（fork 才看） | 子 Agent 只拿到 task 字符串 | 边界基本对，但没有显式语义 | P2 |
| 工作目录 | cwd 继承/覆盖 | 不适用（书库） | 书友场景可忽略 | — |

### 3.4 持久化与可恢复

| 能力 | DSH | 当前 | 差距 | 优先级 |
| --- | --- | --- | --- | --- |
| 子 Session | durable JSONL/SQLite，可 resume | 无 | 子 Agent 结束后不可查 | P0 |
| 父-owned catalog | `subagent/catalog` 记录成员 | 无 | 刷新后不知道派过谁 | P0 |
| 事件粒度 | turn/step/message/tool call/result | turn 级 + 快照 | 不能精确回放子 Agent | P1 |
| 中断恢复 | 进程重启后标记 interrupted，可 resume | 主 turn 有；子 Agent 无 | 子 Agent 直接丢失 | P0 |
| Fork | 从父 log 已完成 turn 复制 | 无 | 不能“接着这段聊” | P1 |
| 压缩 | 正式 compaction + checkpoint | 手动压缩 + 旧工具结果裁剪 | 子 Agent 长任务会涨上下文 | P1 |

### 3.5 协调层

| 能力 | DSH | 当前 | 差距 | 优先级 |
| --- | --- | --- | --- | --- |
| 共享任务板 | Team：CAS、依赖、owner、writeScopes | 无 | 多子 Agent 无法分工 | P2 |
| 并行 fan-out | workflow `parallel/pipeline` | 无 | 只能串行 | P2 |
| 后台 job | jobs registry + `job_output/job_kill` | 只有 turn runtime | 不能统一管理长任务 | P1 |
| 任务清单 | todo_write | 无（只有 turn state） | 主/子 Agent 都没有计划面 | P2 |
| 长期目标 | goal service | 无 | 不适合书友单轮节奏 | P2 |

### 3.6 观测与质量

| 能力 | DSH | 当前 | 差距 | 优先级 |
| --- | --- | --- | --- | --- |
| 子 Agent transcript | 可打开、可继续 | 无 | 无法审计证据 | P0 |
| 子 Agent 指标 | lifecycle + usage | 折回父 usage | 无法知道哪个子 Agent 慢/贵 | P1 |
| 错误诊断 | stop reason + diagnostic | 字符串 status | 失败不可分类 | P1 |
| 测试 | activation/lifecycle/control 单测 | 只有 `_run_research` 单测 | 生命周期没有验收 | P0 |

## 4. 目标架构（按本项目落地）

### 4.1 不抄的部分

- 不引入 Cordis / plugin tree / profile / bundle。
- 不做多进程、跨进程 lease、durable mailbox（单进程本地产品）。
- 不做 cwd/worktree、ACP/Codex/Claude Code backend（书友没有代码工作区）。
- Team / Workflow 先不做，等核心生命周期稳定且有真实需求。
- Goal 不做自动 continuation；书友仍是“用户说一句，书友回一句”。

### 4.2 要抄的核心

把“子 Agent”建模成：

```text
Book
  └─ Session (main)
       ├─ Turn (main)
       ├─ Subagent catalog record
       └─ Session (child, kind=research)
            ├─ Turn (child)
            └─ Activation (process-local)
```

建议的数据模型：

**Session meta 增加：**

- `kind`: `main` | `subagent`
- `parent_session_id`
- `parent_turn_id`
- `name`（树内唯一，根 `lead`）
- `status`: `running` | `idle` | `stopped` | `error` | `interrupted`
- `activation_id`（最近一次，不是持久身份）

**JSONL 增加：**

- `subagent_start`：父 Session 记录 child id/name/parent turn/task label
- `subagent_result`：父 Session 记录 stop reason、brief、usage、diagnostic
- `subagent_message`：父子之间的 durable 消息（from/to/kind/content）
- 子 Session 自己仍然用现有 `turn_start` / `turn_snapshot` / `turn`

**进程内 registry：**

- `ActivationRegistry`：child_id -> { activation_id, parent_session_id, runtime, cancel_event, capacity slot, status, result future }
- 与现有 `_turn_runtimes` 并列，但 key 是 child session id；一个 child 最多一个 live activation。
- 服务重启：没有 live activation 的 `running` 子 Session 收尾为 `interrupted`，保留问题/草稿/最后 turn。

**API 草案：**

- `POST /api/sessions/{id}/subagents` → `{ child_id, name, status }`（立即返回）
- `GET /api/sessions/{id}/subagents` → tree + capacity + status
- `GET /api/sessions/{child_id}` → 子 Session 详情（复用现有 session API）
- `POST /api/subagents/{child_id}/messages` → 接受消息，返回 message_id
- `POST /api/subagents/{child_id}/interrupt` → 只停当前 turn
- `POST /api/subagents/{child_id}/resume` → cold resume
- `GET /api/subagents/{child_id}/turns/{turn_id}/stream` → 复用 SSE

**模型工具：**

- `research` 改成：提交后立即返回 `started subagent <name>`，不再阻塞父 turn。
- 新增（或后续）`list_agents`、`send_message`、`interrupt_agent`、`wait_agent`。
- 子 Agent 默认看不到父对话；`fork` 模式才 seed 父已完成 turn。
- `research` 子 Agent 的 brief 用 JSON Schema 约束：`{ summary, evidence: [{chapter, lines, quote}], open_questions }`。

**完成语义：**

1. 子 Agent turn 结束，写子 Session final turn。
2. 写父 Session `subagent_result`。
3. 如果父 Session 有 active turn：作为 inbox 消息，在下一个 step 边界注入。
4. 如果父 Session idle：
   - 标准 DSH：自动开一个父 turn，把 completion notice 作为 user-role 内部消息。
   - 书友产品建议：默认自动开，但 UI 明确显示“子 Agent 回来了，书友继续整理”；设置里可以关。
5. 父 Agent 的最终回答引用子 Agent 的证据时，仍要自己 `read_chapter` 回读关键引文（现有原则不变）。

**取消语义：**

- 用户停止父 turn：只停父 turn，不自动杀子 Agent（DSH 也允许子 Agent 继续）；UI 提供“也停止子 Agent”。
- 用户停止子 Agent：只停子 Agent 当前 turn，子 Session 保留，可继续。
- 删除父 Session：级联停止并标记子 Session；或至少禁止删除有 live 子 Agent 的父 Session。
- 服务关闭：标记所有 live activation `interrupted`，不假装完成。

**容量/深度：**

- `BOOKFRIEND_SUBAGENT_MAX_ACTIVE=4`（先 4，DSH 默认 8）。
- `BOOKFRIEND_SUBAGENT_MAX_DEPTH=1`；子 Agent 工具里不出现 `research`。
- 达到 cap 时返回 typed error，不排队（和 DSH 一致，避免父等自己的槽）。
- 每个 child 的 step/tool/time 预算独立，并有硬上限。

### 4.3 分阶段

**Phase 0（已完成）**

- 删除“边查边说”旁白；过程只保留状态行。

**Phase 1：最小但完整的生命周期（P0）**

- 子 Session 持久化 + meta。
- `research` 异步启动，立即返回 name。
- `subagent_start` / `subagent_result` 父记录。
- `ActivationRegistry` + 状态机 + 取消传播。
- 子 Session 详情 API + 子 Agent 卡片/状态。
- 服务重启 interrupted 收尾。
- 验收：刷新页面子 Agent 还在跑；父 turn 不被阻塞；停止父/子有明确结果；重启后子 Agent 显示 interrupted 可重试。

**Phase 2：控制面（P0/P1）**

- `list_agents` / `send_message` / `interrupt_agent` / `wait_agent`。
- 命名、树路径、权限（祖先才能中断）。
- cold resume。
- 完成通知 + idle 父唤醒。
- 容量/深度、structured output、per-child model/preset。
- UI：子 Agent 列表、打开 transcript、发消息、停止。
- 验收：多子 Agent 并行；一个失败不影响另一个；父空闲时 completion 能继续回答；子 Agent 重启后可继续。

**Phase 3：协调层（P2，按需求）**

- Team task board（如果出现“多个子 Agent 分工一本大书”的真实需求）。
- Workflow fan-out（多章节审计、多人物质询）。
- 后台 job registry（如果长任务种类变多）。
- 验收：任务依赖、CAS、write scope 警告；workflow 可取消、可观察。

## 5. 关键设计判断

1. **子 Agent 必须是 Session，不是临时对象。**
   没有 durable Session，就没有 resume、fork、审计、UI、消息。现有 `SessionStore` 已经能复用。

2. **异步是标准，不是优化。**
   同步调用会让父 turn 被一个 90 秒子任务拖死，也无法并行。DSH 的核心价值就是“派完继续干/结束 turn，完成再唤醒”。

3. **完成通知比返回值重要。**
   父 Agent 不应该轮询；runtime 负责把结果送到父的 inbox。否则只是“函数调用”，不是生命周期。

4. **子 Agent 需要自己的工具/权限/模型边界。**
   当前 research 的只读 allowlist 是好起点；下一步把它变成 preset/角色，而不是在 `BookFriendAgent.__init__` 里堆 if。

5. **不要先做 Team/Workflow。**
   核心 activation 没稳定前，Team 只是给一个不存在的树加任务板。先把 spawn/消息/中断/恢复做对。

6. **保留现有产品原则。**
   子 Agent 的 brief 不是原文；关键引文父 Agent 仍要回读。子 Agent 不能替父 Agent 下最终判断。

## 6. 验收清单（实现时用）

### 单元/集成

- [ ] 创建子 Session：meta、catalog、name、parent turn。
- [ ] activation 状态：starting → running → idle/stopped/error；重复 child id 拒绝。
- [ ] depth cap：子 Agent 工具列表没有 `research`；超限返回 typed error。
- [ ] capacity：第 N+1 个返回 `ACTIVATION_LIMIT_REACHED`，不排队。
- [ ] 取消：父 stop 只停父；子 stop 只停子 turn；dispose 等清理。
- [ ] 完成通知：父忙时进 inbox；父空闲时启动父 turn（或按配置显示通知）。
- [ ] 重启：live child 标记 interrupted；保留 turn/draft；可 resume。
- [ ] 消息：send/accept/id；运行中 Steer，空闲启动。
- [ ] 失败：error/aborted/max-tokens/refusal + diagnostic；partial output 保留。
- [ ] structured output：schema 校验失败返回错误，不假装成功。
- [ ] 级联：删除父 Session 停止子 Agent；服务关闭不留下伪 running。

### 浏览器

- [ ] 派 research 后父 turn 立即恢复输入，子 Agent 卡片显示 running。
- [ ] 刷新页面：父问题、子 Agent 卡片、子 Agent 草稿都在。
- [ ] 多标签：两个标签看到同一个子 Agent 状态。
- [ ] 打开子 Agent transcript，看到工具调用和证据。
- [ ] 停止子 Agent：父回答不被杀；子状态 stopped。
- [ ] 子 Agent 完成：父 Agent 收到 notice 并继续回答；没有重复 notice。
- [ ] 服务 kill/restart：子 Agent 显示 interrupted + 重试/恢复；无 console error。

### 指标

- [ ] 每个 child 的 tokens、elapsed、tool calls、stop reason。
- [ ] 父/子 usage 不重复计数。
- [ ] `/api/metrics` 能看到 subagent 维度。

## 7. 开放问题

1. **父空闲时是否自动开 turn？**
   DSH 标准是自动；书友产品可能不希望后台烧 token。建议默认自动，设置可关，并在 UI 明示。

2. **子 Agent 的 transcript 是否对用户可见？**
   建议可见（至少 research 证据和工具轨迹），否则无法审计“它到底查了什么”。

3. **子 Agent 是否允许写阅读档案/知识库？**
   当前 research 只读。建议保持只读；写操作只能由主 Agent 做，避免子 Agent 越权。

4. **Team/Workflow 的真实需求是什么？**
   如果只是“串几章”，单 research 子 Agent 足够；如果要做“多人物质询/全书审计”，再上 fan-out。不要为了架构完整先做协调层。

5. **子 Agent 的保留策略？**
   建议保留最近 N 个 research 子 Session（例如 50），其余归档；父 Session 的 catalog 保留引用，详情可懒加载。

## 8. DSH 源码索引

| 主题 | 路径 |
| --- | --- |
| Subagent 服务与生命周期 | `dsh-src/packages/subagent/subagent/README.md` |
| 公共类型 | `dsh-src/packages/subagent/subagent/src/types.ts` |
| Manager / activation | `dsh-src/packages/subagent/subagent/src/manager.ts`, `activation.ts` |
| 委派工具 | `dsh-src/packages/subagent/tool-subagent/README.md` |
| 控制工具 | `dsh-src/packages/subagent/tool-subagent-control/README.md` |
| spawn / fork | `dsh-src/packages/subagent/subagent-spawn-in-process/README.md`, `subagent-fork-in-process/README.md` |
| Agent Teams | `dsh-src/packages/team/agent-team/README.md`, `tool-agent-team/README.md` |
| Workflow | `dsh-src/packages/workflow/workflow/README.md`, `tool-workflow/README.md` |
| Jobs | `dsh-src/packages/jobs/jobs/README.md` |
| Compaction | `dsh-src/packages/compaction/compaction/README.md` |
| Goal | `dsh-src/packages/goal/goal/README.md` |
| Todo | `dsh-src/packages/todo/tool-todo/README.md` |
| Turn/step/inbox | `dsh-src/packages/core/agent-loop/README.md` |

## 9. 结论

DSH 值得抄的不是“多 Agent”这个口号，而是：

- 子 Agent 是一个有身份、有 Session、有生命周期的 activation；
- 委派是异步的，完成通过 notice 回到父的 inbox；
- 父/子都能发现、消息、中断、恢复；
- 容量、深度、权限、失败语义是 runtime 的事，不是 prompt 的事；
- Team/Workflow 是上层协调，不是第一层。

当前项目已经有 turn 恢复、Session JSONL、SSE、只读 research 子 Agent 这些地基。下一步应该把它们升级成 **child Session + ActivationRegistry + 异步完成通知 + 控制面 + UI**，而不是继续在 `_run_research()` 里加参数。
