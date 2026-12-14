# web-next/vite.config.ts
- sha256: 02c063ebf7706585a2263347f393c961427fa03e228cc645567bd37a0795f730
- category: code
- loc: 18
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
Vite 构建与开发服务器配置：启用 React 插件、把 e2e 目录排除出 vitest 扫描、将 `/api` 代理到本机后端并开启 WebSocket 升级。

## 关键实现
- `plugins: [react()]`（L6）：提供 JSX 转换与 Fast Refresh。
- `test.exclude`（L7-L9）：在 `configDefaults.exclude` 基础上追加 `e2e/**`，避免 vitest 收集 Playwright 规格文件。
- `server.proxy["/api"]`（L10-L17）：目标 `http://127.0.0.1:8000`，`ws: true` 使 `/api/remote.mux` 一类 WebSocket 通道同样被代理。

## 依赖与契约
- 使用 `vitest/config` 的 `configDefaults`，把测试配置与 Vite 配置合并在同一文件，故 `defineConfig` 来自 `vite` 而非 `vitest/config`（源码如此，类型上依赖 Vite 侧兼容）。
- 代理目标是固定字面量，开发期要求后端监听 127.0.0.1:8000；与 `playwright.config.ts` L3 的默认 `http://127.0.0.1:8000` 同源约定。
- `ws: true` 对应 `harness/transport` 的 mux 连接路径 `/api/remote.mux`。

## 风险与边界
- 后端地址硬编码，无环境变量入口；换端口需改源码。
- 生产构建无 `base`、无分包策略、无构建产物优化参数，全部走默认。
- 代理仅覆盖 `/api` 前缀，若静态资源或其它路径也需转发则不受支持；源码中未见其它代理规则。
