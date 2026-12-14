# web-next/src/styles/citations.css
- sha256: 2dabd553135f424e5baaed90b66f2e29e674321f634d9f681474a881b7698e25
- category: code
- loc: 273
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
浮层与表单样式：Radix Dialog 的遮罩与三类内容面板（右侧引用抽屉 `.citation`、左侧会话抽屉 `.sidebar-drawer`、居中 `.modal`）、表单控件、引用抽屉内部（切换胶囊、元信息、加载/错误/引文/原文区），以及 700px 以下的底部 sheet 变体。

## 关键实现
- 遮罩与容器：`.dialog-overlay`（L1-L8）fixed 铺满、z-index 40、24% 黑底加 blur(2px) 与 `overlay-in` 动画；`.dialog-content`（L10-L14）fixed、z-index 41、outline:none。
- 引用抽屉：`.dialog-content.citation`（L16-L28）贴右、宽 `min(540px, 94vw)`、flex 列、左边框与 `drawer-in` 入场。
- 会话抽屉：`.dialog-content.sidebar-drawer`（L30-L41）贴左、宽 `min(320px, 86vw)`、`drawer-left-in` 入场、纵向可滚动。
- 关闭按钮：`.dialog-close`（L43-L47）绝对定位右上 14px。
- 居中弹窗：`.dialog-content.modal`（L49-L60）`translate(-50%,-50%)` 居中，配 `modal-in`（L62-L71）自下 8px 淡入。
- 表单：`.form-stack`（L73-L78）、`.field-label`（L80-L86）、`.field-input`（L88-L102，focus 时 accent-soft 光圈）、`.form-actions`（L104-L109）右对齐；`.delete-copy`（L111-L116）。
- 抽屉头：`.drawer-head`（L118-L124）留 36px 右侧空位避让关闭按钮；`.drawer-kicker`/`.drawer-title`（L126-L138）。
- 引用内容：`.citation-switch`（L140-L161）横向可滚胶囊切换，激活态 `.is-active` 换 --ink 描边；`.citation-meta`（L163-L168）、`.citation-loading`（L170-L174）、`.citation-error`（L176-L184）、`.citation-quote`（L186-L195）左侧 accent 竖线引文、`.citation-source`（L197-L211）flex:1 独立滚动且 pre-wrap 展示原文。
- 折叠与动画：`.drawer-foot`（L213-L218）说明文字；`@keyframes overlay-in`（L220-L227）、`drawer-in`（L229-L238）、`drawer-left-in`（L240-L249）。
- 响应式：@media 700px（L251-L273）把引用抽屉改为底部 sheet（`height: min(80dvh, 720px)`、上圆角、`sheet-in` 位移动画）。

## 依赖与契约
被 `CitationDrawer`（`.dialog-content.citation`）、`SessionSidebar` 的移动抽屉（`.sidebar-drawer`）、`Modal`（`.dialog-content.modal`，含 `.form-stack`/`.form-actions`）与 `LibraryPage`/`HarnessBookPage` 的确认框共同消费；依赖变量 --accent、--accent-soft、--surface、--surface-raised、--paper、--line、--line-soft、--ink-soft、--muted、--faint、--radius-md/lg、--space-*、--motion-base/slow、--ease-out、--shadow-drawer。

## 风险与边界
`.dialog-overlay` 与 `.dialog-content` 是全局类名，任何未使用 Radix Portal 的浮层同样会被命中；`sheet-in` 关键帧定义在媒体查询内部（L263-L272），部分浏览器对嵌套 @keyframes 的处理存在差异；`.modal` 使用 `position: fixed` 加 transform 居中，内容超高时没有 max-height 与滚动，长表单会溢出视口；动画时长来自 --motion-slow，缺失变量时动画声明整条失效。
