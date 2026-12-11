# V1-10a Domain pack seam（tools + prompts + policies 注册接口 + 逐工具迁移 + 非小说 smoke）设计

> 阶段：V1-10a（S0 拆分裁决见 STATE.json scope_rulings / D-09、D-16、D-25、D-26）。依赖 V1-01、V1-03、V1-04、V1-05。
> DSH pin：`da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。证据：`V1-10a-evidence.json`。

## 1. 目标

按 404 §2.11 完成 domain pack seam 与旧工具迁移：

1. **Domain pack registry**：新增 `harness/domain/`（错误类型在 `harness/tools/errors.py`），pack = `{id, order, tools, prompt_sections, prompt_contexts, tool guidance, policies}`；`mount(tools, prompt, only)` 把选中的 pack 事务式装配到 `ToolRegistry` + `SystemPrompt`，返回卸载 disposer。core 不 import 任何 novel 类型。
2. **逐工具迁移**：`BookTools.execute` 的 11 个 if/else 分支迁到 novel domain pack 的 `ToolDefinition`（schema + execute + output schema）；`BookTools` 退化为 registry 查找 + 旧错误文本适配的薄 shim，删除全部分支；`BOOK_TOOL_SCHEMAS` 由 pack 规格派生，消除双份定义。
3. **引用校验**：pack 局部（id、工具/段/context 重名、policy 形状）与 mount 组成级（跨 pack 重名、与既有 registry/SystemPrompt 冲突、policy 引用的工具名/顺序名必须可解析、同一组成至多一个 `tool_order`/`allow` 声明）全部 fail-closed；mount 失败整体回滚。
4. **非小说 smoke domain**：`bookfriend/domains/smoke` 提供一份与仓库代码/语料无关的非小说语料 pack（tools + prompt section + prompt context + tool guidance + deny policy），由 `scripts/v1_10a_demo.py` 通过真实 `AgentLoop`（脚本化模型）消费：模型看到 pack 工具与段、调用执行、被 deny 的工具不可见、卸载后完全回收。
5. **core 纯净守卫**：自动化测试以 AST 扫描 `src/bookfriend/harness/**`，禁止 import `novel_harness` / `bookfriend` 业务模块（tools/agent/prompts/...），并禁止 seam 反向 import 具体 pack。

## 2. 非目标

- 不替换生产 `server.py` / `agent.py` 的模型循环与系统提示词；novel 完整 system prompt / `_run_research()` / 旧 endpoint 删除归 V1-10b cutover（D-12/D-13/D-30/D-31）。
- 不实现 Cordis 插件树/profile/bundle/patch（D-09）；pack 是显式注册的声明式对象，不是插件加载器。
- 不做 scope/restriction 的完整 DSH 语义（D-03）；`policies` 只作用于被 mount 的 pack 组成，基础 registry 中的工具不受影响（D-47）。
- 不新增 durable 事件词汇；模型可见面继续由 `request/header.tools` + `system/message source.sections` 记录（D-49）。
- 不新增书友能力；不做书级/读者记忆扩展（ADR-007 后置）。

## 3. S0 范围裁决（复述）

| 404 §2.11 项 | 本阶段处理 |
|---|---|
| domain pack = tools + prompts + policies 的 registry 注册接口 | `harness/domain/{types,registry}.py` + `harness/tools/errors.py` + `ToolDefinition.guidance`；smoke pack 全量消费四项 |
| core 不 import novel 类型 | 新 seam 只依赖 harness 内部类型；AST 守卫测试固定 |
| 逐工具把 `BookTools.execute` if/else 迁到 registry，注册后删除旧分支 | novel pack 承载 11 个 `ToolDefinition`；`BookTools.execute` 变 registry 派发；`BOOK_TOOL_SCHEMAS` 由 pack 规格派生 |
| 引用校验 | pack 局部 + mount 组成级 fail-closed；未解析引用、重名、歧义 policy 均抛 typed error |
| 非小说 smoke domain | `bookfriend/domains/smoke`（「机械钟表史」语料）+ demo 走完整 AgentLoop |
| D-25 遗留（retained/reinject） | 归入 prompts seam：domain pack 可注册 `PromptContext`（assemble 时动态求值），smoke + novel 各注册一个 context；被压缩的引用由 context 重注入而不改 V1-05 语义 |
| D-26 遗留（context 插件生命周期） | `mount` 统一注册/卸载 pack 的 sections/contexts/guidance，disposer 幂等回收 |

**S3 确认**：按用户持续授权（40 轮连续执行，除 Gate NO-GO、连续两轮阻塞、改变已裁决范围外不停），范围与退出标准在此复述后连续执行。

## 4. Wiki / DSH 源码证据（pin da0d9842，明细见 evidence JSON）

| 主张 | 锚点 |
|---|---|
| preset 决定会话看到的工具 schema 与 prompt 段，属模型可见事实，选择必须可重建 | `packages/preset/agent-preset-registry/src/session.ts:1-30` |
| preset 是声明式组合（id/name/order + 插件行）；行校验 name 必填、group 可嵌套 | `packages/preset/agent-preset-registry/src/definition.ts:1-38` |
| 工具注册 = schema + 执行 + 可选 guidance/presentation；同名冲突即报错；guidance 在同一 effect 注册 prompt 段并随工具回收 | `packages/core/tools/src/index.ts:160-199` |
| 工具限制 allow/deny 掩码；allow 只保留列名，deny 移除；空过滤器为配置错误 | `packages/core/tools/src/index.ts:269-291` |
| system prompt 的 tools 段按作用域取 schema 与 knownNames | `packages/core/tools/src/index.ts:149-157` |
| toolOrder 拒绝重复名；未注册名报错，已注册但被限制（restricted）的工具可以缺席；未列出的工具按 `<unlisted-tools>` 插入 | `packages/core/system-prompt/src/index.ts:262-296` |
| guidance 段只在查看作用域能解析到工具时渲染（按 section 聚合、order/retirement） | `packages/core/tools/src/index.ts:179-199` |
| 工具调用管线：pre-execute → approval → 执行 → 结果合并；未知工具任何 hook 前失败 | `packages/core/tools/src/index.ts:542-571` |
| persona 向 systemPrompt 注册 prefix/suffix 段，可选 complete/suppress runtime context | `packages/preset/persona/src/index.ts:19-66` |
| 子代理描述符以 toolFilter 限制子会话可见工具（组合在创建时决定） | `packages/subagent/subagent/src/child-agent.ts:203-217` |

## 5. 本地适配裁决

| # | 裁决 | 理由 / 与 DSH 差异 |
|---|---|---|
| D-47 | `policies` 的作用域 = 被 mount 的 pack 组成：`allow` 只能引用本组成工具；`deny` 只能移除本组成工具，命名基础 registry 工具报错；`tool_order` 可引用组成工具与基础工具。基础工具不受 pack 策略影响；需要整体裁剪时由组合者用 `AgentOptions.tool_filter`（V1-08a seam）。`tool_order` 与 DSH 一致：未注册名报错，已注册但被 `tool_filter` 裁掉的工具允许缺席（assembly 传入 `known_names`）；同一 prompt 表面同时只能有一个由 mount 持有的 `tool_order`，先卸载再换组成；本地不引入 DSH 的 `<unlisted-tools>` rest 标记（未列出工具恒按字典序追加） | DSH `tools.restrict` 是 scope 继承掩码（`index.ts:269-291`），本仓库 ToolRegistry 是扁平根、无 scope（D-03）。静默忽略对基础工具的 deny 会制造假安全感，因此 fail-closed 报错。scope 化留待 V1-10b 之后。`tool_order` 的缺席容忍取自 `system-prompt/index.ts:283-295`（V1-10b 的 depth 过滤会裁掉 `research`，不容忍会让 assemble 崩溃） |
| D-48 | tool guidance 为**静态文本**（`ToolGuidance(text, order, section)`），mount 时注册为 prompt 段、卸载时回收；不做 DSH 的查看作用域动态解析/retirement | 本仓库无 scope 视图（D-03）；一个 mount 即一个组成，guidance 与该组成同生共死。DSH 的 `guidanceText(viewing scope)` 在引入 scope 后扩展 |
| D-49 | pack 组成不新增 durable 事件；模型可见面已由 V1-04/05 记录：`request/header.tools=[{name}]`（`agent/loop.py:862`）与 `system/message source.sections`。DSH 需要 `agent-preset/selected` 是因为 preset 可在会话内切换（`session.ts:1-30`）；本仓库 mount 是进程级组成，不随会话变化。若 V1-10b 让 pack 按会话选择，再按 DSH 形状补事件 | 不发明无消费方的 durable 词汇；当前所有模型可见事实仍可重建 |
| D-50 | novel pack 的 output schema 分级：书本内容工具（list_chapters/search_text/read_chapter/stats/ask_user）为严格 `oneOf`（成功分支 + `{"error"}` 分支，additionalProperties=false）；结果形状由其他模块 DTO 拥有的工具（book_memory/wiki_search/wiki_get/update_reading_profile/research/web_search）用宽 `{"type":"object"}` | `output.schema` 在 harness pipeline 内强制（`tools/pipeline.py:394`），生产 shim 不经过；BookMap/BookMemory/WikiEntry/子代理结果/搜索 provider 的 DTO 由各自模块拥有，复制到 schema 会引入双份契约漂移。V1-10b cutover 若把这些工具跑进 harness 原生管线，再按实际输出收紧 |

## 6. 架构与接口

### 6.1 core：`src/bookfriend/harness/domain/`

- `types.py`
  - `DomainPolicies(tool_order=(), tool_allow=None, tool_deny=())`：元素非空字符串、重复即报错；显式 `tool_allow=()`（物化空掩码）为配置错误（DSH `restrict({})` 同义）；三项全空的对象同样报错；`tool_order` 单独声明合法；`to_record()` 供 demo 输出。
  - `DomainPack(id, order=0, tools=(), prompt_sections=(), prompt_contexts=(), policies=None)`：`id` 非空、order 为 int（非 bool）；pack 局部重名校验：工具名、section 名、context 名、guidance 段名；mount 再做跨 pack 与既有表面的冲突校验；registry 用冻结 dataclass。
  - `DomainCompositionError`（`harness/tools/errors.py`，`DOMAIN_COMPOSITION_ERROR`）：组成/引用/重名/歧义 policy 的统一 typed error；工具名与 registry 冲突沿用 `ToolCompositionError`。
- `registry.py`
  - `DomainPackRegistry.register(pack) -> disposer`：id 唯一；返回时未挂载。
  - `DomainPackRegistry.mount(*, tools: ToolRegistry, prompt: SystemPrompt | None = None, only: Sequence[str] | None = None) -> disposer`：
    1. 选择：`only` 未知 id / 空选择 / 非序列 → `DomainCompositionError`/`TypeError`；按 `(order, 注册序)` 排序。
    2. 工具：跨 pack 重名、与 `tools.get_all()` 重名 → `ToolCompositionError`（同 DSH 同名冲突）。
    3. prompt 表面：pack 含 sections/contexts/guidance/tool_order 而 `prompt is None` → `DomainCompositionError`。
    4. prompt 名：sections（含 guidance 段名，默认 `tool:<name>`）与 contexts 跨 pack 去重、与 `prompt.section_names()/context_names()` 冲突 → `DomainCompositionError`。
    5. policies：`tool_order` 与 `tool_allow` 各自至多一个 pack 声明（多声明=歧义错误）；`allow` 名必须全部解析到组成工具；`deny` 名若解析到基础工具则报错（D-47），未知名容忍（DSH deny 语义）；`tool_order` 名必须解析到（可见组成工具 ∪ 基础工具），且 assemble 时可缺席已知但被 filter 裁掉的工具。
    6. 注册：仅注册通过掩码的工具；visible 工具如有 guidance 注册 `prompt.section(...)`；注册 pack sections/contexts；`tool_order` 通过 `prompt.tool_order()`（改为返回 disposer，保存并恢复前值）。
    7. 事务性：任一步失败 → 逆序回收已注册项后重抛；返回的 disposer 幂等。
  - `packs()`、`get(id)`、`__len__` 供组合者/诊断使用。

### 6.2 core：`ToolDefinition.guidance`

- `ToolGuidance(text: str, order: int = 0, section: str | None = None)`；`ToolDefinition` 新增可选字段 `guidance`（默认 `None`，既有构造不受影响）。
- 仅 `DomainPackRegistry.mount` 消费；`ToolPipeline` 不感知 guidance（DSH 中 guidance 也是注册期副作用，`index.ts:179-199`）。

### 6.3 core：`SystemPrompt` 增量

- `section_names() -> tuple[str, ...]`、`context_names() -> tuple[str, ...]`：暴露当前生效（同名取最新）的段/context 名，供 mount 冲突校验；`default_text` 视为 `base` 段。
- `tool_order(names) -> disposer`：保存前值并在 dispose 时恢复（原调用方忽略返回值不受影响）。

### 6.4 novel domain pack：`src/bookfriend/domains/novel/`

- `pack.py`
  - `NOVEL_TOOL_SPECS`：11 个 `NovelToolSpec(name, description, parameters, output)`（参数/描述与原 `BOOK_TOOL_SCHEMAS` 完全一致，迁出原 if/else 中的参数默认与校验逻辑）。
  - 执行函数 `_run_<name>(host, args)`：原 `BookTools.execute` 分支逐字迁移；参数校验失败抛 `ToolInputError(message)`（`harness/tools/errors.py` 新增，继承 `Exception`，str 为旧错误文本），`research`/`web_search` 等「能力不可用」仍返回 `{"available": false, ...}` 值（旧契约）。
  - `build_novel_pack(host) -> DomainPack`：把 specs 绑定 host，输出 `DomainPack(id="novel", order=100, tools=..., prompt_sections=(novel-domain section,), prompt_contexts=(novel-session context,), policies=DomainPolicies(tool_order=11 names))`。
  - `book_tool_schemas() -> list[dict]`：把 specs 转为旧 chat-completions `{"type":"function","function":{...}}` 形状（`BOOK_TOOL_SCHEMAS` 的唯一来源）。
  - host 以 `Protocol` 声明（book/web/usage/memory/book_map/knowledge/research_runner/profile_update + 4 个上限配置），`bookfriend.tools.BookTools` 结构满足；pack 不 import `bookfriend.tools`（无环）。
- `bookfriend/tools.py`
  - `BookTools.__init__` 末尾：`self.tool_registry = ToolRegistry("novel tools")`，逐个 `register(tool)` from `build_novel_pack(self).tools`。
  - `execute(name, args)`：`get(name)` → 未知名 `{"error": f"未知工具：{name}"}`；构造 `ToolRunContext(call_id="", tool_name=name, arguments=args, cancel=CancelToken())`；`ToolInputError` → `{"error": str}`；`TypeError/ValueError` → `{"error": f"参数错误：{exc}"}`；其他异常 → `{"error": f"{type(exc).__name__}: {exc}"}`。旧分支与 `_compact_search_result`/`_looks_like_regex` 全部删除。
  - `BOOK_TOOL_SCHEMAS = book_tool_schemas()`（保持给 `agent.py`/`verify.py` 的既有形状与顺序）。

### 6.5 smoke domain：`src/bookfriend/domains/smoke/`

- 语料：`CORPUS` —— 「A Short History of Mechanical Timekeeping」三则笔记（verge escapement / pendulum clock / marine chronometer），文本不出现在仓库其他位置（C11「第二本非小说」）。
- 工具：`notes_list`、`notes_search`、`notes_read`、`notes_private`（返回 `{"error": "restricted"}`，被 deny policy 隐藏，用于证明策略生效）。
- prompts：section `smoke-domain`（语料说明，`interpolate=True` 使用 `{{tools}}`）、context `smoke-session`（`AssembleContext` 动态求值，输出 `domain=smoke session=...`）、`notes_search` guidance（「snippet 只用于定位，引用前 read」）。
- policies：`tool_order=("notes_list","notes_search","notes_read")`，`tool_deny=("notes_private",)`。

## 7. 迁移与错误契约（BookTools）

| 旧行为 | 迁移后 |
|---|---|
| `execute` 内 11 段 `if name == ...` | `ToolRegistry.get(name)` + `ToolDefinition.execute` |
| 参数校验返回 `{"error": "…"}` | `ToolInputError("…")` → shim 还原同一 dict |
| `TypeError/ValueError` 捕获为 `参数错误：…` | 由 domain 函数抛出的 `ValueError/TypeError` 仍走 shim 同一格式 |
| 未知工具 `{"error": "未知工具：x"}` | registry 未命中，同一文本 |
| domain 级错误值（如 `book.search` 正则错误、`read_chapter` 越界） | 原样返回（仍是成功值为 `{"error"}` 的旧契约） |
| `BOOK_TOOL_SCHEMAS` 手写 246 行 | `book_tool_schemas()` 从 specs 派生，名称/描述/参数/顺序不变 |

## 8. 测试与证明计划

- pack 局部校验：id 空/重复、order 非 int、工具重名、section/context 重名、空 policy 掩码、allow/deny 元素非法。
- mount 组成级：跨 pack 工具重名（含与基础 registry 重名）、section/context 名跨 pack 与表面冲突、未知/空/非序列 `only`、prompt 缺失但 pack 带 prompts、allow 引用未知工具、deny 引用基础工具、`tool_order` 引用未知工具、双 `tool_order`/双 `allow` 歧义、第二个 mount 抢占 `tool_order`、事务回滚（后续冲突时前序注册全部撤销）、disposer 幂等、卸载恢复 tool_order 前值（前值与 pack 顺序不同）。
- 消费证明：mount 后 `ToolRegistry.model_schemas()` 为可见工具集且顺序受 `tool_order` 约束；`SystemPrompt.assemble` 的 sections 含 pack 段与 guidance 段（smoke 段插值 `{{tools}}`）、contexts 含动态 context；deny 工具不在 schema/registry 中；`tool_filter` 下的 assemble 正常；unmount 后全部消失。
- core 纯净：AST 扫描 `src/bookfriend/harness/**` 禁止 import `novel_harness` 与 `bookfriend` 非 harness 模块；`harness/domain/**` 禁止 import `bookfriend.domains`。
- novel pack：stub host 下 11 工具 build/execute（list/search/read/stats/ask/web/memory 不可用分支/知识库/wiki/profile/research 不可用分支）；`BOOK_TOOL_SCHEMAS` 名称顺序与 pack 一致；`BookTools.execute` shim 错误文本与旧测试（`test_generic.py`、`test_agent_internals.py:356`）一致；把 registry 中某工具 execute 替换为哨兵，证明 shim 无 if/else 分支。
- 脚本 demo：`scripts/v1_10a_demo.py`（18 checks，落 `V1-10a-demo.json`）：pack 注册/挂载、模型 schema 顺序、deny 隐藏、guidance/段/context 出现在 assemble、脚本化 AgentLoop 四次工具调用 + 最终答案、request/header 记录工具名、未知工具调用失败、卸载回收、引用错误负例、novel pack 合同与 BookTools shim 错误契约。
- 回归：全量 pytest + ruff + 既有前端套件（本阶段不改前端）。

## 9. 退出标准映射

| 404 退出标准 | 证明 |
|---|---|
| domain pack registry 接口（tools+prompts+policies） | mount/disposer 单测 + demo 装配 |
| core 不 import novel 类型 | AST 守卫测试 0 命中 |
| if/else 迁到 registry 并删除旧分支 | `BookTools.execute` 仅派发；哨兵测试；11 工具输出与旧测试一致 |
| 引用校验 | 负例测试全集（重名/未知引用/歧义/回滚） |
| 非小说 smoke domain 完成 | smoke pack + AgentLoop demo（第二本非小说语料）+ C11 seed |

## 10. 风险

- 迁移语义漂移：旧分支错误文本与返回形状是生产契约；shim 逐字还原并以既有测试 + 新增哨兵测试双钉。
- 组合期线程安全：mount/unmount 属组成期操作，不与 AgentLoop 并发；registry 仍加锁保护 id 表。
- 宽 output schema（D-50）：仅影响 harness 原生管线的校验强度；生产 shim 不校验，V1-10b 收紧。
- 生产 prompt 未迁移：novel pack 只含域说明段/context，完整系统提示词与模式拼接仍在 `agent.py`，V1-10b cutover 时整体迁入。

## 11. 审查记录（S7/S8）

三轮独立审查（独立子代理，fresh context；明细见 `V1-10a-review-ledger.json`）：

- **Round 1 `blocking_open`**：F1 blocking——`tool_order` 与 `AgentOptions.tool_filter` 冲突会让 assemble 崩溃（DSH 允许"已注册但被 restrict"的工具缺席）；F2-F7 非阻塞（第二 mount 覆盖 `tool_order`、context 冲突无测试、unmount 恢复测试非判别、哨兵只覆盖一个工具、相对 import 纯度绕过、文档漂移/STATE 格式化）；F8-F12 nit（DECISIONS 缺 D-47..D-50、demo 伪证、空 `only`、`tool_order` 重复、schema 别名）。
- **Round 2 `zero_blocking`**：F1-F12 修复均被新钉判别；新发现 6 项 nit（schema 参数未钉、回滚释放未钉、included registry 冲突未钉、`_order_guard` 未真正使用、文档残余、guidance-only `needs_prompt` 未钉），全部修复。
- **Round 3 `zero_blocking`**：复核 R2 修复（变异矩阵里参数/schema、回滚、included 冲突、guidance 均 CAUGHT）；R3-F1 指出锁删除 mutant 在旧判别测试下存活——补 overlap 检测（无锁时 overlap=True，20/20 有锁稳定），并加 GC 清理/身份校验；R3-F4 记录本地 `tool_order` 不实现 DSH `<unlisted-tools>` 标记；其余文档 nit 修复。

累计变异矩阵（三轮，非等价 mutant）：`known_names` 容忍、截断 loop 传参、重复顺序拒绝、第二 mount ownership、context 冲突两处、unmount 恢复、硬编码 shim 分支（含全 11 工具哨兵）、相对 import 纯度、schema 参数别名、`allow` 空掩码、deny 未知容忍反转、空/非序列 `only`、失败/卸载释放 ownership、GC 清理、base include 冲突、guidance needs_prompt——全部 CAUGHT。等价 mutant：novel pack guidance 为空（guidance 分支由 smoke/合成 pack 覆盖）。

## 12. S9/S10 完成状态

- 接线证明：`scripts/v1_10a_demo.py`（脚本消费者，18 checks）——非小说 smoke pack 经 `DomainPackRegistry.mount` 装配，脚本化 `AgentLoop` 完成 4 次工具调用与最终回答；`request/header.tools`、system admission、runtime context 均记录 pack 可见面；deny/未知工具失败、卸载回收、引用错误负例、novel pack 合同与 shim 错误契约全部断言。生产 `agent.py` 不 import harness，cutover 仍归 V1-10b。
- 回归：全量 956 passed / 4 skipped；ruff clean；前端 9 files / 73 tests + build + lint；证据审计 1351 条 0 漂移；C11 seed 由 smoke demo 覆盖。
- 产物：本设计、`V1-10a-evidence.json`（10 条）、`V1-10a-gate.json`（G0-G6）、`V1-10a-review-ledger.json`（3 rounds）、`V1-10a-demo.json`；S11 commit 见 STATE。
