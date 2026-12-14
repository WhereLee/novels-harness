# web-next/src/features/chat/Composer.tsx
- sha256: a9401042a19fef5bfbd337f70893bf5822a95b6df2da639e33473e6bb6b4e56c
- category: code
- loc: 90
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
书房阅读器的输入框组件：自适应高度的多行输入、Enter 发送 / Shift+Enter 换行、流式中切换为停止按钮，并给出桌面与移动两套提示文案。

## 关键实现
- `Props`（L4-L12）：`value`、`onChange`、`onSend`、`onStop`、`streaming`、`cancelling`、`disabled?`，完全受控，无内部文本状态。
- 自适应高度（L25-L31）：依赖 `value` 的 effect 先把高度置 0 再按 `scrollHeight` 设高，上限 180px，超出时 `overflowY: auto` 否则 `hidden`。
- 聚焦恢复（L33-L35）：`streaming` 变为 false 时自动聚焦输入框。
- 可发送判定（L37）：`value.trim().length > 0 && !streaming && !disabled`。
- 键盘（L49-L58）：`Enter` 且非 `shiftKey` 且 `!event.nativeEvent.isComposing` 时阻止默认并触发 `onSend`；输入法组合态被显式排除。
- 按钮（L62-L80）：`streaming` 时渲染 `stop-button`（受 `cancelling` 禁用，`aria-label="停止这一轮"` 带 `StopIcon`），否则渲染 `send-button`（受 `canSend` 禁用，`aria-label="发送"` 带 `SendIcon`）。
- 辅助文案（L82-L86）：桌面「Enter 发送 · Shift + Enter 换行」、移动「轻点发送」，右侧在流式时显示「正在查原文」否则「基于这本书」。

## 依赖与契约
- 依赖 `../../ui/icons` 的 `SendIcon/StopIcon`。
- 依赖样式类 `composer-dock/composer-wrap/composer/composer-hint/desktop-hint/mobile-hint`，桌面与移动提示的切换由 CSS 媒体查询实现（样式文件不在本批次）。
- 对外契约：`aria-label="输入问题"` 与 `textarea` 角色，`e2e` 用例以 `textbox[name=输入问题]` 定位该控件。

## 风险与边界
- `canSend` 在 Enter 分支内被读取，但 `onSend` 的调用条件同时受父级 `disabled` 影响；停止态下按 Enter 不做任何事，也无提示。
- 高度重算依赖 `value` 变化，若字体或容器宽度变化（窗口 resize）不触发热重算。
- 移动端仅改提示文案，未改键盘行为：软键盘 Enter 仍走 `keydown` 判断，实际依赖浏览器是否派发该事件。
