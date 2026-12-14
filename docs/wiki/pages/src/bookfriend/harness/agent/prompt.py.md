# src/bookfriend/harness/agent/prompt.py
- sha256: 1c28796eb25cb819243842c18459d1dc2a809d8c493a579d0b56a414647b43eb
- category: code
- loc: 87
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义提示装配接缝（V1-05 拥有，V1-04/V1-05 仅调用）：装配前的系统消息与运行时上下文。
- 提供 SystemUpdate 准入决策、PromptAssembly 结果与 PromptAssembler 协议。
- 提供 V1-04 的静态系统提示占位实现 StaticSystemPrompt。

## 关键实现
- `SystemUpdate`（L12-L22）：system_messages 为携带 turn/step 与 message 的事件载荷元组；replace_seq 非空时调用方应替换该单个当前系统头而非追加。
- `PromptAssembly`（L25-L40）：system_messages、contexts、sections、tools、complete 与 system_updates 回调（compare=False）；注释说明 system_updates 为 attempt 重新评估准入，重试仅在压缩使头部失效时重建。
- `PromptAssembler`（L43-L52）：assemble(session, turn, step, tools, known_names=None) 返回 PromptAssembly。
- `StaticSystemPrompt`（L55-L79）：text 为空时返回空 PromptAssembly；否则返回单条 role=system、content 为单 text 块的消息；注释说明该实现是 V1-04 的替身，仅在其变化时准入。

## 依赖与契约
- 依赖 `..llm.types.ToolSchema` 与 `..session.session.Session`。
- 契约：system_messages 为可直接写入事件的 dict 载荷；contexts 为 (name, text) 二元组序列，与 context/runtime.py 的 render_context_sections 输出对应。
- tools 为 ToolSchema 序列，known_names 供装配方抑制重复段。

## 风险与边界
- StaticSystemPrompt 忽略 known_names 与 session，不实现“仅变化时准入”的判断，准入语义由调用方补足。
- PromptAssembly 为 frozen，但内部 dict 载荷可变。
- tools 字段与 assemble 入参 tools 的关系未在本文件说明（未发现明确证据说明装配方是否必须回填）。
