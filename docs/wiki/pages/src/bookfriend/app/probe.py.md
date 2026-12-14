# src/bookfriend/app/probe.py
- sha256: 514a31b2df2f84a3e3d376ac2afde220d55f6388b56721c3fb0e7559b82485eb
- category: code
- loc: 213
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现基于 harness 代理循环的书籍知识探针运行器 HarnessProbeRunner（注释标注 D-93）：每次探针独立会话执行，返回 ProbeAnswer。
- 通过 build_probe_factory 提供与 EvalRunner / PriorSelectionRunner 匹配的工厂签名。
- 合并旧版 Usage 与事件折叠 totals，产出兼容的用量字典。

## 关键实现
- `_REFUSAL_MARKERS`（L35-L43）与 `_is_refusal`（L46-L48）：以小写子串识别拒答（high risk、request was rejected、无法提供、cannot assist 等），legacy 运行把被过滤回答视为失败。
- `HarnessProbeRunner.__init__`（L54-L66）：保存 harness、record、prior_text/prior_id，缓存 _book，构造 KnowledgeStore(record.knowledge_root)。
- `run_question`（L70-L125）：以 probe-<uuid12> 新建 Session（metadata 含 bookId/title/corpusFingerprint）与 Usage；`_build` 装配 agent 后 `followup(new_user_message(question))` 并 `when_idle()`；用 `fold_events(session.events)` 取 answer/status/trace/totals；status 为 ok 但拒答或空回答时降级为 failed；返回含 elapsed_ms、用量与 tool_trace 的 ProbeAnswer。
- 异常分支（L104-L120）：尽力再折叠一次事件，status="failed"，trace 记录异常文本；finally 先 dispose agent 再执行 unmount/段落清理。
- `_build`（L129-L182）：无 provider 时 RuntimeError；书对象按需构造；每问构建 WebSearcher 与 BookTools（memory=BookMemory、book_map=BookMap、knowledge、research_runner=None、profile_update=None）；DomainPackRegistry 注册 build_novel_pack(host) 并 mount 到 ToolRegistry 与 SystemPrompt；以 order=-1000、interpolate=False 注册 "knowledge-system" 段落（文本来自 build_book_system_text(record, prior_text)）。
- `_build` 续（L164-L182）：路由取 harness.route_plan.routes[0]，AgentOptions 携带 provider/model/temperature/max_tokens/turn_time_budget_s/route_plan 与 `knowledge_tool_filter`（输入为已挂载工具名）；AgentLoop.create(session, options).agent 返回，同时返回 cleanup 闭包。
- `build_probe_factory`（L185-L193）：返回 (prior_text, prior_id) -> HarnessProbeRunner 的工厂。
- `_legacy_usage`（L196-L210）：逐字段求和 Usage.as_dict 与 totals（注释说明两者覆盖不同调用域，不能相互覆盖），并重算 cache_miss_tokens = max(0, prompt_tokens - cached_tokens)。

## 依赖与契约
- 依赖 bookfriend.app.runtime（ProductionHarness、build_book_system_text）、bookfriend.book_map.BookMap、domains.novel.pack.build_novel_pack、domains.web.WebSearcher、harness.agent（AgentLoop、AgentOptions、new_user_message）、harness.context.SystemPrompt、harness.domain.DomainPackRegistry、harness.knowledge（ProbeAnswer、knowledge_tool_filter）、harness.knowledge.probe.fold_events、harness.session、harness.tools.ToolRegistry、knowledge.KnowledgeStore、memory.BookMemory、tools.BookTools、usage.Usage。
- ProbeAnswer 契约：question/answer/status/elapsed_ms/usage/tool_trace（异常路径另带 trace）。
- ProductionHarness 契约：provider、model、library.root、temperature、max_tokens、time_budget_s、route_plan、llm。

## 风险与边界
- 拒答判定基于固定子串启发式，文案变化会漏判；空回答一律记 failed。
- 每个问题都会重建全书工具栈与代理循环（_build 在 run_question 内调用），会话彼此隔离但装配成本高。
- summary 段落 order=-1000 与域包段落并存依赖 SystemPrompt 的排序语义；unmount 与段落 dispose 的顺序在 finally 中固定为先 dispose agent。
