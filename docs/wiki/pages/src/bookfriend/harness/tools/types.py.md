# src/bookfriend/harness/tools/types.py
- sha256: 8d72e9deb551e0f0979d3d006a4b4ad829227c09fe43ae497f45185fbfe3dad3
- category: code
- loc: 357
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义工具系统的核心数据结构：工具定义（ToolDefinition）、输出契约（ToolOutput）、提示指导（ToolGuidance）、执行结果（ToolResult）与执行上下文（ToolRunContext）。
- 在构造期对 schema 与可调用字段做严格校验，并把 JSON 值冻结为不可变结构，保证注册信息运行期不被篡改。
- 提供失败结果的统一工厂（failure_result / exception_failure）与错误包装 ToolFailure，供工具运行时把异常转换为结构化错误。
- 提供结果到 LLM 消息与前端记录（to_message / to_record）的投影，衔接 llm 层消息类型与记录格式。

## 关键实现
- `ToolOutput`（L45-L59）：冻结 dataclass；`__post_init__` 校验 schema 为 Mapping 且通过 `assert_supported_schema`，render / presentation_meta 必须可调用，schema 经 `freeze_json(snapshot_json(...))` 冻结。
- `ToolGuidance`（L62-L78）：挂载工具可见期间注册提示段落，校验 text 非空、order 为 int（排除 bool）、section 为可选非空字符串。
- `ToolDefinition`（L81-L140）：聚合 name / description / parameters / output / execute 及可选 timeout_s、concurrency_safe、present_call / present_result、guidance；timeout_s 必须为有限正数（L109-L119），parameters 冻结（L128-L132）；`tool_schema()`（L135-L140）转为 `ToolSchema`。
- `ToolFailure`（L159-L175）与 `_exact_str`（L143-L156）：把 message / name / code / reason 规整为精确 str，防御 str 子类与异常 __str__。
- `ToolResult`（L178-L260）：校验 call 为 ToolCallBlock、content 全为 TextBlock；失败结果必须携带 ToolFailure 且不得带 value，成功结果不得带 error（L208-L215）；call_view / result_view 限定于 `_CALL_VIEWS` / `_RESULT_VIEWS`（L216-L221）；value / meta 冻结；`to_message()`（L235-L240）产出 `ToolResultMessage`，`to_record()`（L242-L260）输出 callId / name / isError / content 记录，错误时附 error 字典。
- `ToolRunContext`（L263-L269）与 `ToolExecution`（L272-L276）：分别承载单次执行上下文（含 CancelToken）与调用+定义+参数的绑定。
- `failure_result`（L279-L298）：构造带 "Error: " 前缀文本块的失败结果，默认 name 为 ToolError；`exception_failure`（L301-L336）：优先取 `ToolRuntimeError` 的 name / code，否则用异常类名与给定 code，message 为空时回退 name。
- `_plain_json`（L339-L344）：把 Mapping 与 list / tuple 递归转换为普通 JSON 结构，用于 meta 记录。

## 依赖与契约
- 依赖 `..llm.cancel.CancelToken`、`..llm.types`（TextBlock、ToolCallBlock、ToolResultMessage、ToolSchema）、`.errors.ToolRuntimeError`、`.presentation` 视图类型、`.schema` 的断言与冻结工具。
- `__all__`（L347-L357）导出 8 个符号，构成工具注册、执行与结果投影层的公共契约。
- 结果记录格式固定为 callId / name / isError / content，可选 error（message / name / code / reason）与 meta。

## 风险与边界
- 冻结后的 parameters / value / meta 为只读结构，调用方若期望可变 dict 需自行复制，否则写入会失败。
- `_exact_str` 依赖多层兜底，异常对象 __str__ 的行为仍影响错误文本，但该函数本身不抛出。
- 本文件只声明并校验 timeout_s / concurrency_safe，未实现超时与并发调度语义，实际执行行为在调用方。
