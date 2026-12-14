# web-next/src/styles/harness.css
- sha256: 9d0d49787d2a0e144287fa3c9a402d117c3903414ddac4c4d58684942cd07095
- category: code
- loc: 483
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
harness（流式会话投影）调试/观察界面的样式表：页面骨架、连接状态 chip、极简消息气泡、ask 区块、横幅、子代理面板与子代理子会话、后台任务列表与任务输出面板，以及 900px 以下的堆叠布局。

## 关键实现
- 页面骨架：`.harness-page`（L1-L7）纵向 flex 满屏；`.harness-topbar`（L9-L17）两端对齐并带下边框；`.harness-body`（L214-L218）flex 且 min-height:0，供内部滚动。
- 状态 chip：`.harness-chip`（L41-L48）基础胶囊，`.harness-chip-live`（L50-L53）、`.harness-chip-repairing/awaiting_accept`（L55-L59）、`.harness-chip-error`（L61-L64）按状态切色，颜色为硬编码十六进制而非变量。
- 消息：`.harness-message`（L95-L101）限宽 88%，`.harness-user`/`.harness-assistant`/`.harness-tool`（L103-L116）按角色对齐与底色；`.harness-text`（L135-L141）pre-wrap + break-word；`.harness-pending`（L127-L129）用 opacity 0.72 表示未落库。
- 横幅：`.harness-banner`（L172-L180）用 --accent-soft 背景与固定 #7c2a1b 文字色。
- 输入：`.harness-composer`（L182-L192）与内部 textarea（L194-L204）去边框、透明底、resize:none。
- 子代理：`.harness-subagents`（L220-L229）宽 min(380px,36vw)、左侧分隔线、纵向滚动；`.harness-subagent-row`（L250-L265）三列网格（名称/标签/状态）并在 `.harness-subagent-row-active`（L267-L270）用 accent 描边。
- 子代理子会话：`.harness-subagent-pane`（L295-L302）、`.harness-subagent-transcript`（L314-L321）max-height 42vh 可滚动、`.harness-subagent-composer`（L323-L338）输入框占满剩余宽度。
- 右栏容器：`.harness-asides`（L356-L364）宽 min(400px,38vw)，内部 `.harness-subagents` 被改写为 100% 宽且背景透明（L366-L371）。
- 任务面板：`.harness-jobs`（L373-L379）、`.harness-job-filters`（L381-L384）与激活态 `.harness-job-filter-active`（L386-L389）、`.harness-job-main`（L406-L422）三列网格、`.harness-job-detail`（L429-L436）跨列单行省略、`.harness-job-kill-armed`（L438-L441）accent 描边。
- 任务输出：`.harness-job-output-text`（L451-L459）max-height 16vh、字体族回退 `var(--font-mono, monospace)`；`.harness-job-output-actions`（L461-L470）按钮右对齐。
- 响应式：@media 900px（L340-L354）把子代理列改为整宽并改上下排列；另一处 @media 900px（L472-L483）处理 `.harness-asides`。

## 依赖与契约
与 `SubagentPanel.tsx`、`JobsPanel.tsx` 及 harness 页面组件的 className 对应（harness-chip、harness-subagent-*、harness-job-*）；依赖全局变量 --paper、--surface、--surface-raised、--paper-deep、--line、--line-soft、--accent、--accent-soft、--ink、--ink-soft、--muted、--faint、--font-ui、--font-reading、--text-*、--space-*、--radius-*、--shadow-soft、--composer-width。

## 风险与边界
chip 与 banner 的文字色硬编码为 #e2efe2/#24572b、#f6ecd2/#74540c、#7c2a1b，切深色主题时对比度不受变量控制；`var(--font-mono, monospace)` 表明 --font-mono 未必定义；两个独立的 `@media (max-width: 900px)` 块（L340、L472）分处文件不同位置，后续维护易遗漏其中一处；`.harness-body` 未设置 overflow 规则，溢出行为取决于外层容器。
