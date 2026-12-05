# Stage 5 报告：DSH 对照

## 做了什么

- 克隆 `deepseek-ai/deepseek-harness` 到 `btxt/dsh-src`（只读，不运行）。
- 阅读：
  - `docs/architecture.md`
  - `packages/core/agent-loop/README.md`
  - `packages/core/tools/README.md`
  - `packages/goal/README.md`、`packages/goal/goal/README.md`
  - `packages/todo/README.md`、`packages/todo/tool-todo/README.md`
  - `packages/plan/README.md`
  - `packages/compaction/*`
  - `packages/subagent/subagent/README.md`
- 输出 `docs/DSH_COMPARISON.md`。

## 结论

DSH 是平台级 harness：Cordis everything-is-a-plugin、profile/bundle、durable session log、
goal/todo/plan、compaction、subagent tree、typed tool pipeline。

我们只借三样：

1. **Durable session log**：会话可恢复、可回放、可审计。
2. **Goal / Todo 分开**：一句话目标 + 内部任务清单，不自动 continuation。
3. **Compaction**：按阈值把旧历史压成 summary，保留最近窗口。

不借：

1. Cordis / plugin tree / profiles / bundles。
2. Subagent tree / Agent Teams。
3. Goal auto-rounds / plan mode。

## 验收

- 对照文档有明确的 adopt/reject 和理由。
- 没有把 DSH 代码/依赖带进我们的仓库。
- 没有运行 DSH，不消耗它的 API。

## 下一阶段

Stage 6：产品化决策。

- 先补 session log、goal/todo、compaction；
- 暂不做 Java 控制面、计费、前端；
- 三件基础设施稳定后，再决定薄 API/SSE 还是 Java 服务。
