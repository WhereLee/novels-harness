# src/bookfriend/harness/context/runtime.py
- sha256: da4960385c8de2d35226acc3703c6191cb1847950cd677727e9ce3a0721321f9
- category: code
- loc: 139
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 把运行时上下文（runtime context）以持久化 user 消息形式注入会话。
- 跟踪 surface 上保留的上下文节点，在内容未变化时避免重复写入。
- 提供上下文段落渲染、转义与“已清空”占位文本。

## 关键实现
- `CLEARED_TEXT`（L14）：无段落时的 `<system-reminder>CLEARED</system-reminder>` 占位。
- `escape_context_text`（L17-L18）：把 `</system-reminder>` 转义为实体，防止上下文内容提前闭合容器。
- `render_context_sections`（L21-L28）：过滤 None 或纯空白段落。
- `context_message`（L31-L49）：把每段渲染为 `<name>...</name>` 并包在 system-reminder 中，空则用 CLEARED_TEXT；返回 role=user 且 source.kind=runtime-context、form=snapshot、附带 sections 原文的消息。
- `_source_state`（L52-L66）：仅识别 user/message 且 source.kind=runtime-context 的事件；sections 非列表返回空元组，否则还原 (name, text) 序列。
- `RuntimeContextProjection.__post_init__`（L75-L87）：扫描现有 surface 节点定位最近上下文节点与段落，记录 `_known_seq` 与 `_pending`。
- `catch_up`（L89-L104）：增量扫描新事件；append 的运行时上下文事件更新 seq 与段落；若已跟踪节点被新事件引用（source_event_seqs 包含当前 seq）则清除跟踪。
- `project`（L106-L111）：与已保留或待提交段落相同则返回 None（不重复写入），否则记录 pending 并返回新消息。
- `commit`（L113-L117）：把 pending 提交为当前段落并 catch_up。
- `retained`（L119-L122）：返回 (seq, sections)；`refresh_context`（L125-L129）用装配产出的 contexts 渲染后调用 project。

## 依赖与契约
- 依赖 `..session.session.Session`、`..session.types.SessionEvent`，TYPE_CHECKING 下引用 `..agent.prompt.PromptAssembly`。
- 消息契约：source.kind=runtime-context 且 sections 为 [{name, text}] 列表，是跨重启识别上下文节点的唯一依据。
- 段落名直接作为 XML 标签名，调用方需保证其合法。

## 风险与边界
- 若段落名含非法 XML 字符或尖括号，生成的标签结构会被破坏（仅对闭合标签做了转义）。
- 跟踪依赖 surface_op 与 source_event_seqs 语义，若上游替换 surface 未按约定引用旧 seq，可能残留过期跟踪。
- 未发现其他显式风险。
