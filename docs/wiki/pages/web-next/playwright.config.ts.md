# web-next/playwright.config.ts
- sha256: baa8ef5ca33fdf730aedb7fef09fdf353d8456f53e0f134c27791510b7f912a9
- category: code
- loc: 47
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
端到端测试运行配置：基地址、语言与时区、浏览器通道、串行执行策略、桌面/移动两个项目，以及被测服务的自动拉起方式。

## 关键实现
- 基地址（L3）：`PLAYWRIGHT_BASE_URL` 覆盖，默认 `http://127.0.0.1:8000`。
- 执行策略（L6-L12）：`testDir: "./e2e"`、`fullyParallel: false`、`workers: 1`、`retries: 0`、用例超时 45s、断言超时 10s、list 报告器。
- `use`（L13-L21）：`locale: "zh-CN"`、`timezoneId: "Asia/Shanghai"`、`channel` 取 `PLAYWRIGHT_CHANNEL` 默认 `chrome`、`headless: true`、失败保留 trace、仅失败截图。
- 项目划分（L22-L40）：`desktop` 用 Desktop Chrome 1440x900 且 `testIgnore: /mobile\.spec\.ts/`；`mobile` 用 iPhone 13 设备参数但强制 `browserName: "chromium"` 且 `testMatch: /mobile\.spec\.ts/`。
- `webServer`（L41-L46）：命令 `bookfriend --host 127.0.0.1 --port 8000`，健康检查 `${BASE_URL}/api/health`，`reuseExistingServer: true`，启动超时 60s。

## 依赖与契约
- 依赖 Python 侧提供 `bookfriend` CLI 与 `/api/health` 端点；`reuseExistingServer` 允许复用已运行实例。
- 移动项目固定 chromium 引擎 + chrome 通道，规避 WebKit 依赖，但设备模拟仍为 iPhone 13 视口与 UA。
- `mobile.spec.ts` 与其余规格由文件名正则分流，文件名即项目契约。

## 风险与边界
- `retries: 0` + `workers: 1`：任一用例失败即整体失败，且用例之间共享同一后端状态，顺序敏感。
- `channel` 默认 `chrome` 依赖本机安装 Chrome；未安装时需靠环境变量切换。
- trace/screenshot 只保留失败现场，成功用例无快照留痕；`webServer` 的健康检查与业务就绪之间无额外等待契约。
