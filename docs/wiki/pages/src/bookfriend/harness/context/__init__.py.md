# src/bookfriend/harness/context/__init__.py
- sha256: c7afd96097eb0c3672f2d19d8bc48d205cd5cd10a98fa4fbd4557768e25580db
- category: code
- loc: 49
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为上下文子包门面，聚合系统提示、准入（admission）与运行时上下文三部分能力。
- 统一导出提示段落类型与运行时上下文投影，供装配层构造系统提示。
- 用 `__all__` 固定 19 个公开符号。

## 关键实现
- 准入（L3-L9）：`AdmissionState`、`apply_system_update`、`assemble_system_admission`、`read_admission`、`system_text`。
- 运行时上下文（L10-L17）：`CLEARED_TEXT`、`RuntimeContextProjection`、`context_message`、`escape_context_text`、`refresh_context`、`render_context_sections`。
- 系统提示（L18-L27）：`AGENT_INSTRUCTIONS`、`SESSION_REFERENCE`、`TIME_CONTEXT`、`AssembleContext`、`PromptContext`、`PromptSection`、`SystemPrompt`、`render_prompt`。
- `__all__`（L29-L49）：常量置顶，其余按字母序排列。

## 依赖与契约
- 仅包内相对导入；导入本模块会加载 admission.py、runtime.py、system_prompt.py。
- 契约：`SystemPrompt` 与 `PromptContext`/`AssembleContext`/`PromptSection` 构成提示装配的输入形状，三个文本常量（`AGENT_INSTRUCTIONS`、`SESSION_REFERENCE`、`TIME_CONTEXT`）是提示固定段落的来源。
- 准入相关函数成对出现：`assemble_system_admission`/`apply_system_update`/`read_admission`/`system_text` 覆盖装配、应用、读取与取文本四步。
- 运行时上下文以 `RuntimeContextProjection` 投影 + `refresh_context`/`context_message`/`render_context_sections` 生成注入消息，`CLEARED_TEXT` 用于清空态占位文案。
- 使用方：`app/runtime.py` L42 与 `app/probe.py` L18 均导入 `SystemPrompt` 构造系统提示。

## 风险与边界
- 门面把提示词模板常量（中英文文案）与运行时代码一同导出，文案改动会直接影响模型行为且无版本号保护。
- 准入与运行时上下文两组函数名相近（`system_text` 与 `system_prompt`、`context_message` 与 `render_context_sections`），使用方易混淆入口。
- 本文件不含逻辑，未发现显式风险。
