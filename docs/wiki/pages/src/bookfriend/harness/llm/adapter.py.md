# src/bookfriend/harness/llm/adapter.py
- sha256: 92cf1b5ba0d380ca08ad5c937fef6263fae11a5403c4275c26a8302ca2b04865
- category: code
- loc: 57
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义 harness LLM 运行时与提供商协议之间的适配器抽象基类。
- 给出可覆写的默认实现：提供商信息、重试策略、模型解析与调用准备。
- 以抽象方法 `stream` 强制具体适配器把一次提供商尝试翻译成 harness 分块流。

## 关键实现
- `PreparedAdapterCall`（L18-L21）：frozen dataclass，承载已解析模型 `model` 与可调用流 `stream(options)`。
- `LlmAdapter`（L24-L54）：ABC，docstring 明确职责是把 harness 请求词汇翻译成单一提供商协议（L25）。
- `provider_info`（L27-L28）：默认用提供商 id 充当展示名。
- `provider_retry_policy`（L30-L31）：默认返回 None，表示无自定义重试策略。
- `resolve_model`（L33-L39）：默认原样返回 `LlmResolvedModelInfo(provider, id=model, name=model)`，不做别名映射。
- `prepare_call`（L41-L50）：以 `resolve_model` 结果与 `self.stream` 组装 `PreparedAdapterCall`，是默认的两步合一入口。
- `stream`（L52-L54）：抽象方法，签名 `(GenerateOptions) -> Iterator[StreamChunk]`。
- `__all__`（L57）：导出抽象类与调用准备结构。

## 依赖与契约
- 导入 `CancelToken`（L9）与 `GenerateOptions`、`LlmProviderInfo`、`LlmResolvedModelInfo`、`StreamChunk`（L10-L15）。
- 契约：子类只需实现 `stream`，其余方法可继承；`prepare_call` 默认把 `stream` 绑定为无绑定函数引用（L49），调用方需以 `options` 单参调用。
- 具体实现位于 `llm/adapters/`：`AnthropicMessagesAdapter`、`OpenAIChatAdapter`、`OpenAIResponsesAdapter`（见 `llm/adapters/__init__.py` L3-L5），`app/runtime.py` L51 从该包导入装配。

## 风险与边界
- `cancel` 参数在默认实现中未被使用（L33-L39、L41-L50），取消语义完全依赖具体适配器在 `stream` 内处理。
- `provider_retry_policy` 返回类型标注为 `object | None`（L30），等于放弃类型约束，重试策略形态由实现方自行约定。
- `prepare_call` 不校验 provider/model 是否存在，未知模型要到 `stream` 阶段才暴露。
- 本文件为纯抽象层，未发现其他显式风险。
