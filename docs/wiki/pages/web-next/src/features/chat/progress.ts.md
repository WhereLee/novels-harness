# web-next/src/features/chat/progress.ts
- sha256: 86a79f70868af79900c5e1b1a70529f183b0900edca5f8fd9825b059f5419560
- category: code
- loc: 117
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
把协议事件流翻译成读者可读的过程步骤：按回合聚合工具调用，为已知工具生成中文标签与截断细节，并根据结果事件判定步骤是否完成。

## 关键实现
- 文本工具（L4-L23）：`DETAIL_LIMIT = 24`；`flatten` 折叠空白；`truncate` 超限加省略号；`quote` 对任意值转字符串后包「」。
- `parseArguments`（L25-L34）：JSON 解析失败或非对象时返回 `{}`，保证后续取值不抛错。
- `describeTool`（L37-L79）：`search_text` 取 `pattern ?? query` 并附「第 N 章」；`read_chapter` 生成「第 N 章 · a–b 行」（缺章为「原文」，end 非法则取 start）；`web_search` 取 `query`；`ask_user` 取 `question`；`update_reading_profile` 无详情；其余回退为工具原名或「调用工具」。注释（L36）强调只给叙述，不暴露原始推理与内容。
- `stepsByTurn`（L82-L111）：先扫一遍收集 `tool/result` 的 `toolCallId` 为已结算集合；再扫 `assistant/message` 且 `turn` 为数字的条目，遍历 `content` 中 `tool-call` 块，生成 `{ id, kind, label, detail, status }`，`status` 由是否命中结算集合决定为 `done` 或 `running`，最后按 `turn` 分组返回 `Map<number, ProcessStep[]>`。
- 类型（L113-L117）：导出 `LiveProgress = { steps, current, writing }` 的形状供实时层使用。

## 依赖与契约
- 依赖 `../../harness/contract` 的 `TranscriptEntry` 与 `../../types` 的 `ProcessStep`。
- 事件契约：工具调用出现在 `assistant/message` 的 `content[].type === "tool-call"`（含 `id/name/arguments` 字符串），结果出现在 `tool/result` 的 `message.toolCallId`。
- 由 `progress.test.ts` 覆盖标签、截断与分组行为。

## 风险与边界
- 工具名白名单式映射，新增工具会直接展示原始英文名（回退分支），文案一致性依赖人工维护。
- `stepsByTurn` 只按 `turn` 分组，忽略跨回合重复 `id`；若同一 `toolCallId` 在不同回合复用会产生误判。
- `read_chapter` 的 end 小于 start 时仍会输出区间字符串，未做顺序校验。
