# src/bookfriend/harness/subagent/control.py
- sha256: 48814480ac7f8aa98744ed30ffa6537886fd07a9401f96df311d4941941032f0
- category: code
- loc: 420
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 向工具注册表注册面向模型的子代理工具：`subagent`（委派）、`send_message`、`interrupt_agent`、`list_agents`、`wait_agent`。
- 把 `SubagentError` 统一翻译为 `ToolRuntimeError`，并校验工具入参（prompt/message 非空、timeout 范围）。
- 定义等待超时的上下界常量：最小 10s、最大 1h、默认 30s。

## 关键实现
- 常量（L15-L17）：`WAIT_MIN_MS=10000`、`WAIT_MAX_MS=3600000`、`WAIT_DEFAULT_MS=30000`。
- `_typed`（L20-L26）：包装对 runtime 的调用，捕获 `SubagentError` 转为 `ToolRuntimeError(message, code, name="SubagentError")`。
- `_render`（L29-L33）：生成返回固定 `TextBlock` 的渲染函数，工具输出渲染为静态文本。
- `_require_agent`（L36-L44）：从 `context.agent` 取调用方 agent，缺失时抛 `ToolRuntimeError("... requires a calling agent")`，name 标为 `ToolContextUnavailableError`。
- `register_delegate_tool`（L47-L159）：`execute` 校验 prompt 非空；`backend` 取参数或默认 provider；若给 model 或 reasoning_effort，则用 `dataclasses.replace` 基于 `parent.options` 生成子代理 options（未给的字段继承父）；随后 `_typed(runtime.start_activation(SubagentActivationSpec(...)))`，其中 prompt 包装为 `({"type":"text","text":prompt},)`、delivery 固定 "parent"、signal 取 `context.cancel`、preset 可选；立即返回 `{"kind":"activation","name":...}`。工具 schema 中 `name` 描述声明小写字母/数字/连字符且 32 字符内、lead 保留（L119-L123），required 为 description+prompt，`additionalProperties: false`。
- `register_control_tools`（L162-L394）：返回 disposer 列表。
  - `send_message`（L167-L215）：校验 message 非空，`runtime.send_message(sender, agent, text, signal=...)`，返回 `{"messageId": ...}`。
  - `interrupt_agent`（L217-L261）：先 `runtime.resolve_name(caller, agent)` 解析目标，再 `runtime.interrupt(target, {"kind":"ancestor","agent":caller}, signal=...)`，返回 `{"accepted": True}`。
  - `list_agents`（L263-L332）：取 `root_of(caller)`、`list_descendants(root.id)` 与 `capacity_of(caller)`；在 `runtime._lock` 内复制 `_agents` 快照（L268-L269，带 noqa 注释说明状态快照由 runtime 拥有）；首行固定为根代理（name 用 `ROOT_AGENT_NAME`，status 按 running 映射为 running/inactive），子代理行用 `entry["path"] or entry["id"]` 作 name、`entry["label"]` 作 description；诊断项以 `{"name": id, "status": reason}` 追加；返回 running/limit/agents。
  - `wait_agent`（L334-L392）：timeout_ms 缺省 30s，显式值必须是 10000..3600000 的 int（bool 被排除），否则 `INVALID_ARGS`；调用 `runtime.wait_for_input(caller, timeout_ms=..., root_call_id=context.call_id, signal=context.cancel)` 返回 `{"timedOut": timed_out}`；该工具 `concurrency_safe=lambda _args: False`（L389），禁止并发执行。
- `register_subagent_tools`（L397-L410）：组合委派工具与控制工具，返回所有 disposer。

## 依赖与契约
- imports：`dataclasses.replace`、`typing`、`..llm.types.TextBlock`、`..tools`（`ToolDefinition`、`ToolOutput`、`ToolRegistry`、`ToolRuntimeError`）、`.errors.SubagentError`、`.names.ROOT_AGENT_NAME`、`.runtime.SubagentRuntime`、`.types.SubagentActivationSpec`。
- 依赖 `SubagentRuntime` 的 API：`start_activation`、`send_message`、`resolve_name`、`interrupt`、`root_of`、`list_descendants`、`capacity_of`、`wait_for_input`，以及内部字段 `_lock`、`_agents`。
- 依赖工具上下文契约：`context.agent`（含 `.options.model` 与 `.options.reasoning_effort`、`.id`、`.status`）、`context.cancel`、`context.call_id`。
- 返回值契约：委派返回 `{kind:"activation", name}`；发送返回 `{messageId}`；中断返回 `{accepted}`；列表返回 `{running, limit, agents}`；等待返回 `{timedOut}`，与各 `ToolOutput.schema` 一致。
- 名称契约：`ROOT_AGENT_NAME` 为根代理显示名，不可被委派占用（schema 描述声明 lead 保留）。

## 风险与边界
- `list_agents` 直接读取 `runtime._lock` 与 `runtime._agents` 私有成员（L268-L269），属于跨模块内部耦合，runtime 内部结构调整会静默破坏本工具。
- `interrupt` 的原因固定为 `{"kind": "ancestor", "agent": caller}`，无法区分其他触发来源，审计信息有限。
- `backend` 参数不做枚举校验（schema 有 enum，但 execute 只做 `str()` 转换），非 schema 校验路径下可传入任意值交给 runtime。
- `_render` 渲染文本与真实返回值无关（如委派只渲染 "started subagent"），实际数据仅出现在结构化输出中。
- `wait_agent` 的 `timeout_ms` schema 未声明 minimum/maximum，仅在 execute 中校验，模型侧不可预知范围。
- 未发现显式死代码。
