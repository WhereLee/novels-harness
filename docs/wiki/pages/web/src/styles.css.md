# web/src/styles.css

- sha256: 1a473a03dd2c97f2c16440eff2b1e43d1b9448eef71de8fadeb1c62497d8f018
- category: code
- loc: 1857
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

单文件全局样式表，为书架页与聊天界面提供全部视觉层：纸感配色令牌、拖拽上传、聊天三栏布局、过程面板、引用抽屉、知识库侧栏，以及移动端与减少动效适配。

## 关键实现

- 设计令牌（L1-L14）：`:root` 声明 `--paper/--surface/--ink/--muted/--faint/--line/--accent/--serif/--sans` 并设 `color-scheme: light`。
- 基础重置（L16-L60）：`box-sizing: border-box`、body 背景与 15px 字号、`button:disabled` 降透明度（L47-L50）、`[role=button]:focus-visible` 强调色描边（L52-L56）。
- 书架区（L62-L417）：`.library-header/.library-main` 限宽 1080px 居中（L69-L73）、`.dropzone` 有 `is-dragging/has-file` 两态（L136-L156）、`.book-row` 用 3px 书脊网格（L360-L383）、`.status-ready/.status-error` 覆盖状态色（L411-L417）。
- 聊天骨架（L421-L436）：`.chat-shell` 为 `252px minmax(0,1fr)` 的 `100vh` 网格并 `overflow: hidden`。
- 头部与上下文（L551-L739）：`.context-chip` 内嵌 42px 轨道（L622-L634）、`.context-panel` 绝对定位 `z-index: 12`（L636-L646）、`.context-grid` 两列指标。
- 消息与过程（L759-L1006）：`.message-row` 限宽 820px 居中、`.process-panel.is-running` 左边框转强调色（L844-L846）、`.process-step.is-running .process-dot` 脉冲动画（L951-L954）。
- 输入区（L1132-L1193）：`.composer textarea` 最小高 44px 且 `resize: none`，含自定义 WebKit 滚动条（L1169-L1180）。
- 等待态与引用抽屉（L1195-L1481）：`pulse/pulse-ring/fade-up/slide-in` 四个 keyframes；`.citation-drawer` 固定宽 430px 自右侧滑入。
- 知识库（L1483-L1707）：`.knowledge-layer` 全屏 fixed `z-index: 30`，`.knowledge-panel` 宽 720px，`.knowledge-badge` 按状态着色（L1682-L1695）。
- 响应式（L1709-L1846）：820px 断点下侧栏改为平移抽屉（L1735-L1756）、知识库面板占满视口（L1779-L1781）；`prefers-reduced-motion` 把动画压到 0.001ms（L1848-L1857）。

## 依赖与契约

由 `src/main.tsx` 以 `import "./styles.css"` 全局引入，无 CSS Modules 与预处理器。类名与 `App/LibraryView/ChatView/KnowledgePanel` 中的 `className` 字符串硬编码对应（如 `.chat-shell`、`.process-panel`、`.knowledge-item`）。

## 风险与边界

- `.stale-banner` 使用 `var(--paper-soft, #f4efe5)`（L750-L752），但 `:root` 未定义 `--paper-soft`，该变量始终回退到字面值。
- `.deep-reading-state/.deep-progress*/.deep-step*`（L1226-L1318）在当前 TSX 中无引用，属遗留样式。
- 断点仅 820px 一档，821-1024px 平板横屏仍走桌面三栏布局。
- 全局 `100vh` 布局与 15px 基准字号未处理移动端地址栏伸缩带来的高度偏移。
