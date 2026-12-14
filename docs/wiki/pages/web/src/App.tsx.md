# web/src/App.tsx

- sha256: 99539e117fb197c55124fbf3da6f08246578da97f92055840a42ddf9414aedd1
- category: code
- loc: 100
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

应用顶层组件，充当无路由的页面切换器与数据宿主：维护书单、当前打开的书、健康状态与 surface 模式，在 `LibraryView`（书架）与 `ChatView`（聊天）之间二选一渲染。

## 关键实现

- 状态（L9-L14）：`books`、`activeBook`、`openingId`、`loadError`、`health`，以及挂载时一次性读取的 `surfaceMode`（`readSurfaceMode()`）。
- `refreshBooks`（L16-L24）：成功后清空错误；失败则把书单置空并写入"连不上书房后端。先确认服务已经启动。"。
- 初始化 effect（L26-L33）：并行触发书单刷新与 `getHealth`，健康检查失败被空 `catch` 吞掉（L28-L32），理由注释为书架错误已能说明后端不可达。
- 处理进度轮询（L35-L52）：当 `activeBook` 存在且非 `ready` 时，每 1400ms `getBook` 一次，同时更新 `activeBook` 与列表中的对应条目；卸载或状态变化时清理定时器（L51）。
- `openBook`（L54-L64）：置 `openingId` 防重复点击，失败提示"打不开这本书"。`handleUpload`（L66-L75）：上传后插到列表首位并立刻 `getBook` 进入聊天。
- 渲染（L77-L99）：`activeBook` 存在时渲染 `ChatView`（`labMode={surfaceMode === "lab"}`，返回时刷新书单）；否则渲染 `LibraryView` 并透传全部回调。

## 依赖与契约

依赖 `./api` 的 `getBook/getHealth/listBooks/uploadBook`、`./types` 的 `BookDetail/BookRecord/Health`、组件 `ChatView/LibraryView` 与 `./lib/surface`。与 `ChatView` 的契约是 `{ detail, labMode, onBack }`；与 `LibraryView` 的契约是 `{ books, openingId, loadError, health, onOpen, onUpload }`。

## 风险与边界

- 轮询 effect 依赖 `activeBook` 对象整体（L52），每次 `setActiveBook` 都会重建 interval，实际计时被不断重置。
- `handleUpload` 不捕获异常（L66-L75），错误提示完全依赖 `LibraryView.submit` 的 try/catch（L82-L87）。
- `surfaceMode` 只在挂载时读一次（L14），运行中改 URL 不生效；无路由库，无法深链到某本书或某会话。
- `getHealth` 失败静默（L28-L32），因此模型配置类问题只能通过书架错误间接暴露。
