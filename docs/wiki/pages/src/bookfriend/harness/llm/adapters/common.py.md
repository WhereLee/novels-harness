# src/bookfriend/harness/llm/adapters/common.py
- sha256: ddac4a77fd9caf863960ebc1c29db62f2dcc219ea80c681ea578fa2ed852688d
- category: code
- loc: 215
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供各 provider 适配器共用的 HTTP/SSE 辅助：端点拼接、请求头、请求体、响应体读取与错误详情提取。
- 把 HTTP 状态与 provider 错误负载归一为带错误码的 LlmError（http_failure / provider_error）。
- 提供 SSE JSON 解析、对象校验、文本拼接、工具参数校验与传输异常映射。

## 关键实现
- `endpoint`（L34-L36）：去尾斜杠，已以 suffix 结尾则原样返回，否则拼接。
- `headers_for`（L39-L51）：固定 Content-Type / Accept（默认 text/event-stream），api_key 非空时加 Bearer 授权，合并配置 headers（字符串化）。
- `body_for`（L54-L57）：payload 浅拷贝后叠加 config.extra_body，ensure_ascii=False 编码为 UTF-8 字节。
- `read_body`（L60-L66）：逐块累积，超过 1MiB 截断返回；`detail_from_body`（L69-L88）：解析 JSON 后优先组合 error.type/code/message，其次顶层 message，否则原文截 1000 字符。
- `http_failure`（L91-L100）：用 detail_from_body 的文本调用 classify_http_status，带 headers 以提取 retry-after 与 request id。
- `provider_error`（L103-L144）：有 status 时走 classify_http_status；否则从 payload 的 error（对象或字符串）或 message 提取 detail，按 authentication/permission、配额、rate limit、上下文超限、invalid_request_error 依次定码，缺省 SERVER。
- `sse_json`（L147-L154）：事件 data 解析 JSON，失败抛 MALFORMED_RESPONSE；`ensure_object`（L157-L160）要求 Mapping，否则 MALFORMED_RESPONSE。
- `text_of`（L163-L164）：拼接文本块；`tool_text`（L167-L184）：工具名必填，arguments 必须是合法 JSON 对象，否则 INVALID_TOOL_ARGUMENTS。
- `transport_failure`（L187-L199）：TransportError 按 kind 映射 timeout/aborted/transport；否则若 cancel 已置位 → ABORTED，再 normalize_failure，UNKNOWN 归一为 TRANSPORT。

## 依赖与契约
- 依赖 `..cancel.CancelToken`、`..config.LlmProviderConfig`、`..errors`（错误码与 classify_http_status/normalize_failure 等）、`..sse.SseEvent`、`..transport`（HttpResponse、TransportError）、`..types`（ContentBlock、ToolCallBlock）。
- 适配器契约：请求体经 body_for 合并 extra_body；错误详情统一走 detail_from_body；传输异常统一经 transport_failure 映射后再抛。
- provider_error 无 status 分支的错误码集合为 AUTH/QUOTA/RATE_LIMIT/CONTEXT_WINDOW_EXCEEDED/INVALID_REQUEST/SERVER。

## 风险与边界
- read_body 超限截断会丢失后续错误详情，detail 可能不完整。
- provider_error 无状态分支把未知错误一律归 SERVER（默认可重试），可能对不可重试错误产生多余重试。
- `tool_text` 返回 None（仅做校验），函数名易被误解为取值操作；调用方需自行读取 block.arguments。
