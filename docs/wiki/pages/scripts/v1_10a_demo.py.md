# scripts/v1_10a_demo.py

- sha256: fb277f3a38b2cd39c0fe1194c405ccd577c13c8a39f96e8d0d2a79f7a49df3fd
- category: code
- loc: 347
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-10a 消费方演示：用脚本化模型（无网络、无凭据）把一本非小说语料作为 domain pack 跑通 `AgentLoop` 全链路，覆盖 pack 注册/挂载/卸载、工具可见性与拒绝策略、提示装配、工具调用与执行、请求头记录，以及小说 pack 的迁移契约。结果写入 `docs/harness-v1/V1-10a-demo.json`，全部 check 通过才退出 0。

## 关键实现

- `ScriptedAdapter`（L63-L84）：实现 `LlmAdapter` 的 `provider_info`/`resolve_model`/`stream`；`stream` 每次弹出预置脚本序列，并把本次提供的工具名记入 `offered`，从而可断言模型看到的 schema 顺序。
- 脚本片段（L87-L101）：`call_script` 产出 `BlockStart(tool-call)`+`ToolCallDelta`+`FinishChunk(ToolCalls())`；`text_script` 产出文本块+`UsageChunk(10/5 tokens)`+`FinishChunk(Stop())`。
- 装配与运行（L120-L186）：注册 `build_notes_pack()` 后 `registry.mount(tools, prompt)`（返回 `unmount`），建 `Session(id="v1-10a-domain")`，`AgentLoop(llm, tool_registry, system_prompt)` 建会话句柄，`followup` 提问 Huygens 摆钟问题后 `when_idle()` 同步等待。
- 断言组（L123-L264）：smoke pack 注册名、挂载后工具顺序为 `notes_list/notes_search/notes_read`、`notes_private` 被 deny 策略隐藏、pack 提示段与工具指引、`domain=smoke session=v1-10a-domain turn=1` 上下文、模型收到的 schema 顺序、system/user 事件内的 pack 文本、四个 `tool/call` 名称、前三个 `tool/result` 无错误、第四个为 `(isError=True, "UNKNOWN_TOOL")`、最终回答含 "Huygens"、`request/header` 记录的工具名、回合以 `completed` 结束、连续两次 `unmount()` 后工具清空且仅剩 `base` 段。
- 失败闭锁（L266-L295）：构造引用不存在工具策略的 `DomainPack`，`mount` 必须抛 `DomainCompositionError` 且消息含 `missing`。
- 迁移契约（L297-L311）：`build_novel_pack` 的工具名需同时等于 `NOVEL_TOOL_SPECS` 与 `BOOK_TOOL_SCHEMAS`；`BookTools.execute` 需保持旧错误文案（`pattern 不能为空`、`未知工具：ghost`）。
- 产物（L313-L343）：含 stage、`dsh_commit`、会话 id/seq、pack 摘要、`model_calls`、checks 与 `verdict`；stdout 打印 verdict/失败名，退出码依 verdict。

## 依赖与契约

依赖 `bookfriend.domains.novel.pack`、`bookfriend.domains.smoke.build_notes_pack`、`bookfriend.harness.{agent,context,domain,llm,session,tools}`、`bookfriend.tools.{BOOK_TOOL_SCHEMAS,BookTools}`（L18-L52）；`sys.path` 插入 `<root>/src`（L16）。无命令行参数、不读环境变量、不访问网络。唯一写路径为 `docs/harness-v1/V1-10a-demo.json`（L54、L329-L331）。

## 风险与边界

- 断言与提示文案强绑定（L151-L156 的 "Mechanical Timekeeping"、"Search snippets only locate"，L308-L310 的中文错误串），改文案即判失败。
- `DSH_COMMIT` 是硬编码常量（L55），仅写入产物（L316），源码中没有任何校验它对应的 DSH 版本确实被使用。
- 演示完全使用 `ScriptedAdapter`（L167-L178），真实模型适配器与网络路径不在覆盖范围内；`generated_at` 亦为固定字符串 "2026-12-11"（L315），不代表实际运行时间。
