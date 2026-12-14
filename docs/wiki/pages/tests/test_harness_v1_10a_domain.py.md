# tests/test_harness_v1_10a_domain.py
- sha256: ec7f6093e9c95e4b3768d2bab96ce41a17c0fa84a72af5aabe407ec008cb90c8
- category: test
- loc: 1010
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 `DomainPack`/`DomainPackRegistry` 的校验、注册、挂载、卸载与回滚（L95-L503）。
- 验证工具顺序归属（`tool_order`）的互斥、串行化与引用释放（L409-L624）。
- 覆盖 novel 与 smoke 两个 pack 的工具 schema、提示段、上下文装配（L685-L792）。
- 用 AST 静态检查 `bookfriend.harness` 不得导入 domain 层类型（L950-L1010）。

## 关键实现
- `make_tool`（L51-L63）构造最小 `ToolDefinition`；`TextAdapter`（L70-L92）产 BlockStart/TextDelta/Usage/Finish 脚本流。
- `test_pack_and_policy_validation`（L95-L121）：空 id、重复工具名、重复 section 名、guidance 缺 section、空 `DomainPolicies` 均抛 `ValueError`。
- `test_mount_registers_tools_sections_contexts_guidance_and_unmounts`（L131-L178）：挂载后工具为注册序，装配按 `tool_order` 排为 `first,second`；`unmount()` 幂等。
- `test_mount_applies_allow_and_deny_masks`（L181-L199）：deny 剔除、allow 白名单、allow∩deny 以 allow 为准；未知 deny 名被容忍。
- `test_mount_rejects_unknown_references_and_ambiguous_policies`（L202-L261）：未知 allow/order 名、拒绝基础工具、双 pack 同时声明 allow 或 order 均抛 `DomainCompositionError`。
- `test_mount_rolls_back_when_late_registration_fails`（L337-L357）：`prompt.tool_order` 抛错后工具与 section 全部回滚。
- `test_concurrent_order_mounts_admit_exactly_one`（L506-L549）：8 线程恰好 1 mounted、7 denied。
- `test_order_ownership_is_released_when_prompt_is_gone`（L606-L623）：删除 mount 与 prompt 并 `gc.collect()` 后 `_order_owners` 释放 key。
- `test_novel_pack_matches_production_schemas`（L753-L791）：`build_novel_pack` 的 name/description/parameters 与 `BOOK_TOOL_SCHEMAS` 完全一致。
- `test_booktools_dispatches_through_the_registry`（L849-L865）：空 pattern 报 `pattern 不能为空`，未知工具报 `未知工具：ghost`，并可用 `dataclasses.replace` 替换注册表项验证派发。
- `test_core_harness_does_not_import_domain_types`（L965-L1010）：AST 遍历 `src/bookfriend/harness/**`，任何越界导入记入 `violations` 并断言为空。

## 依赖与契约
- 依赖 `domains.novel.pack`（`NOVEL_TOOL_SPECS`、`book_tool_schemas`、`build_novel_pack`）、`domains.smoke.build_notes_pack`。
- 依赖 `harness.domain`（`DomainPack`、`DomainPackRegistry`、`DomainPolicies`、`DomainCompositionError`）、`harness.tools`（`ToolRegistry`、`ToolCompositionError`、`ToolRunContext`）。
- 依赖 `harness.context.SystemPrompt`、`harness.agent.AgentLoop`、`harness.llm.LlmRuntime` 与 `bookfriend.tools.BookTools`。
- 静态检查以 `Path(__file__).resolve().parents[1] / "src"` 定位源码树。

## 风险与边界
- 依赖私有模块符号 `registry_module._order_owner` 与 `_order_owners`（L553-L568、L620-L623）。
- `test_booktools_dispatches_through_the_registry` 直接改写 `tool_registry._own["stats"]`（L860-L865），属内部结构耦合。
- `test_agent_loop_survives_a_tool_filter_with_tool_order`（L435-L453）走真实 AgentLoop 但 adapter 为脚本，未触达网络。
- AST 检查以字符串匹配 `novel_harness` 前缀（L981-L994），改名旧包时该规则会静默失效。
