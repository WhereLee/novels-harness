# src/bookfriend/harness/llm/adapters/__init__.py
- sha256: f178584a682e61a082481c47367a810d16d674ee0b4a26e19b3f09d923551006
- category: code
- loc: 12
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为具体提供商适配器包的门面，导出三个协议的实现类与一个配置类。
- 把 Anthropic Messages、OpenAI Chat、OpenAI Responses 三条适配路径集中到统一导入面。
- 用 `__all__` 固定 4 个公开符号。

## 关键实现
- Anthropic 适配（L3）：从 `.anthropic_messages` 引入 `AnthropicMessagesAdapter` 与 `AnthropicMessagesConfig`。
- OpenAI Chat 适配（L4）：从 `.openai_chat` 引入 `OpenAIChatAdapter`。
- OpenAI Responses 适配（L5）：从 `.openai_responses` 引入 `OpenAIResponsesAdapter`。
- `__all__`（L7-L12）：四个名字按字母序排列。
- docstring（L1）：仅一句"Concrete provider protocol adapters."，不描述各协议差异。

## 依赖与契约
- 三个实现类应实现父包 `llm/adapter.py` 的 `LlmAdapter`（抽象方法 `stream`），本文件不显式导入基类，因此该约束只在实现文件中体现。
- 契约：每个适配器负责把 harness 请求词汇翻译成一种提供商协议，`AnthropicMessagesConfig` 为该路径的配置载体。
- 使用方：`app/runtime.py` L51 从本包导入适配器并装配提供商路由。
- 未导出注册表或工厂函数，选择哪个适配器由装配方按提供商决定。

## 风险与边界
- 导入本模块会同时加载三个提供商的适配实现，任何一个的导入期依赖缺失都会导致整体不可用。
- 门面无提供商 id 到适配器的映射，选择逻辑分散在装配层，新增提供商需同时改两处。
- 本文件不含逻辑，未发现显式风险。
