# web-next/src/features/chat/ReasoningNote.tsx
- sha256: 830fd35f860deaf69d339e9545b7c299185d8873d1a789f071db39ed1d0e3e23
- category: code
- loc: 44
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
模型思考内容的展示组件：实时阶段以只读文本自动跟随滚动显示字数，结束后折叠为一个可展开的「思考过程 · N 字」开关。

## 关键实现
- `Props`（L3-L6）：`text` 与 `live?`（默认 false）。
- 组件注释（L8）：说明「直播时露面、落定后可折叠」的意图。
- 状态与滚动（L10-L15）：`open` 控制折叠展开；`live` 时在 `text` 变化后把 `liveRef` 的 `scrollTop` 设为 `scrollHeight`，实现跟随末尾。
- 空文本守卫（L16-L17）：`trim()` 后为空直接返回 `null`。
- 字数（L18）：以 `trimmed.length` 计中文字符数。
- 实时分支（L20-L29）：`reasoning reasoning-live`，`data-testid="reasoning-live"`，标签「思考中 · N 字」+ 正文段落。
- 折叠分支（L31-L43）：`reasoning`，`data-testid="reasoning-note"`，`button.progress-toggle` 带 `aria-expanded`，文案在「收起思考」与「思考过程 · N 字」间切换，展开时渲染正文。

## 依赖与契约
- 由 `MessageRow.tsx` L36-L38 调用（未传 `live`），故历史消息走折叠分支；实时分支的调用方在本批次文件清单之外。
- 依赖样式类 `reasoning/reasoning-live/reasoning-label/reasoning-text/progress-toggle`。
- `data-testid` 为外部测试可依赖的隐式契约。

## 风险与边界
- 自动滚动使用 effect 内的直接 DOM 赋值，未做「用户主动上滚则不打扰」的判断，用户回看会被拉回底部。
- `chars` 以 JavaScript 字符串长度计，含代理对的字符会被计为 2。
- 折叠状态不随 `text` 更新重置；同一实例切换到新内容时会保持上一次的开合状态。
