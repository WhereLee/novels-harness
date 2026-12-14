# web/src/components/KnowledgePanel.tsx

- sha256: 4468961fb20d70cc7acff4944b8fa72eda1ac78f9a4e4f6001eb10b4a05c3d4f
- category: code
- loc: 516
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

lab 模式下的知识库抽屉（`role="dialog"`）：展示 Wiki/策略/探针计数与最近选择、回归结果，提供 Wiki 搜索与启用/归档，以及四个长任务入口（建阅读地图、整理、评估策略、跑回归）。

## 关键实现

- 标签页定义（L25-L33）：`overview/wiki/priors/probes/reports` 五项，默认 `overview`（L82）。
- 状态（L82-L94）：五个数据集合、`query/loading/busy/wikiBusy/notice/error`，`aliveRef` 标记组件存活。
- `waitForJob`（L104-L120）：每 2s `getKnowledgeJob` 轮询，`succeeded` 返回 result，`failed` 抛错，1 小时到点抛超时（L117）。
- `refreshTab`（L122-L135）按 tab 拉 wiki/priors/probes/reports；`refresh`（L137-L151）先拉概览再刷新当前 tab。
- 挂载与切 tab 两个 effect（L153-L161）均显式关闭 exhaustive-deps（L155、L160）。
- Esc 关闭（L163-L169）：`window` 上注册 keydown 并在卸载时移除。
- `runAction`（L171-L197）：提交异步任务→等待结果→拼 notice（`consolidate` 附带 `wiki_created/priors_created`）→刷新当前 tab。
- `search`（L199-L208）用 `query` 调 `getKnowledgeWiki`；`changeWiki`（L210-L229）调 `promoteWiki/archiveWiki` 后刷新 wiki。
- 渲染：动作按钮按 `busy` 值显示进行中文案（L265-L310）；概览用 `Metric` 四宫格（L320-L343）；Wiki 条目仅在 candidate/disputed 显示"启用"、active 显示"归档"（L424-L442）；报告页直接 `JSON.stringify` 展示（L500-L511）。

## 依赖与契约

依赖 `../api` 的 11 个函数与 `KnowledgeJob` 类型（L2-L16），`../types` 的五个知识库类型（L17-L23）。props 为 `{ bookId: string; onClose: () => void }`（L75-L81）。知识任务接口约定：POST 带 `?async=1` 返回 job，结果通过 job 轮询获取。

## 风险与边界

- 轮询截止写死 1 小时且间隔 2s（L106-L108），任务更久则报超时；卸载后 `getKnowledgeJob` 的在途请求无法取消。
- 概览"探针"指标值取 `count(overview.probes,"active")`，hint 又写 `overview.probes.active`（L334-L337），两者同源重复展示。
- 动作按钮禁用只看 `Boolean(busy)`（L268、L279、L291、L303），任务运行期间仍可点 wiki 的操作按钮（仅 `wikiBusy` 互斥）。
- 两个 effect 显式豁免依赖检查（L155、L160），`query` 变化不会自动重查 wiki。
