# DSH Harness Wiki

> 对 DeepSeek Harness（DSH）生产源码的结构化研究，以及当前 `novels-harness` 项目的对齐方案。
> 这不是 DSH 教程，也不是功能清单。每条实现结论都带 DSH 源码片段；每条“我们应该怎么做”都标为判断。

## 0. 研究对象

| 项 | 值 |
|---|---|
| DSH 源码根 | `C:\Users\lrs\Desktop\btxt\dsh-src` |
| Commit | `da0d9842537f4ce472691d53ad9467eaa5a0b0a8` |
| 版本线索 | `0.2.3-alpha.4` |
| 当前项目 | `C:\Users\lrs\Desktop\btxt\v2` |
| 研究目标 | 对齐 DSH 的 agent harness 语义，为当前项目重建边界；长文本能力后置 |
| 证据审计 | `python docs/dsh-wiki/tools/verify_evidence.py`（当前 0 missing / 0 bad range / 0 snippet miss） |

## 1. 先读哪几页

### 只想看结论

1. [01-system-map](01-system-map.md) 的“结论摘要”
2. [15-current-gap](15-current-gap.md) 的 P0 表
3. [16-target-architecture](16-target-architecture.md) 的 10 条不变量
4. [17-migration-saas](17-migration-saas.md) 的分阶段迁移

### 想理解 DSH 运行时

1. [03-session](03-session.md) — 事件日志、surface、fork、repair
2. [04-persistence](04-persistence.md) — `SessionPersistence`、JSONL/SQLite、checkpoint、projection
3. [05-agent-loop](05-agent-loop.md) — turn/step、inbox、cancel、request 组装
4. [06-tools](06-tools.md) — registry、pipeline、batch、presentation
5. [07-context](07-context.md) — prompt sections、runtime context、token meter
6. [08-compaction](08-compaction.md) — surface replace、bracket、tool pairing

### 想看多 Agent / 编排

1. [09-subagents](09-subagents.md) — activation、provider、control、catalog
2. [10-orchestration](10-orchestration.md) — jobs、teams、workflow、goal、todo
3. [11-api-client](11-api-client.md) — API/transport/projection/reconnect
4. [12-llm-streaming](12-llm-streaming.md) — stream chunks、retry、interrupted
5. [13-security-runtime](13-security-runtime.md) — principal、remote access、sandbox、approval

### 想理解当前项目怎么改

1. [14-current-architecture](14-current-architecture.md) — 当前单体/turn runtime/前端状态
2. [15-current-gap](15-current-gap.md) — 逐项差距
3. [16-target-architecture](16-target-architecture.md) — 目标模块、事件、API、前端
4. [17-migration-saas](17-migration-saas.md) — 迁移阶段、删除清单、SaaS seams
5. [18-decisions](18-decisions.md) — ADR

实现进度（不在 wiki 内，避免把状态和证据混在一起）：

- [HARNESS_PHASE_1](../HARNESS_PHASE_1.md) — 事件日志、持久化、投影、CLI
- [HARNESS_PHASE_2](../HARNESS_PHASE_2.md) — ToolRegistry、LLM seam、AgentLoop、shadow write
- [HARNESS_PHASE_3](../HARNESS_PHASE_3.md) — projection API、前端 runtime、3A 读路径切换

## 2. 页面结构

```text
docs/dsh-wiki/
  README.md                     本页
  00-method.md                  范围、证据规则、覆盖
  01-system-map.md              DSH 分层/包归属/启动模型
  02-composition.md             Cordis、plugin row、profile/bundle/patch、scope
  03-session.md                 SessionEventMap、surface、fork、repair
  04-persistence.md             SessionPersistence、JSONL/SQLite、checkpoint、projection
  05-agent-loop.md              Agent/AgentHandle、turn/step、inbox、cancel
  06-tools.md                   registry、pipeline、batch、presentation
  07-context.md                 prompt sections、runtime context、token meter
  08-compaction.md              compaction engine、bracket、tool pairing
  09-subagents.md               activation、provider、control、catalog
  10-orchestration.md           jobs、team、workflow、goal、todo
  11-api-client.md              gateway、session controller、projection、client
  12-llm-streaming.md           request、StreamChunk、retry、interrupted
  13-security-runtime.md        principal、remote access、sandbox、approval
  14-current-architecture.md    当前项目真实架构
  15-current-gap.md             当前 vs DSH 差距矩阵
  16-target-architecture.md     目标架构与不变量
  17-migration-saas.md          迁移与 SaaS 演进
  18-decisions.md               ADR
  appendix/
    glossary.md                 术语表（每个词带源码证据）
    coverage.md                 覆盖/未覆盖矩阵
    source-index.md             DSH 源码索引
  tools/
    verify_evidence.py          证据路径/行号/片段审计
```

## 3. 证据规则

每条实现结论使用：

````text
**Evidence** `packages/.../src/file.ts:start-end`

```ts
... exact snippet ...
```
````

规则：

- 引用路径相对 `dsh-src` 根目录；当前项目引用相对本仓库根目录。
- 行号对应上述 commit；源码更新后行号可能漂移，但路径和片段可重新定位。
- `【判断】` 只用于解释/取舍，不冒充 DSH 事实。
- 不把 README 当作实现事实；README 只用于找入口。
- 每个正式页面末尾有“本页读过的文件”。
- `appendix/coverage.md` 明确列出未覆盖范围，避免把“没读”说成“没有”。

## 4. 范围与边界

本 wiki 聚焦 **agent harness 运行时**：

- 深读：core/session/agent-loop/tools/system-prompt、llm、context、compaction、subagent、jobs、team、workflow、goal、todo、api、boot、preset、sandbox、guard、skill、mcp。
- 只读投影/接口：`packages/client` 的 projection/transport，不逐页分析 UI 组件。
- 排除：tests/spec/benchmark、vendor 全量、experimental、browser/computer-use、外部 coding backend（ACP/Codex/Claude Code/DSH SDK）。

这不是“DSH 全仓库逐文件阅读”的声明；它是“核心 harness 生产源码深读 + 明确覆盖矩阵”。详见 [appendix/coverage](appendix/coverage.md)。

## 5. 本 wiki 不做什么

- 不替代码实现；不把 DSH 的插件树/Cordis 直接搬过来。
- 不把长文本小说能力混进 harness 层；它属于后续 `domain/book`、`domain/reader`。
- 不把 Team/Workflow 当第一阶段；先做 session/loop/tools/projection/subagent。

## 6. 维护

- 修改 wiki 后运行证据审计。
- 新增结论必须带 Evidence；没有证据的结论不进入摘要。
- 如果 DSH 版本更新，先更新 commit/覆盖矩阵，再逐页修引用。
- Phase 1 实现状态与命令见 [`../HARNESS_PHASE_1.md`](../HARNESS_PHASE_1.md)。
- Phase 2（AgentLoop / ToolRegistry / LLM seam）见 [`../HARNESS_PHASE_2.md`](../HARNESS_PHASE_2.md)。
