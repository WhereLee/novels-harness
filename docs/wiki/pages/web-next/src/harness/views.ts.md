# web-next/src/harness/views.ts
- sha256: b8b228c926fd92d75c83a1632530759f932676116234311bcf699391fd170739
- category: code
- loc: 231
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
投影视图的纯函数层：把 store 的投影行（transcript、activeTurn、sessionList、pendingAsk、subagentCatalog、jobCatalog、subagentRun）与本地待发队列合并成组件可直接渲染的列表，并处理去重、草稿抑制与渲染窗口截断。

## 关键实现
- 类型（L16-L32）：`ConversationMessage` 含 `id/role/text/seq/entryType/clientMessageId/pending/pendingState/callView/resultView`；`RenderWindow = { visible, hidden }`；`RENDER_LIMIT = 200`（L34）。
- 文本提取（L36-L56）：`textOfMessage` 与 `reasoningOfMessage` 分别拼接 `type === "text"` 与 `type === "reasoning"` 的块，非数组一律返回空串。
- 投影读取（L58-L88）：`transcriptEntries/activeTurn/sessionSummary/pendingAsk/subagentChildren/jobCatalogEntries` 各自从 `state.rows.<key>.value` 取值并做形状兜底（缺键返回空数组或 null）。
- 作业辅助（L90-L108）：`jobCatalogSignature` 以 `jobId:status` 拼签名用于变更检测；`jobRowObservable` 仅在 `source === "live"` 且（运行中/停止中/有输出总量）时为真；`jobRowKillable` 仅 live 且运行或停止中。
- `mergeJobRows`（L110-L133）：live 列表优先，durable 目录中剔除 id 已存在于 live 的项后转成 `JobRow`（可选字段按非空展开）。
- `mergeSubagentRows`（L145-L163）：以目录顺序为准，按 `childId` 从实时列表补 `status` 与 `stopReason`，缺失时默认 `"unknown"` 与 `null`。
- `conversation`（L165-L196）：先由 transcript 逐条生成消息并收集消息 `id` 为 durable 集合；再把 `state.pending` 中未被 durable 覆盖的项追加为 `pending:<id>` 的 user 消息。
- `assistantDraft`（L198-L218）：活动回合无文本时返回 null；若最后一条 durable 助手消息文本与草稿完全相同则抑制，避免提交后重复渲染（注释 L198-L202 明示该目的）。
- `renderWindow`（L220-L231）：超过上限时取尾部 200 条并报告被隐藏条数。

## 依赖与契约
- 依赖 `./contract` 的 `TranscriptEntry/JobCatalogEntry/SubagentCatalogEntry/TurnView/...` 类型、`./jobsApi` 的 `JobList/JobRow`、`./store` 的 `ProjectionState`。
- 被 `HarnessChatPage.tsx` L5-L14 与 `SubagentPanel`/`JobsPanel` 消费；`subagent.test.ts` 直接断言 `subagentChildren/subagentRunView/mergeSubagentRows`。
- 契约假设：transcript 条目按 `seq` 升序，`message.id` 与 pending 的 `clientMessageId` 同源，从而可去重。

## 风险与边界
- `conversation` 的持久集合只收录字符串 `id`，若服务端未回传消息 id，同一发送会同时显示 pending 与 durable 两条。
- `jobRowObservable` 依赖 live 标记，durable 行即使运行中也视为不可观测，可能与后端真实状态不一致。
- 全部函数假定 `state.rows` 已存在；`renderWindow` 的 200 条上限为硬编码，长会话早期内容无法回看。
