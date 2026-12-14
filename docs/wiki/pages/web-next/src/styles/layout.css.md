# web-next/src/styles/layout.css
- sha256: 5674d1c0090a3a089ebcbc5d85589123712f7151725e25451dd8c66392be7e45
- category: code
- loc: 1088
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
全局布局与对话页样式表：应用外壳、顶栏、按钮族、书架页容器、书籍会话页两栏网格、侧边栏会话列表、聊天滚动区与消息气泡、过程与思考展示、输入区 composer、ask 卡片，以及 900px / 640px 两级响应式断点。颜色与尺寸全部取自 CSS 变量，变量定义不在本文件。

## 关键实现
- `.app`（L1-L10）：min-height 100dvh，径向渐变叠在 var(--paper) 上。
- `.topbar`（L12-L24）：sticky 定位、z-index 20、半透明底色加 `backdrop-filter: blur(14px)`。
- 按钮族：`.icon-button`（L68-L85）、`.text-button`（L87-L98）、`.primary-button`（L100-L125）、`.ghost-button`（L127-L147），统一用 --radius-pill 与 --motion-fast 过渡。
- `.page`（L149-L154）以 --shell-width 限宽居中；`.book-page`（L156-L161）为 100dvh 的 flex 列且 overflow hidden，页面自身不滚动。
- `.book-topbar`（L163-L190）：`.book-heading` flex:1，byline 最大 48% 并省略；`.model-select`（L205-L243）用 data-uri SVG 作下拉箭头，禁用时 opacity 0.55。
- `.book-body`（L257-L262）：`grid-template-columns: var(--sidebar-width) minmax(0, 1fr)`，左右分栏由变量决定宽度。
- 会话列表：`.session-row`（L341-L352）、`.session-row.is-active`（L394-L398）、`.session-delete`（L354-L388）默认 opacity 0，仅 hover 或 :focus-visible 显示。
- 开关控件：`.setting-row input`（L441-L478）以 ::after 画滑块，checked 时 translateX(14px)。
- 聊天区：`.chat-scroll`（L509-L513）独立滚动，`.chat-inner`（L515-L520）受 --reading-width 限制且底部留 150px。
- 消息：`.message-user`（L528-L538）右对齐 82% 宽；`.message-assistant`（L540-L544）为 24px+1fr 网格；`.assistant-mark`（L546-L559）使用 writing-mode: vertical-rl 竖排。
- 过程与思考：`.turn-progress` 起至 `.progress-summary`（L639-L705），`.reasoning-live .reasoning-text`（L727-L731）限高 220px 并可滚动。
- 输入区：`.composer`（L800-L812）与内部 textarea（L821-L833）max-height 180px、resize:none；`.send-button`（L839-L864）与 `.stop-button`（L866-L881）共用 38px 圆形。
- 响应式：@media 900px（L994-L1038）隐藏桌面侧栏并改单列；@media 640px（L1040-L1088）缩小标题、把 assistant 标记改为横排。

## 依赖与契约
消费 --paper、--surface、--surface-raised、--line、--line-soft、--line-strong、--accent、--accent-soft、--ink、--ink-soft、--muted、--faint 与 --space-*、--radius-*、--text-*、--motion-*、--ease-out、--shadow-soft、--shell-width、--reading-width、--sidebar-width、--composer-width、--topbar-height；类名与各 React 组件的 className 一一对应；`pulse` 关键帧（L776-L786）同时被 library.css 的 `.book-row-status.is-processing` 引用。

## 风险与边界
多处写成 `var(--line-strong, var(--line))` 双参回退，说明该变量并非所有主题都提供；`100dvh`、`backdrop-filter`、`writing-mode: vertical-rl` 依赖较新浏览器；`.sidebar` 在 900px 以下整块 display:none，窄屏会话入口只能走抽屉；`.session-delete` 在触屏仅在 `@media (hover: none)` 下提亮到 0.6，其余情况依赖键盘聚焦才可点。
