# web-next/src/features/models/modelsApi.ts
- sha256: 027b914fb187a1755043c55cdbf46e502dbeb2bcabc1a6c6c257dba5957e94f2
- category: code
- loc: 40
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
模型列表与切换的最小 HTTP 客户端：读取当前模型与候选列表，提交切换请求并返回同一形状的新状态。

## 关键实现
- `readJson<T>`（L1-L13）：非 2xx 时优先解析 `{ detail }`，退到 `statusText`，再退到「请求失败（状态码）」，统一抛 `Error`。
- 类型（L15-L26）：`ModelOption` 含 `alias/name/provider/model/available`；`ModelsState` 为 `{ current, models }`。
- `listModels`（L28-L30）：GET `/api/models`。
- `selectModel`（L32-L40）：POST `/api/models/select`，`Content-Type: application/json`，body `{ alias }`，返回完整 `ModelsState`。

## 依赖与契约
- 被 `ModelPicker.tsx` L3 引入，配 `useQuery(["models"])` 与 `useMutation`；切换成功后用返回值 `setQueryData(["models"])` 直接覆盖缓存。
- 与 `e2e/model-switch.spec.ts` L37-L44 的桩一致：GET 返回 `{ current, models }`，POST 请求体恰为 `{ alias }`，响应为同一形状。
- 本文件自带的 `readJson` 与 `sessionsApi.ts`/`api.ts` 的同名函数实现不同（错误文案更细），属重复实现而非共享。

## 风险与边界
- 未对 `models` 是否数组、`current` 是否存在于候选列表做校验，畸形响应会把问题推到渲染层。
- 切换语义假定「服务端立即生效且返回新状态」，若后端异步生效，`current` 会与真实状态短期不一致（源码未处理）。
- 无并发保护，快速连续切换时后到响应可能覆盖先到响应。
