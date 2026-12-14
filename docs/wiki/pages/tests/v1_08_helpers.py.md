# tests/v1_08_helpers.py
- sha256: 5fa14d32187e0fd24c594b446e75cc4c850fb0bbb3f2cdec3e77e4fdad044449
- category: test
- loc: 163
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 为子代理（subagent）测试搭建真实运行时环境：AgentLoop + LlmRuntime + JsonlSessionPersistence + ToolRegistry。
- 提供按 session id 路由脚本的 RouterAdapter 与门控文本脚本。
- 提供根代理构造、轮询等待、子会话事件读取与类型辅助。

## 关键实现
- `RouterAdapter`（L28-L72）：by_session 与 any_scripts 两个 FIFO；stream 先记录 calls，再按 options.session_id 取队列，取空则回退共享队列，耗尽时抛 AssertionError；脚本可为 chunk 序列、异常或可调用生成器。
- `provider_info`（L42-L43）/`resolve_model`（L48-L55）：返回 Scripted 提供者与 context_window=128000、default_max_tokens=1024 的模型信息。
- `gated_text`（L75-L81）：等待 gate（默认 5s）后 yield text_script，超时抛 AssertionError。
- `make_env`（L84-L107）：注册 "p" 适配器，构造 AgentLoop 与 tmp_path/sessions 下的持久化，以及 SubagentRuntime（max_active 默认 8、max_depth 默认 1）；control_tools=True 时注册子代理控制工具。
- `make_root`（L110-L125）：持久化创建 root 会话（metadata 可注入），经 loop.create 生成 agent 并 runtime.register。
- `wait_until`（L128-L138）：10ms 轮询，超时抛带 label 的 AssertionError。
- `child_events`（L141-L146）：只读打开子会话并复制事件列表后关闭。
- `event_types`（L149-L150）/`__all__`（L153-L163）：事件类型列表与导出清单。

## 依赖与契约
- 依赖 bookfriend.harness.agent.AgentLoop/AgentOptions、harness.llm（GenerateOptions、LlmAdapter、LlmRuntime 等）、harness.session（JsonlSessionPersistence、SessionHandle、SessionHeader）、harness.subagent（SubagentRuntime、register_subagent_tools）、harness.tools.ToolRegistry。
- 复用 v1_04_helpers 的 text_script 与 tool_script。
- 生成 provider "p" 上的脚本流；会话文件写入 tmp_path/sessions。

## 风险与边界
- 队列耗尽即抛 AssertionError，脚本编排错误会以断言而非明确错误呈现。
- 依赖真实持久化与线程调度，wait_until 固定超时在慢环境可能抖动。
- RouterAdapter 以 session_id 路由，若运行时引入新的会话标识维度需同步扩展。
