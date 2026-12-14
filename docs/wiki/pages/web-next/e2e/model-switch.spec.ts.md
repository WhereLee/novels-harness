# web-next/e2e/model-switch.spec.ts
- sha256: c271ec8db6146d816743ef0d04de1c0d310ecb4b041840964ae21084564d61a9
- category: code
- loc: 53
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
模型切换的端到端用例：用 Mux 模拟帧替换后端推送，用路由拦截伪造 `/api/models` 与 `/api/models/select`，验证下拉选择后数值与请求体都落到新模型。

## 关键实现
- Mux 模拟（L7-L15）：构造 `MuxMock`，传入 `sessionId`、空 `transcript`、`active/latest/ask` 为 null 的目录视图，`mux.install(page)` 注入页面。
- 模型状态桩（L17-L35）：初始 `current: "mimo-flash"`，两个 `available: true` 的选项（mimo-flash、deepseek-flash）。
- 路由拦截（L36-L44）：`POST **/api/models/select` 记录 `postDataJSON()` 并把 `current` 改写为 `deepseek-flash` 后回包；`GET **/api/models` 直接返回当前 state。
- 断言（L46-L52）：进入会话页，`combobox[name=切换模型]` 初始值为 `mimo-flash`；`selectOption("deepseek-flash")` 后值变为 `deepseek-flash`；`posted` 恰为 `[{ alias: "deepseek-flash" }]`；错误列表为空。

## 依赖与契约
- 依赖 `./harness` 的 `MuxMock`、`pickSession`、`trackErrors`。
- 与 `modelsApi.ts` 的请求体形状 `{ alias }` 及返回形状 `{ current, models }` 一一对应。
- 与 `ModelPicker.tsx` 的 `aria-label="切换模型"`、option 的 `value=alias` 契约绑定。

## 风险与边界
- 路由匹配用 `**/api/models` 通配，若前端新增 `/api/models/` 下的其它子路径且注册顺序在前，可能被本拦截误捕。
- 仅覆盖「已配置」模型；`available: false` 分支（选项禁用与「（未配置）」文案）未在本用例中断言。
- 依赖 `MuxMock` 的帧格式与真实协议一致，否则页面可能进入非 live 状态而使控件不可交互；该一致性由 harness 自身承担，非本文件验证。
