# src/bookfriend/harness/llm/errors.py
- sha256: d5cd4efd250a7a4075efcf5d14cb4c5c06a89776612d3cdeed34253dca6195d6
- category: code
- loc: 280
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义 LLM 失败分类体系（错误码常量与 DEFAULT_RETRYABLE_CODES 可重试集合）。
- 提供 LlmError 结构化异常与 create / from_failure 构造器，携带 LlmFailure（含 status、retry-after、request_id）。
- 实现 provider 错误文本/HTTP 状态的分类、上下文超限与配额超限识别、Retry-After 解析，以及任意异常到 LlmFailure / FinishChunk 的归一。

## 关键实现
- 错误码常量（L12-L38）：ABORTED、AUTH、CONTENT_REFUSED、CONTEXT_WINDOW_EXCEEDED、EMPTY_RESPONSE、INVALID_REQUEST、INVALID_RESPONSE、INVALID_TOOL_ARGUMENTS、MALFORMED_RESPONSE、MISSING_CREDENTIAL、NO_ADAPTER、QUOTA、RATE_LIMIT、SERVER、STREAM_CLOSED、TIMEOUT、TRANSPORT、UNKNOWN，及适配器注册类（DUPLICATE_ADAPTER、INVALID_ADAPTER、REGISTRATION_DISPOSED、INVALID_MODEL_INFO 等）。
- `DEFAULT_RETRYABLE_CODES`（L40-L49）：EMPTY_RESPONSE、INVALID_TOOL_ARGUMENTS、RATE_LIMIT、SERVER、TIMEOUT、TRANSPORT。
- `LlmError`（L78-L116）：__init__ 以 failure.message 作为异常消息并可选注入 __cause__；`create`（L87-L107）构造 LlmFailure；`from_failure`（L109-L116）包装既有失败。
- 上下文超限识别（L119-L136）：组合 _STRUCTURED_CONTEXT_OVERFLOW（L51-L55）、maximum/max context length 文本、_TOO_LARGE_FOR_CONTEXT（L56-L61）与 _EXCEEDS_MODEL_CONTEXT（L62-L67）等正则；配额识别走 _QUOTA（L68-L75）。
- `retry_after_ms`（L143-L164）：大小写不敏感查找 retry-after；纯数字按秒折算毫秒；HTTP-date 用 parsedate_to_datetime 解析，naive 时间补 UTC，仅返回正值。
- `classify_http_status`（L167-L208）：401/403 或 authentication/permission 文本 → AUTH；配额文本或 402 → QUOTA；429 或 rate_limit_error → RATE_LIMIT；上下文超限 → CONTEXT_WINDOW_EXCEEDED；400/413 或 invalid_request_error → INVALID_REQUEST；>=500 或 api_error/overloaded_error → SERVER；其余为 `HTTP_<status>`；request-id / x-request-id / x-deepseek-request-id 提取 request_id。
- `normalize_failure`（L211-L227）：LlmError 直接取 failure；普通异常若自带 failure 属性且 code 匹配则复用；否则包装为 UNKNOWN（消息为空时用类名或固定文本）。
- `failure_finish`（L230-L242）：cancelled 或 code==ABORTED 时产出 FinishChunk(Aborted)，否则 FinishChunk(Error)；types 延迟导入避免环依赖。

## 依赖与契约
- 依赖 `.types`（FinishChunk、LlmFailure）。
- 适配器契约：所有失败应以 LlmError（带 code、可选 provider_retry_after_ms 与 request_id）抛出；重试层依赖 DEFAULT_RETRYABLE_CODES 与 ABORTED、normalize_failure。
- classify_http_status 的 detail 建议传入响应体文本，headers 用于提取 retry-after 与 request id。

## 风险与边界
- 未知 HTTP 状态生成 `HTTP_<status>` 码，不在默认可重试集合内，重试与否取决于策略配置。
- 上下文超限与配额识别基于正则启发式，provider 文案变化可能漏判并落入 INVALID_REQUEST / HTTP_x。
- retry_after_ms 对超长日期或边界格式返回 None，交由重试层回退本地退避。
