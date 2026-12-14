# src/bookfriend/harness/domain/registry.py
- sha256: 88f9362045963d637c3fd5a05e556fd7deb2bec903e32106360c723cdfa9b30c
- category: code
- loc: 325
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现域包注册表 DomainPackRegistry：登记、按声明顺序枚举、按 id 选择域包。
- 提供 fail-closed 的 mount：把选中域包的工具、提示段落、提示上下文与 tool_order 组合挂载到 ToolRegistry 与 SystemPrompt，任何冲突都整体失败。
- 管理每个 SystemPrompt 表面的 tool_order 独占权，防止多个组合并发争用同一排序。

## 关键实现
- 模块级 `_order_guard`（L15）为 RLock，`_order_owners`（L16）用 `id(prompt) -> (weakref, token)` 记录排序归属；`_drop_owner`（L19-L23）在 prompt 被回收时清理条目，避免 id 复用导致的泄漏。
- `_claim_order`（L34-L47）：同一 prompt 已有归属时抛 DomainCompositionError；`_release_order`（L50-L53）仅在 token 匹配时删除。
- `DomainPackRegistry.__init__`（L57-L61）：维护 name、RLock、`pack_id -> (注册序号, pack)` 字典与计数器。
- `register`（L63-L85）：拒绝非 DomainPack 与重复 id；返回幂等的 dispose 闭包，删除时校验条目仍是同一实例。
- `packs`（L92-L95）：按 `(pack.order, 注册序号)` 排序返回，声明顺序稳定；`_select`（L101-L124）校验 only 为 id 序列，空选择与未知 id 均抛错。
- `mount`（L126-L322）：先校验挂载目标类型；检查域包工具与已挂载工具及跨包工具的重名冲突（L139-L153）；汇总 tool_order / tool_allow / tool_deny，多于一个包声明 order 或 allow 即报歧义（L171-L178）；allow 必须指向已组合工具、deny 不得指向基础注册表工具（L180-L191）。
- `mount` 继续：计算 visible 工具集合（L192-L197）；tool_order 中的未知名称（对照 visible 与基础工具）报错（L199-L206）；收集各包的 prompts 段落、上下文与可见工具 guidance 段落（L208-L229）；当声明了提示或 order 却未提供 SystemPrompt 时报错（L230-L235）。
- `mount` 冲突检测与回滚：提示段与上下文在包间重名或与现有 prompt 冲突即报错（L236-L264）；有 order 时先 `_claim_order` 抢占排序权（L266-L270）；实际注册阶段捕获异常时逆序回滚已注册项并释放排序权（L277-L309）；成功后返回幂等 dispose（L311-L322），逆序注销并释放排序权。

## 依赖与契约
- 依赖 `..context.system_prompt`（PromptContext、PromptSection、SystemPrompt，注册 API 需返回 dispose 函数）、`..tools.errors`（DomainCompositionError、ToolCompositionError）、`..tools.registry.ToolRegistry`、`..tools.types.ToolDefinition`、`.types`（DomainPack、guidance_section_name）。
- DomainPack 需提供 id、order、tools、prompt_sections、prompt_contexts 与可选 policies（tool_order / tool_allow / tool_deny）。
- Weakref 回调契约：prompt 被垃圾回收后排序归属自动释放，owner 的 token 生命周期由 mount 闭包持有。

## 风险与边界
- `_order_owners` 以 `id(prompt)` 为键，依赖 weakref 回调及时清理；若对象被持有不释放，重复构造同 id 的表面理论上会被旧条目身份校验拒绝而非误配。
- 一个 SystemPrompt 表面同时只允许一个组合声明 tool_order，多域组合需要合并后的单一策略，否则直接失败。
- tool_deny 明确不能限制基础注册表工具，只能作用于本次挂载组合，这是刻意的最小权限边界。
