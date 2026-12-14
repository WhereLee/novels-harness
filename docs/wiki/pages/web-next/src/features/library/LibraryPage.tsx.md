# web-next/src/features/library/LibraryPage.tsx
- sha256: a6b72e3abb6426080bc5d6bf8fb61610b6936c8562ad842108438a5dc978f0d6
- category: code
- loc: 268
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
书房首页：列出本地书库（标题、作者、章节数、字数、处理状态），以拖放或文件选择方式上传 .txt/.md 书稿，弹窗补全书名与作者后提交，成功后跳转到该书路由；无书时渲染空状态与上传引导。

## 关键实现
- 辅助函数：`fileTitle`（L10-L12）去掉 .txt/.md 后缀，空名回退「未命名」；`statusLabel`（L14-L27）把 ready/processing/profiling/error 映射为「可聊/解析中/生成档案/处理失败」。
- 数据：`books` 查询（L39-L42）调用 `listBooks`，queryKey 为 `["books"]`；`items` 缺省空数组（L80）。
- 上传：`upload` 变更（L44-L60）要求已选文件，调用 `uploadBook(file, title, author)`，成功后清空选择、invalidate 书架并 `navigate('/books/'+id)`；失败写入 `uploadError`。
- 文件选择：`chooseFile`（L62-L72）用 `/\.(txt|md)$/i` 校验扩展名，不合规提示「现在只支持 .txt 或 .md。」并保留原错误，合规则重置标题为文件名、作者清空；`onDrop`（L74-L78）阻止默认行为后复用同一逻辑。
- 布局分支（L84-L181）：有书时显示「再放一本」卡片与书架列表；无书时显示空状态大标题与拖放区（`role="button"`、`tabIndex=0`、Enter/Space 触发选择，L157-L179）。
- 书架行（L124-L148）：整行 button，展示标题、作者（缺省「作者未填」）、`chapter_count`、`formatCount(char_count)`，状态 span 用 `is-${book.status}` 类并以 aria-label 说明状态。
- 错误展示：上传错误在未选文件时输出（L183-L185）；书架读取失败单独输出（L187-L193）。
- 隐藏文件输入（L195-L205）：`accept=".txt,.md,text/plain,text/markdown"`，onChange 后把 `value` 置空以便重复选择同一文件。
- 上传弹窗（L207-L265）：描述里显示文件名与 `size/1024` 取整 KB（至少 1），书名必填才可提交，提交中按钮文案「正在读…」，关闭时若不在 pending 则清空状态。

## 依赖与契约
`@tanstack/react-query`（useQuery/useMutation/useQueryClient）、`react-router-dom`（useNavigate）、`react`（useRef/useState/DragEvent）；`../../api` 的 `listBooks`、`uploadBook(file,title,author)`；`../../types` 的 `BookRecord`（含 status 四态与 chapter_count/char_count）；`../../lib/format` 的 `formatCount`；`../../ui/Modal`；`../../ui/icons` 的 `ArrowUpRightIcon`、`PlusIcon`；路由约定 `/books/:bookId`。

## 风险与边界
扩展名判断只看文件名，未校验 MIME 或内容编码，非 UTF-8 文本的解析失败只能由后端暴露；`onDrop` 只取 `files[0]`，多选其余文件被静默丢弃；拖放区的 `onDragLeave` 在子元素间移动时会复位 `isOver`；弹窗中文件名与大小来自浏览器 `File`，超大文件没有任何前置体积限制；书架列表无分页与筛选，条目很多时整表渲染。
