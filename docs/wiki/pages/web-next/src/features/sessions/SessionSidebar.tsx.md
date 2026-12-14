# web-next/src/features/sessions/SessionSidebar.tsx
- sha256: 5e10b8df539424686a0e3de3facee59357050e071f7ddf16b939e1b77d7fd5f5
- category: code
- loc: 146
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
书房左侧会话栏：展示当前书信息、新建对话按钮、本地搜索框，并把会话按「今天/昨天/最近七天/更早」分组渲染，每行显示轮数与相对时间，可选删除。

## 关键实现
- `Props`（L6-L14）：`book`、`sessions`、`activeId?`、`onSelect`、`onNew`、`onDelete?`、`busy?`（默认 false）。
- 分组顺序常量（L16）：`["今天", "昨天", "最近七天", "更早"]`，与 `lib/format.groupLabel` 的返回集合一一对应。
- 过滤与分组（L29-L55）：先筛「有答复数或轮数大于 0、或有活动回合、或就是当前选中」的会话，再按 `query` 做标题小写包含过滤，按 `updated_at` 降序排序，然后以 `groupLabel` 归档，最终按常量顺序输出存在的组。
- 书信息（L59-L65）：「正在读」+ 书名 + `作者 || "作者未填"` 与 `chapter_count` 节数。
- 新建与搜索（L67-L83）：`primary-button` 触发 `onNew` 并受 `busy` 禁用；`input.field-input` 受控于 `query`，`aria-label="搜索会话"`。
- 会话行（L95-L134）：`session-row` 在当前项上加 `is-active`；标题空则「新对话」；元信息在 `active_turn_id` 存在时显示「正在回答」（`session-live`），否则显示 `answered_count ?? message_count` 轮；右侧 `formatRelative(updated_at)`。
- 删除（L119-L132）：`onDelete` 存在时渲染 `session-delete`，`aria-label="删除会话：<标题>"`，点击 `stopPropagation` 后回调。
- 空态与页脚（L86-L89 / L141-L143）：无会话时提示「还没有聊过…」；页脚固定「引用都回到原文；没有引用会明确标出。」

## 依赖与契约
- 依赖 `../../types` 的 `BookRecord`、`SessionSummary`，以及 `../../lib/format` 的 `formatRelative`、`groupLabel`；`PlusIcon` 来自 `../../ui/icons`。
- 与 e2e 的定位契约：`.session-row-wrap`、`.session-row.is-active`、可访问名「删除会话」「新对话」「搜索会话」。
- 分组标签必须与 `GROUP_ORDER` 完全一致，否则该组被 `filter` 丢弃而不显示。

## 风险与边界
- 搜索大小写处理仅对 `title.toLowerCase()`，中文无需转换但英文标题可用；`query.trim()` 每次 filter 内重复计算。
- 过滤条件会把「无答复且非当前」的会话整体隐藏，`onDelete` 因此无法删除这类会话。
- 删除按钮为裸 `×` 字符，样式与语义仅靠 `aria-label` 与 title 承担；`busy` 只禁用新建，不影响删除与选择。
