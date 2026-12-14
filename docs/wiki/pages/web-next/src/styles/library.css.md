# web-next/src/styles/library.css
- sha256: af6daec33dce38833d92e5e94f6f0a259af22d45f8e35abd7d8567928d2c063c
- category: code
- loc: 300
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
书房（书架）首页样式表：页头大标题与导语、再次上传区块、拖放上传区、书架列表行与状态点、空状态，以及 820px / 640px 两级响应式收缩。

## 关键实现
- 页面容器：`.library-page`（L1-L6）max-width 1120px 居中，使用 --space-8/6/9 三档内边距。
- 页头：`.library-intro`（L8-L13）两列网格（1.25fr / 最小 280px 的 0.75fr）且 `align-items: end`；`.library-title`（L22-L29）用 `clamp(40px, 5.2vw, 64px)` 做流式字号并收紧字距。
- 上传卡片：`.library-upload`（L39-L45）半透明底色加 --line-soft 描边；`.library-upload-actions`（L59-L63）横排按钮。
- 拖放区：`.upload-dropzone`（L65-L81）虚线边框、最小高度 210px，`.is-over`（L83-L86）切到 accent 边框与 --accent-soft 背景；`.upload-plus`（L88-L98）为 34px 圆形图标位。
- 书架：`.library-shelf`（L110-L112）、`.shelf-head`（L114-L121）底部实线分隔、`.shelf-count`（L128-L131）右侧计数。
- 书行：`.book-row`（L138-L151）整行按钮，hover 时 `padding-left: 8px` 并叠加从左到右的渐变（L153-L160）；`.book-row-title`（L167-L171）28px 阅读字体；`.book-row-meta`（L173-L180）可换行的元信息；`.book-row-arrow` 在 hover 时位移 `translate(2px,-2px)`（L216-L219）。
- 状态点：`.book-row-status::before`（L191-L197）为 5px 圆点；`.is-processing::before`（L199-L202）转为灰色并复用 layout.css 的 `pulse` 动画；`.is-error::before`（L204-L206）硬编码 #9b3f2c。
- 空状态：`.library-empty`（L221-L239）与 `.library-empty .upload-dropzone`（L241-L243）上边距。
- 提示条：`.upload-status`（L245-L253）与 `.is-error`（L255-L258）切到 accent 边框与文字。
- 响应式：@media 820px（L260-L269）页头改单列并把上传卡片限宽 420px；@media 640px（L271-L300）缩小标题到 38px、书行标题 23px，并隐藏状态点（`.book-row-status` display:none）。

## 依赖与契约
与 `LibraryPage.tsx` 的类名一一对应（library-intro/library-upload/upload-dropzone/book-row/book-row-status 等，状态类形如 `is-${book.status}`）；依赖全局变量 --paper、--surface、--accent、--accent-soft、--ink、--muted、--faint、--line、--line-soft、--line-strong、--font-reading、--space-*、--radius-*、--motion-*、--ease-out；`pulse` 关键帧来自 layout.css（L776-L786）。

## 风险与边界
`.is-over` 状态类由 React 依据 `isOver` 布尔拼接，拖拽离开（dragleave）未处理子元素冒泡时可能瞬间闪回；`.book-row-status.is-error::before` 与 `.book-row-status.is-processing::before` 使用硬编码色，主题切换不跟随；640px 以下直接隐藏状态，处理失败的书在窄屏没有任何视觉提示；`pulse` 动画定义在另一文件，单独加载本文件时动画失效。
