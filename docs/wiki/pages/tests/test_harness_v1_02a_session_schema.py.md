# tests/test_harness_v1_02a_session_schema.py
- sha256: 969272d78eefc3c2d422e4b9d8d03f304fae7072f8deffebf36e8807e5e2ae8b
- category: test
- loc: 118
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖会话事件校验 validate_event 对 assistant/message 内容块的允许类型。
- 验证 user/message 拒绝 reasoning 块。
- 验证 assistant source 的 kind/provider 字段校验。
- 验证 assistant usage 的必填项与一致性（reasoning 不得超过 output、total 不得小于分项）。

## 关键实现
- `assistant_event`（L13-L40）：构造 assistant/message 的 SessionEvent，可注入 content、source（model/replayState）与 usage，surface_op 为 append。
- `test_assistant_reasoning_block_is_accepted`（L43-L52）：reasoning + text + tool-call 三类块通过校验。
- `test_reasoning_is_rejected_on_user_message`（L55-L67）：user/message 含 reasoning 块抛 SessionValidationError。
- `test_assistant_source_is_validated`（L70-L84）：source 含 kind=model/provider/model/replayState 合法；kind 非 model 或 provider 为空时抛 SessionValidationError。
- `test_assistant_usage_is_validated`（L87-L118）：完整 usage（含 cacheReadTokens=0）合法；只给 inputTokens 抛错；reasoningTokens=2 大于 outputTokens=1 抛错；totalTokens 小于分项之和抛错；totalTokens=1 与 1/1 分项相等时通过。

## 依赖与契约
- 依赖 bookfriend.harness.session.events.validate_event 与 session.types（SessionEvent、SessionValidationError、SurfaceOp）。
- 契约：assistant 消息 content 允许 text/reasoning/tool-call；source 记录键为 kind/provider/model/replayState；usage 记录键为 inputTokens/outputTokens/totalTokens/cacheReadTokens/reasoningTokens。
- 纯内存测试，直接构造事件对象。

## 风险与边界
- 断言依赖 usage 一致性规则的边界（如 total 小于分项之和被拒、等于不拒），规则调整会破坏。
- 事件构造绕过了 Session.append 的整理逻辑，未覆盖真实追加路径的校验时序。
- 未覆盖 cacheWriteTokens、多 tool-call 重复 id 等内容层约束。
