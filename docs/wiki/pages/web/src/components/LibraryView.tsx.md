# web/src/components/LibraryView.tsx

- sha256: 0d54017c1307176dc5ad6e0e8d3a32073a07e7192dd5d97af29b5a8837535393
- category: code
- loc: 244
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

书架页：展示书单与状态、拖拽或点选上传 .txt/.md、填书名与作者后调用上传回调，并在缺少模型 key 时给出配置提示。

## 关键实现

- props（L4-L11）：`books/openingId/loadError/health/onOpen/onUpload`，上传与打开的动作全部由父组件注入。
- 阶段文案轮播（L13-L17、L47-L58）：`busy` 时每 1600ms 在"读取文本/识别章节/建立索引"间循环作为按钮文字。
- 格式化（L19-L28）：`formatSize` 只在 ≥1MB 时用 MB，否则按 KB；`formatNumber` 用 `Intl.NumberFormat("zh-CN")`。
- `chooseFile`（L60-L74）：仅接受 `.txt/.md`（L64-L67）、拒绝 >80MB（L68-L71），并把文件名去掉扩展名作为默认书名（L73）。
- `submit`（L76-L91）：`busy` 与空文件直接返回；`Failed to fetch` 被替换为中文连不上后端提示（L83-L86）。
- 头部与提示（L94-L110）：`health?.api_key_configured === false` 时渲染配置引导条（L104-L110）。
- 拖拽区（L119-L163）：`onDragOver/onDragLeave/onDrop` 三件套 + `role="button" tabIndex=0`，Enter/Space 触发隐藏 input（L136-L140），选中文件后显示文件名与大小（L149-L156）。
- 上传表单（L165-L194）：书名必填，`disabled={busy || !title.trim()}`（L187）。
- 书架列表（L198-L240）：空态与条目均在此，状态文案 `ready→可聊 / error→有问题 / 其它→在读`（L229-L235）。

## 依赖与契约

仅依赖 `react` 的 `useEffect/useRef/useState` 与 `../types` 的 `BookRecord/Health`。上传契约为 `onUpload(file, title, author): Promise<void>`，由 `App.handleUpload` 落实为 `uploadBook` + `getBook`。

## 风险与边界

- 扩展名与 80MB 限制只在前端（L64-L71），文件内未见服务端对应校验的证据。
- 拖拽只取 `dataTransfer.files?.[0]`（L131），多文件拖入被静默忽略。
- `formatSize` 对小于 1KB 的文件恒显示 `1 KB`（L23）。
- 拖拽区使用 `div role="button"`，但嵌套了 `hidden` 的 file input（L142-L148），键盘触发路径与鼠标路径行为一致但无拖拽以外的无障碍说明。
