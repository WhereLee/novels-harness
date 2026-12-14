# web-next/src/features/harness/JobsPanel.tsx
- sha256: 2495dae61e6f138fd9e1748e26da7c000fcdbc9ed9576a1044187e207bfdbb35
- category: code
- loc: 344
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
后台任务面板：把投影中的 `jobCatalog`（持久行）与 HTTP 接口返回的实时任务列表合并展示，支持按全部/进行中/已结束过滤、折叠已结束行、二次确认后取消任务，并按 jobId 展开读取增量输出。

## 关键实现
- 常量：`FOLD_LIMIT = 5`（L18）、`KILL_ARM_MS = 3000`（L19）、`STATUS_LABEL`（L21-L27）把 running/stopping/completed/killed/failed 映射为中文。
- `JobsPanel`（L43-L250）：props 为 `sessionId`、`cursor`、`entries`（JobCatalogEntry 列表）；`signature` 由 `jobCatalogSignature(entries)` 得到（L59），作为目录变化的比较键。
- 拉取（L63-L90）：`refresh` 与首次副作用都用 `requestId` 递增编号丢弃过期响应；首个副作用依赖 `[sessionId, signature]`，用 `live` 标志避免卸载后 setState。
- 游标驱动（L92-L99）：cursor 变化且存在持久条目时，延迟 120ms 调 `refresh`，借 debounce 合并密集更新（依赖数组刻意省略 refresh 并加 eslint 注释）。
- 取消确认（L101-L105、L120-L137）：第一次点击 `armed`，3 秒内再点才调用 `killJob`，返回 `outcome === "requested"` 显示「已请求取消」否则「已结束」，随后刷新。
- 行合并与过滤（L107-L118）：`mergeJobRows(entries, list)`；`liveRows` 与 `settledRows` 分开，`filter==="all"` 时拼 live 前缀 + 已结束前 5 条，展开后全量。
- 渲染（L139-L248）：容器带 `data-testid="job-panel"`、`data-job-count`、`data-job-live`；每行 `data-job-id`/`data-job-status`，主按钮 `data-source` 标识 live/durable，`jobRowKillable` 为真才出现取消按钮；空列表提示「还没有后台任务」；超过折叠上限出现展开/折叠按钮。
- `JobOutputPane`（L252-L344）：可观察时按 `from=0` 首拉，`load(from, append)` 用 `output.next` 续读并拼接 chunks；`chunk.gapBefore` 插入「… [更早的输出已丢失] …」标记（L301），`output.lossy` 时显示保留策略提示；不可观察时显示「输出未持久化」。

## 依赖与契约
`../../harness/jobsApi` 的 `fetchJobs`、`fetchJobOutput`、`killJob` 与 `JobList`/`JobOutput`/`JobRow` 类型；`../../harness/views` 的 `mergeJobRows`、`jobCatalogSignature`、`jobRowKillable`、`jobRowObservable`；`../../harness/contract` 的 `JobCatalogEntry`；接口形态隐含：`GET` 任务列表、`GET` 输出分页（返回 `chunks`、`next`、`lossy`）、`POST` 取消（返回 `outcome`）。

## 风险与边界
`useEffect` 依赖数组显式省略 `refresh`（L98），若 `sessionId` 未变而回调语义改变不会重跑；`requestId` 只在同一组件内防竞态，跨组件不共享；`jobRowObservable` 为假时 `load` 直接 return，用户无再试入口；`killJob` 无 `requestId` 保护，卸载后仍可能写状态（React 18 下不会告警但存在悬挂 Promise）；输出以字节计数展示「已读 N 字节」，若服务端 `next` 语义为偏移量而非字节数则显示含义不符。
