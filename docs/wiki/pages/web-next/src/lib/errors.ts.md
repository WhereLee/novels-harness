# web-next/src/lib/errors.ts
- sha256: e44e0792e23968ab8640039c25947d7d276d33c2779bbeef3b68e7f15959654f
- category: code
- loc: 23
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
把结构化的 `ErrorPayload` 映射为面向读者的中文提示，区分限流、超时、网络、不可用、内容过滤、工具错误与时间预算耗尽等情况。

## 关键实现
- `errorText(payload?, fallback = "")`（L3-L23）：无 payload 时返回 `fallback` 或默认「这次请求失败了。」。
- 分支表（L5-L19）：`deadline` 指向时间预算用尽并建议收窄问题；`rate_limit` 提示模型繁忙；`timeout`、`network`、`unavailable` 均给「可以重试」；`content_filter` 建议换问法；`tool_error` 归因到查原文。
- 兜底（L20-L21）：`default` 返回 `payload.message`，其次 `fallback`，最后统一文案。

## 依赖与契约
- 依赖 `../types` 的 `ErrorPayload`（含 `kind` 与可选 `message`）。
- 返回值为纯字符串，调用方负责呈现；本文件不含任何 UI 或副作用。

## 风险与边界
- `switch` 对 `kind` 的取值集合是隐式契约：若后端新增 kind 而未更新此处，将落入 `default` 展示原始 message，可能出现英文或后端术语外泄。
- 未处理 `payload.message` 为空字符串但 `fallback` 也空的组合之外的场景；文案固定为中文，无多语言入口。
- 本批次文件清单中未见 `errors.ts` 的调用方引用，实际接线位置需在其它文件确认（此处不作断言）。
