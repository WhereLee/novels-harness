# web-next/src/features/citations/CitationDrawer.tsx
- sha256: a936a85a5491bedd917808123320dfd1e0ed14ce8577396a82800ebe74ddc35a
- category: code
- loc: 138
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
引用原文抽屉：按引用定位重新读取章节片段，展示服务端返回的当前正文，并在与原引用不一致时提示可能来自旧正文；支持多处引用切换与焦点归还。

## 关键实现
- `Props`（L7-L13）：`bookId`、`citations`、`open`、`onOpenChange`、`onRestoreFocus?`。
- `normalize`（L15-L19）：去掉行首「数字+制表符」前缀，再剔除非字母数字字符，用于宽松比对。
- 选中与状态（L28-L34）：`index` 指向当前引用，`citation` 用 `Math.min(index, citations.length - 1)` 防越界；`text/title` 初值取自引用本身，另有 `loading/error/mismatch`。
- 载入 effect（L38-L63）：`open` 且有引用时置载入态，调 `readChapter(bookId, chapter, line, end, 8)`（上下文 8 行）；成功后比对 `normalize(data.text)` 是否包含 `normalize(citation.text)` 以置 `mismatch`，并用服务端文本与标题覆盖；失败时用异常 message 或「读不到这一段。」；用 `cancelled` 标志在依赖变化时废弃旧结果。
- 空引用守卫（L66）：无引用返回 `null`。
- 对话框（L69-L136）：`Dialog.Root` 受控；`onOpenChange` 为真时把 `index` 重置 0；`Content.onCloseAutoFocus` 阻止默认并调用 `onRestoreFocus`。
- 头部（L85-L100）：kicker「原文」、标题、元信息「标题/第 N 章 · 第 M 行起」并在多处引用时追加「第 i / N 处」，右上关闭按钮。
- 切换条（L102-L114）：多处引用时渲染按钮列表，当前项加 `is-active`。
- 正文区（L116-L131）：先显示引用原句 `blockquote.citation-quote`；`mismatch` 提示「引用与当前正文不一致…」；错误、加载中「正在翻原文…」与 `pre.citation-source` 三态互斥。
- 页脚（L133）：「引用只用于回到原文；不是替你下结论。」

## 依赖与契约
- 依赖 `@radix-ui/react-dialog`（Portal/Overlay/Content/Title/Description/Close）与 `../../api` 的 `readChapter`；`Citation` 形状含 `chapter/line/end/text/title/kind`。
- 与 `api.readChapter` 契约：以 `line` 为锚、`end` 为尾，服务端返回 `{ text, title }`。
- 与 e2e 契约：`.dialog-content.citation` 容器、Escape 关闭、关闭后焦点回到触发按钮（`onRestoreFocus` 由父级提供）。

## 风险与边界
- effect 依赖数组含 `citation` 对象本身，父级每次渲染传入新数组会导致重复请求。
- `cancelled` 只阻止 setState，未真正中止 fetch；快速切换引用会产生并发请求。
- `normalize` 剥离所有非字母数字字符，可能让「引用文本是当前正文子串」的判定过于宽松（标点差异被忽略）。
- 引用为空时直接返回 `null`，即使 `open` 为真也不会渲染任何内容或提示。
