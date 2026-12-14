# web-next/src/features/chat/TurnProgress.tsx
- sha256: 18797da4a58a55d1f3af74869d714eb0b8384e92591cd1070cf178e182056480
- category: code
- loc: 121
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
两套过程展示：`TurnProgress` 用于进行中回合的实时叙述（当前步优先、已完成步折叠），`ProgressSummary` 用于回合结束后在引用上方折成一行摘要。

## 关键实现
- `useNow(active)`（L4-L12）：active 为真时启动 1s 定时器持续刷新 `now`，卸载或失活时清除。
- `seconds(ms)`（L14-L16）：毫秒转「x.y s」，负值截为 0。
- `StepLine`（L18-L28）：按 `step.status` 输出 `progress-row is-<status>`，含圆点、标签与可选详情。
- `TurnProgress`（L37-L89）：state `open` 控制已完成步骤展开；`settled` 取 `status === "done"`，`running` 取首个运行中步骤，`elapsed` 由 `startedAt` 与 `now` 计算。
  - 折叠按钮（L46-L55）：有已完成步骤时显示「已完成 N 步 / 收起过程」，带 `aria-expanded`。
  - 当前行三态（L63-L86）：`writing` 时显示「正在写答案」；否则有 `running` 显示其标签与详情；再否则显示「正在组织答案」（已有步骤）或「思考中」；时间统一为 `elapsed`。
  - 容器 `aria-live="polite"`（L45），`data-testid` 分别 `progress-writing` / `progress-current` / `progress-thinking`。
- `ProgressSummary`（L97-L121）：标签 `过程 N 步 · x.y s`（`durationMs > 0` 才带时长），点击展开全部步骤行。

## 依赖与契约
- 依赖 `../../types` 的 `ProcessStep`（`id/kind/label/detail/status`）。
- `TurnProgress` 的 `steps` 由 `progress.ts` 的 `stepsByTurn` 产出；`ProgressSummary` 由 `MessageRow.tsx` L43-L48 传入历史 `process` 与 `elapsedMs`。
- 依赖样式类 `turn-progress/progress-row/progress-dot/progress-label/progress-detail/progress-time/progress-toggle/progress-done`。

## 风险与边界
- 计时用 `Date.now()` 差值，设备休眠或系统时间跳变会导致时长异常（未用单调时钟）。
- 每秒重渲染整个实时块；步骤很多时展开列表也会每秒重算。
- `writing` 优先于 `running`，若同时成立只显示「正在写答案」，正在执行的工具步骤会被临时隐藏。
