# src/bookfriend/harness/subagent/errors.py
- sha256: 49ac2e17e5f015c26834a8deb8fdb4e3a349a1cfaf81aa5d2e0c07fd8db12319
- category: code
- loc: 39
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义子代理运行的统一异常 `SubagentError`，以字符串错误码供调用方分支。
- 维护允许的错误码白名单，构造时校验，阻止拼写错误的码流入上层。
- 提供 `to_record()` 把异常转成 `{code, message}` 字典，便于跨层传递。

## 关键实现
- `_ERROR_CODES`（L5-L22）：14 个冻结码，覆盖命名（`INVALID_AGENT_NAME`、`DUPLICATE_AGENT_NAME`、`AGENT_NAME_NOT_FOUND`）、层级与容量（`DEPTH_EXCEEDED`、`INVALID_DEPTH`、`ACTIVATION_LIMIT_REACHED`）、生命周期（`NOT_RESUMABLE`、`ACTIVATION_CLOSING`、`INPUT_CLOSED`）与能力（`UNKNOWN_PROVIDER`、`UNSUPPORTED_CAPABILITY`、`PERSISTENCE_UNAVAILABLE`）等。
- `SubagentError.__init__`（L28-L33）：先调用父类构造，再校验 code 是否在白名单（L30-L31），不合法抛 `ValueError`；合法则保存 `self.code` 与 `self.message`（L32-L33）。
- `to_record`（L35-L36）：返回仅含字符串字段的字典。
- `__all__`（L39）：只导出异常类，白名单保持私有。

## 依赖与契约
- 纯标准库，无项目内导入，属叶子模块。
- 契约：错误码是跨模块的稳定标识，调用方（如命名占位、运行时、API 子代理路由）按码分支；新增场景必须同时扩展白名单。
- 使用处示例：`subagent/names.py` L43-L54 抛 `INVALID_AGENT_NAME`/`DUPLICATE_AGENT_NAME`；`subagent/runtime.py` 多处传 `UNAUTHORIZED`、`INVALID_DEPTH`、`AGENT_NAME_NOT_FOUND`；`api/subagent.py` L181 亦抛出该异常。

## 风险与边界
- 默认参数 `code="SUBAGENT_ERROR"`（L28）不在 `_ERROR_CODES` 中，因此省略 code 的构造必然在 L31 抛 `ValueError`；源码内的调用点均显式传码，该默认值实际不可用。
- 校验失败抛的是 `ValueError` 而非专门的配置异常，与常规业务失败难以区分。
- 白名单不含通用码，新增错误场景需改本文件，扩展性受限于枚举式设计。
