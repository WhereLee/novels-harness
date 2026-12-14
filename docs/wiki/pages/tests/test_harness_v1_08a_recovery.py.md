# tests/test_harness_v1_08a_recovery.py
- sha256: ea26150eb1e4a43bdaf95747165144f5a1d5443f124cbd06c57d2ce3d44394e3
- category: test
- loc: 268
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 验证 fork 模式子代理继承父会话已完成回合前缀，并写入 inherited 的 session/end-seed。
- 验证进程恢复时孤儿子会话被补写 subagent/end 与 turn/end 中断事件，且投影可读出 aborted 状态。
- 验证默认投影注册表不包含 subagentCatalog/subagentRun，二者只由 subagent_registry 提供。
- 以 C09 非虚构研究场景验证并发子代理与父回合取消、结算通知之间的隔离语义。

## 关键实现
- `test_fork_seeds_completed_parent_prefix`（L28-L69）：父代理完成一轮后取 `_completed_turn_prefix`，断言 fork 子代理事件前段与父前缀完全相等，随后是 data["inherited"] 为 True 的 `session/end-seed`；子会话 header 断言 origin=subagent、parent_session=root、is_seeded、delegation_depth=1，捕获的 options.messages 含父问题文本。
- `test_recovery_marks_orphaned_child_and_projection`（L72-L147）：手工构造只有 descriptor/start/turn-start 的孤儿子会话，`runtime.recover("root")` 返回 1 并补写 aborted 的 subagent/end（diagnostic 含 orphaned）和 interrupted 的 turn/end；再次调用返回 0（幂等）；`subagent_registry().snapshot` 中 subagentRun 的 status/stopReason 为 aborted、interrupted=True，父会话 subagentCatalog 列出 lost-child。
- `test_default_registry_unchanged`（L150-L159）：默认注册表键集合不含两个 subagent 投影键，subagent_registry 的键集合至少包含二者。
- `test_c09_nonfiction_research_conformance`（L162-L268）：注册阻塞型 read_book 工具（entered/blocked 双 Event 同步），两个 gated 子代理并行；父回合以 AgentCancelCause("user") 取消后两子代理仍存活；child_a 正常完成、child_b 被 ancestor 中断为 aborted；等待父会话出现两条 subagent-settled 通知且 stopReason 集合为 {completed, aborted}；再启动 error 脚本子代理得到 stop_reason=error，且失败不表现为父回合失败。

## 依赖与契约
- 依赖 `v1_04_helpers`（text_script/tool_script/error_script）与 `v1_08_helpers`（make_env/make_root/wait_until/child_events/gated_text）。
- 被测模块：bookfriend.harness.subagent（SubagentActivationSpec、subagent_registry、runtime._completed_turn_prefix、DESCRIPTOR_VERSION）、bookfriend.harness.projection.default_registry、bookfriend.harness.agent.types.AgentCancelCause。
- 事件契约：`subagent/descriptor`、`subagent/start`、`subagent/catalog`（version 3）、`subagent/end`、`session/end-seed`，以及 source.kind 为 subagent-settled 的 `user/message`。
- 会话持久化使用 tmp_path 下的 JsonlSessionPersistence，无外部服务依赖。

## 风险与边界
- 多处使用 threading.Event 门控与 wait_until（默认 5s 超时），慢速环境下存在超时抖动风险。
- recover 断言绑定孤儿事件 JSON 的具体字段（runId、stopReason、diagnostic 文本），事件结构变更会直接破坏用例。
- `_completed_turn_prefix` 与 `_stop_reason` 类下划线私有符号被直接引用，重构可能使测试失效。
