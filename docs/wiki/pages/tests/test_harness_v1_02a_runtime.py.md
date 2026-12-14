# tests/test_harness_v1_02a_runtime.py
- sha256: 783f85eb54b6746857a534cd279168990cf3d65eb1604a6ade47b89f6f2cd018
- category: test
- loc: 249
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 LlmRuntime 的适配器注册、替换、释放与 provider 列表。
- 验证 prepare_call 的默认值物化、reasoning effort 校验、configure 回调不可改路由。
- 验证流错误归一化（NO_ADAPTER、UNKNOWN、ABORTED）、取消中止、跨适配器 replay 状态剥离。
- 验证消费者提前关闭会关闭适配器迭代器，以及假适配器直通运行时不改写 chunk。

## 关键实现
- `FakeAdapter`（L30-L77）：可配置 provider/name/model/chunks/error/policy；`stream` 记录 GenerateOptions，抛错或 yield 预设 chunk，finally 置 closed=True；`prepare_call` 返回 PreparedAdapterCall。
- `options`（L80-L85）：构造 provider/model + 单条 UserMessage 的 GenerateOptions。
- `test_register_replace_and_dispose`（L88-L98）：register_adapter 返回 handle，replace 增删 provider，dispose 后列表为空。
- `test_duplicate_provider_is_rejected`（L101-L107）：重复 provider 与空 provider 列表注册均抛 LlmError。
- `test_configure_callback_cannot_change_route`（L110-L117）：configure 返回不同 provider 的 LlmCallConfig 时 LlmError。
- `test_prepare_call_materializes_defaults_and_validates_effort`（L120-L137）：default_max_tokens=99 与 default_reasoning_effort 被写入 config；超出声明范围的 effort 抛 LlmError。
- `test_prepared_call_dispatches_once_and_checks_config`（L140-L169）：一次派发得到 BlockStart/TextDelta/FinishChunk 序列；省略 max_tokens 或篡改 max_tokens 的第二次流调用抛 LlmError。
- `test_missing_adapter_is_terminal_finish`（L172-L179）：缺失 provider 时返回单个 error FinishChunk，failure.code 为 NO_ADAPTER。
- `test_adapter_throw_is_normalized`（L182-L188）/`test_cancelled_adapter_throw_is_aborted`（L191-L196）：RuntimeError 归一为 UNKNOWN error；ABORTED 的 LlmError 变为 aborted。
- `test_for_adapter_strips_foreign_replay_state`（L199-L215）：发往 p2 的消息中 p1 的 replay_state 被清空。
- `test_consumer_early_close_closes_adapter_iterator`（L218-L225）：消费一个 chunk 后 close，适配器 closed 为真。
- `test_fake_messages_like_adapter_uses_runtime_unchanged`（L228-L249）：reasoning/tool-call/usage chunk 顺序原样透传。

## 依赖与契约
- 依赖 bookfriend.harness.llm 公开类型（LlmRuntime、LlmAdapter、GenerateOptions、LlmCallConfig、RetryPolicy 等）与 adapter.PreparedAdapterCall、errors.ABORTED/NO_ADAPTER。
- 契约：prepare_call 返回对象携带 config 与 adapter_defaults；stream 的终态始终是 FinishChunk；retry policy 由 provider_retry_policy 提供。
- 全部内存对象，无临时目录、无网络端口。

## 风险与边界
- 断言依赖 chunk 类名顺序与 LlmError 的消息不敏感，错误码字符串 "UNKNOWN" 为硬编码契约。
- 未覆盖 RetryPolicy 实际重试路径与真实适配器网络行为。
- `stream.close()` 依赖生成器协议，若运行时改为非生成器实现将失败。
