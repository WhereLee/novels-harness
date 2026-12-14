# src/bookfriend/harness/llm/config.py
- sha256: 88aaaf94f22c8ac660e98907a346894116f0a2fd92c3e4e01cd9207820d25513
- category: code
- loc: 97
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义 harness LLM 运行时的 provider 与 model 配置值对象并做构造期校验。
- 描述模型的上下文窗口、输入模态、推理档位、系统提示与工具更新策略。
- 描述 provider 的连接信息、超时、输出上限、头与额外请求体。

## 关键实现
- `_positive`（L12-L17）：要求数值且非 bool 且大于 0，否则抛 TypeError（数值类型错误也用 TypeError）。
- `LlmModelConfig`（L20-L53）：id/name 非空；context_window、max_tokens 若给出须为正；input_modalities 只允许 text/image；reasoning_efforts 的 id 必须唯一；default_reasoning_effort 必须在档位列表中；system_prompt_update 仅允许 None 或 "in-history"；tool_update 仅允许 None/"in-history"/"addition-only"。
- `LlmProviderConfig`（L56-L94）：provider/display_name/base_url 非空；max_output_tokens 为正（默认 65536）；include_usage 须为 bool；request_timeout_s（默认 120）与 stream_idle_timeout_s（默认 360）经 _positive；headers 与 extra_body 统一 str 化后用 freeze_json 冻结；models 逐项要求 LlmModelConfig。
- `model`（L93-L94）：按 id 线性查找模型配置，未找到返回 None。

## 依赖与契约
- 依赖 `..session.types.freeze_json` 与 `.types.ReasoningEffort`。
- 契约：两份配置均为 frozen 数据类；retry_policy 为 Any 类型（未校验具体形态）；extra_body 冻结后不可变。
- 供运行时按 provider 名与 model id 解析调用参数。

## 风险与边界
- `_positive` 对非数值与负值都抛 TypeError，调用方无法按 ValueError 区分。
- api_key 为必填 str 字段，本文件不做空值或格式校验。
- retry_policy 类型为 Any，错误形态只能在运行时暴露。
