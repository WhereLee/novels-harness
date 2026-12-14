# web-next/src/features/chat/MessageRow.tsx
- sha256: 9c0214a67e3152d8826e291bca42205c969e02575130ba30a8db7a3dab368b1e
- category: code
- loc: 90
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
会话消息行的渲染分支：用户消息直出文本；助手消息按「思考、正文、过程摘要、引用入口、状态提示」顺序拼装，并针对旧正文、中断与失败给出明确说明。

## 关键实现
- `readerCitations`（L12-L14）：只保留 `kind === "quoted"` 的引用并截取前 3 条，其余不展示为可点入口。
- 用户分支（L17-L19）：`role === "user"` 时只渲染 `div.message-user` 文本，不显示引用或状态。
- 引用来源（L21）：`staleCorpus` 为真时引用清空，即旧正文回答不给引用入口。
- 中断判定（L23-L28）：`failed/error/cancelled/aborted/interrupted` 任一状态视为中断。
- 助手结构（L30-L89）：`assistant-mark`「书」+ `assistant-content`；内部依次为 `ReasoningNote`（L36-L38）、`RichText`（L39-L41）、`ProgressSummary`（L43-L48）、引用按钮 `引用 N 处`（L50-L58）。
- 空引用提示（L59-L61）：有引用但没有可引用原句时显示「本轮未引用原句」。
- 未检索提示（L62-L66）：非中断、`observedSpans === 0` 且有正文时显示「本轮未查原文」。
- 旧正文提示（L68-L72）：「这条回答基于旧正文，替换后仅作历史保留。」
- 停止与失败（L73-L78 / L79-L86）：停止类状态且正文未含「（已停止」时补「这次已停止。」；失败时显示「这次没有答好。」并附 `errorDetail` 前 120 字。

## 依赖与契约
- 依赖 `../../types` 的 `ChatMessage`、`Citation`；`message` 需含 `citations/reasoning/content/process/elapsedMs/status/staleCorpus/observedSpans/errorDetail`。
- 依赖 `ReasoningNote`、`RichText`、`TurnProgress.ProgressSummary`（L5 导入）。
- 引用入口点击回传 `Citation[]` 给父级 `onCitations`，由父级打开 `CitationDrawer`。

## 风险与边界
- 引用被截断为 3 条，用户无法从入口得知更多引用存在；`readerCitations` 丢弃非 `quoted` 类型引用且无说明。
- 「（已停止」这一中文字符串出现在逻辑判断（L76），文案改动会同时改变状态提示行为。
- 判定基于 `status` 字符串字面量集合，后端新增状态值将不被识别为中断，从而可能误显示「本轮未查原文」。
