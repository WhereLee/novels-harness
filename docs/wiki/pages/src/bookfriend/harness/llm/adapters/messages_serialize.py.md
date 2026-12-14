# src/bookfriend/harness/llm/adapters/messages_serialize.py
- sha256: fa9a2b9ad093602b5d983700b0900a123b00d2341fc5decee94884d61abeca1f
- category: code
- loc: 252
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 把 harness 的 GenerateOptions 序列化为 Anthropic Messages 线上格式请求体。
- 负责 system 收集、消息角色映射、工具声明转换、思考（thinking）与 effort/temperature 的兼容决策，以及工具调用配对校验。
- 对无法表达的输入抛出带错误码的 LlmError（INVALID_REQUEST / UNSUPPORTED_REASONING_EFFORT）。

## 关键实现
- `serialize_request`（L24-L130）：options.system 与开头连续的 System/DeveloperMessage 文本合并进 system；非开头的 system/developer 消息直接报错（L36-L41）；UserMessage 仅取非空 text 块；ToolResultMessage 转为 tool_result 块（is_error 时置真）；其他角色报错。
- 思考参数（L87-L111）：reasoning_effort 只允许 off/low/high/max；low/high/max 时 `thinking.type=enabled`，supports_output_effort 为真才附加 output_config.effort；off 时 `thinking.type=disabled`；temperature 仅在 effort=="off" 时发送（注释 L108-L109 说明 provider 默认开启思考时下发温度不安全）。
- 工具声明（L114-L129）：逐个转为 name/description/input_schema，`defer_loading` 的工具直接报错；body 固定 stream=True 并带 max_tokens / messages / 可选 system / stop_sequences。
- `_assistant_content`（L139-L172）：text 直转；reasoning 转 thinking 块并可带 read_replay 中的 signature（按块索引对齐）；tool-call 转 tool_use（id/name/input）；未知块类型报错。
- `_tool_input`（L175-L180）：tool-call.arguments 经 json.loads，解析失败或非对象时返回空字典。
- `_append_user`（L183-L197）：连续 user 轮次合并为一条，合并时 tool_result 块排在其他块之前。
- `_validate_tool_pairing`（L200-L249）：tool_use id 必须非空且唯一；assistant 带 tool_use 时不允许已有未配对调用；user 的 tool_result 必须匹配 pending；每条 assistant 调用必须紧随全部结果；历史以未配对调用结尾时报错。

## 依赖与契约
- 依赖 `..errors`（INVALID_REQUEST、UNSUPPORTED_REASONING_EFFORT、LlmError）、`..types`（消息与块类型）、`.messages_replay.read_replay`。
- 线上格式契约：messages 数组元素为 {"role", "content"}，工具调用/结果为 tool_use / tool_result 块，system 为顶层字符串。
- 调用方（anthropic_messages 适配器）负责传入 max_tokens 与 supports_output_effort。

## 风险与边界
- reasoning 块的 signature 依赖 read_replay 按索引匹配；重放缺失时仅省略 signature，思考块仍会发送。
- `_tool_input` 对非法 JSON 静默降级为空输入，工具将收到 {} 而非报错。
- 工具配对校验严格：跨轮或滞后到达的 tool_result 历史会被拒，调用方必须保证历史紧凑配对。
