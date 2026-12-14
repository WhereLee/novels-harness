# src/bookfriend/harness/subagent/projection.py
- sha256: 0ce069e133f2a739fed1253f3053495c3250d6f39f4c02638a89a0fa739d1f00
- category: code
- loc: 124
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供两个持久化子代理投影：父会话的子代理目录（subagentCatalog）与子会话运行态（subagentRun）。
- 从会话事件增量应用状态，并向投影注册表登记。
- 以 inherited 事件数隔离继承前缀，避免重放父会话历史污染子状态。

## 关键实现
- `SubagentCatalogProjection`（L12-L40）：key="subagentCatalog"、state_version=1；init 返回 inherited 计数与空 children；apply 跳过 seq 小于 inherited 的事件，仅处理 subagent/catalog，追加 childId/name/label/mode/createdAt（childCreatedAt 缺省 0）条目；view 输出 children 列表副本。
- `_run_init`（L43-L57）：运行态初值含 inherited、name、runId、status="idle"、provider、parentSessionId、startedAt、endedAt、stopReason、lastAssistantMessage、diagnostic 与 interrupted=False。
- `SubagentRunProjection`（L60-L110）：key="subagentRun"、state_version=1；subagent/start 重置运行态为 running 并记录 startedAt=event.time；subagent/end 仅在 runId 匹配时更新 status/stopReason（直接取 stopReason 字符串）、endedAt、lastAssistantMessage（仅 list）与 diagnostic；turn/end 的 reason.kind 为 interrupted 时置 interrupted=True；view 去掉 inherited 键。
- `subagent_registry`（L113-L117）：在 default_registry 上注册两个投影并返回。

## 依赖与契约
- 依赖 `..projection.registry`（ProjectionRegistry/default_registry）与 `..session.types`（SessionEvent/SessionHeader）。
- 事件契约：subagent/catalog 携带 childId/name/label/mode/childCreatedAt；subagent/start 携带 runId/provider/parentSessionId；subagent/end 携带 runId/stopReason/lastAssistantMessage/diagnostic。
- 投影接口契约：init(header, inherited_event_count) 与 apply(state, event) 返回新 state，view(state) 输出对外视图。

## 风险与边界
- 对缺失字段用 str() 强转，None 会变成字符串 "None" 写入视图。
- subagent/end 的 runId 不匹配时静默忽略，乱序结束事件会导致状态停留 running。
- catalog 投影不做去重，同一 childId 多次事件会重复出现。
