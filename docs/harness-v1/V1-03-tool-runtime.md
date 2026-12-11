# V1-03：Tool runtime（registry、schema、pipeline、batch）

> 父计划：`docs/开发404.md`
>
> 状态：完成并审查通过（六轮独立审查，第六轮完成条件已满足）
>
> 日期：2026-12-11
>
> DSH 基线：`da0d9842537f4ce472691d53ad9467eaa5a0b0a8`
>
> 依赖：V1-01（session/event 内核）、V1-02a（LLM runtime）、V1-02b（Messages adapter）

## 1. 目标

在 `src/bookfriend/harness/tools/` 建立 provider-neutral 的工具运行时，作为 V1-04 AgentLoop 的执行底座：

- `ToolDefinition`：模型 schema + host-only 执行/输出/展示元数据；
- `ToolRegistry`：注册、注销、include、按名字解析；
- JSON Schema 参数与输出校验；
- `ToolPipeline`：参数快照、approval/pre-execute、dispatch、结构化结果；
- per-call timeout；
- 并行 batch：concurrency-safe 并行、exclusive 屏障、按模型顺序提交；
- 结构化错误与模型可读的 tool result；
- `ToolResult.to_message()`，能进入 V1-02a 的模型历史和 V1-04 的 step；
- `ToolCallView` / `ToolResultView` 展示词汇；
- approval seam：没有 approval service 时 fail-closed，不静默放行危险工具。

## 2. 非目标

本 V1 不做：

- AgentLoop / turn / step / inbox / cancel 编排（V1-04）；
- Session 写入、`tool/call` / `tool/result` 事件、approval 审计事件（V1-04/V1-06）；
- 具体业务工具（读文件、搜索、bash、web 等）；
- scope 分层、shadow、restriction、`ToolStep` 冻结（V1-04 或后续）；
- PTC / `run_code` / program bindings；
- MCP、sandbox、environment、subagent、job；
- system prompt guidance、`projectContent`、`finalizeContent`、post-execute waterfall；
- 文件/图片/音频工具结果；V1-03 的模型 tool result 仍是 text-only，和 V1-02a `ToolResultMessage` 对齐；
- 前端展示实现；只定义 view 词汇和纯 presenter seam。

这些不是降级：V1-03 只承担工具执行内核，AgentLoop 和 Session 落账由后续 V1 接上。

## 3. Wiki 主张

| wiki 页面 | 主张 | 初始可信度 |
|---|---|---|
| `06-tools.md` 1-1 | `ToolRegistry` 只是可直接调用条目的集合；batch 属于 `ctx.tools.execute()` | 高 |
| `06-tools.md` 1-4 | 成功值先过 `output.schema`，再经纯 `render` / `presentationMeta` 投影 | 高 |
| `06-tools.md` 1-5 | 参数在任何 policy 前做无损 JSON 快照并深冻结 | 高 |
| `06-tools.md` 1-7 | 并行分类 fail-closed：只有 exact `true` 是 parallel | 高 |
| `06-tools.md` 1-8 | dispatch 可重叠，但 policy、结果和结果上下文按模型调用顺序提交 | 高 |
| `06-tools.md` 1-9 | 取消不抛弃已启动 body；按 `bodyInvoked` 选择 `ABORTED` / `ABORTED_BEFORE_DISPATCH` | 高 |
| `06-tools.md` 1-10 | `timeoutMs` 是协作式预算，由 `tools/execute` wrapper 实现，不进入模型 schema | 高 |
| `06-tools.md` 4.5 | 成功带 canonical `value` + `content`；失败只带结构化 error，不带成功 value | 高 |
| `06-tools.md` 7.1 | `presentCall` / `presentResult` 返回 card-tagged view；UI 不按工具名特判 | 高 |
| `13-security-runtime.md` SEC-06 | `tools/pre-execute` 返回 `ask` 时必须经 approval；没有 approval service 时 fail-closed | 高 |

## 4. DSH 源码证据

| 路径 | 行号 | 片段/事实 | 说明 |
|---|---|---|---|
| `packages/core/tools/src/registry.ts` | 17-30 | `register` / `include` / `get` / `getAll` | registry 最小契约 |
| `packages/core/tools/src/contracts.ts` | 18-26 | `ToolOutputDefinition { schema, render, presentationMeta? }` | 输出契约 |
| `packages/core/tools/src/contracts.ts` | 57-70 | `ToolDefinition extends ToolSchema`，含 `output` / `execute` | 模型 schema 与 host 字段分离 |
| `packages/core/tools/src/contracts.ts` | 93-100 | `timeoutMs` 是协作式预算，不进入模型 schema | timeout 语义 |
| `packages/core/tools/src/contracts.ts` | 369-373 | `ABORTED` / `ABORTED_BEFORE_DISPATCH` | 取消的两个 canonical code |
| `packages/core/tools/src/contracts.ts` | 375-397 | `ToolErrorInfo` / `ToolFailure` / `UNKNOWN_TOOL` | 结构化错误 |
| `packages/core/tools/src/contracts.ts` | 433-443 | `ToolOutputError` / `INVALID_TOOL_OUTPUT` | 输出校验失败 |
| `packages/core/tools/src/contracts.ts` | 481-495 | `PreToolDecision` / `PostToolDecision` | allow/deny/cancel/ask 形状 |
| `packages/core/tools/src/json-schema.ts` | 1-25 | 受支持 JSON Schema 子集：object/array/scalar、properties/required/additionalProperties/items/enum/const/oneOf | 参数/输出校验边界 |
| `packages/core/tools/src/entries.ts` | 40-58 | 注册时校验 output/render/schema/timeout/reserved name | definition 硬校验 |
| `packages/core/tools/src/pipeline.ts` | 204-217 | 参数在 policy 前做无损 JSON detach + deep freeze | 参数快照 |
| `packages/core/tools/src/pipeline.ts` | 305-344 | prepare 顺序：snapshot → pre-execute → approval/guards → cancel check | approval 位置 |
| `packages/core/tools/src/pipeline.ts` | 382-398 | body 启动后取消要 drain，按 `bodyInvoked` 选取消结果 | 取消语义 |
| `packages/core/tools/src/pipeline.ts` | 421-435 | dispatch 运行 `tools/execute` waterfall；body 前再次检查 definition/cancel | dispatch 边界 |
| `packages/core/tools/src/pipeline.ts` | 671-682 | 成功值 snapshot → output schema → freeze → render | 输出路径 |
| `packages/core/tools/src/pipeline.ts` | 572-608 | `ask` 经 approval；无 service/agent 时 fail-closed | approval seam |
| `packages/guard/timeout-policy/src/index.ts` | 56-75 | timeout 由 `tools/execute` wrapper 派生 deadline | timeout 实现位置 |
| `packages/core/tools/src/batch.ts` | 74-91 | 连续 parallel 成组；exclusive 单独成组 | batch 分组 |
| `packages/core/tools/src/batch.ts` | 139-150 | 结果按模型顺序提交 | ordered commit |
| `packages/core/tools/src/batch.ts` | 186-201 | rolling pool + 每次启动前重新分类 | 并行调度 |
| `packages/core/tools/src/batch.ts` | 225-233 | abort 后未启动调用合成 `ABORTED_BEFORE_DISPATCH` | abort 记录 |
| `packages/core/tools/src/presentation.ts` | 42-46 | `ToolCallView = generic | terminal | diff` | 展示词汇 |
| `packages/core/tools/src/presentation.ts` | 132-140 | `ToolResultView` 多 card 词汇 | 展示词汇 |

## 5. 与 wiki 的差异

1. **V1-03 不实现 scope/restriction/shadow/`ToolStep`。** DSH 的 `ToolsService` 用 scope 链解析可见工具；V1-03 用扁平 `ToolRegistry`，include 保持活视图。scope 留给 V1-04 的 AgentLoop/Agent 配置。
2. **V1-03 不实现 PTC / `run_code` / program bindings。** DSH 的 PTC root 只暴露一个 program entry；V1-03 的 registry 直接暴露所有注册条目。
3. **V1-03 不写 Session。** DSH pipeline 的 `tools/result` observer、approval `approval/asked` / `approval/decided` 审计由后续 V1 接上；V1-03 只返回结构化结果。
4. **V1-03 的 timeout 是 Python 协作式预算。** DSH 用派生 AbortSignal；Python 用 `CancelToken` + deadline。deadline 触发后先发取消信号，等协作式 body drain 到 quiescence，再返回 `TOOL_TIMEOUT`；同进程 Python 不能硬杀不合作的 body。V1-04 负责任务级 turn 收尾/记录。
5. **V1-03 的 batch 分类在 group 形成时读取。** DSH 在每次启动下一个调用前重新读 `executionMode()`，允许 registry 在 batch 中改变后续分类。V1-03 接受“batch 中不更换 registry”的约束；动态 reclassification 留给 V1-04。
6. **V1-03 的模型 tool result 仍是 text-only。** 这是 02a `ToolResultMessage` 的现有契约；UI view 可以带结构化 content，但不进入模型历史。

## 6. 设计契约

### 6.1 包结构

```text
src/bookfriend/harness/tools/
  __init__.py
  errors.py          # failure codes + ToolRuntimeError
  schema.py          # JSON-safe snapshot, supported schema subset, validation
  types.py           # ToolDefinition, ToolOutput, ToolResult, ToolExecution
  registry.py        # ToolRegistry
  presentation.py    # ToolCallView / ToolResultView vocabulary
  approval.py        # ApprovalRequest / ApprovalProvider / PreToolDecision
  pipeline.py        # ToolPipeline
  batch.py           # execute_tool_batch
```

### 6.2 核心类型

```python
@dataclass(frozen=True)
class ToolOutput:
    schema: Mapping[str, Any]
    render: Callable[[Mapping[str, Any], Any], Sequence[TextBlock]]
    presentation_meta: Callable[[Mapping[str, Any], Any], Any] | None = None

@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: Mapping[str, Any]
    output: ToolOutput
    execute: Callable[[Mapping[str, Any], ToolRunContext], Any]
    timeout_s: float | None = None
    concurrency_safe: Callable[[Mapping[str, Any]], bool] | None = None
    present_call: Callable[[Mapping[str, Any]], ToolCallView | None] | None = None
    present_result: Callable[
        [Mapping[str, Any], ToolResult], ToolResultView | None
    ] | None = None
```

规则：

- `name` 非空；`parameters` 必须是受支持的 object-root schema；
- `output.schema` 必须是受支持 schema；
- `execute` / `render` 必须是 callable；
- `timeout_s` 若存在必须是正有限数（DSH 的 `timeoutMs` 换成秒）；
- `concurrency_safe` 只有在返回 exact `True` 时才并行；
- `present_call` / `present_result` 必须纯、无副作用；异常时返回 `None`，由 UI 回退到 generic（与 DSH 的 `undefined` 语义一致）。

```python
@dataclass(frozen=True)
class ToolFailure:
    message: str
    name: str | None = None
    code: str | None = None
    reason: str | None = None

@dataclass(frozen=True)
class ToolResult:
    call: ToolCallBlock
    is_error: bool
    content: tuple[TextBlock, ...]
    value: Any | None = None
    error: ToolFailure | None = None
    meta: Any | None = None
    call_view: ToolCallView | None = None
    result_view: ToolResultView | None = None
```

成功结果不得带 `error`；失败结果不得带成功 `value`，且必须有 `error`。

`ToolResult.to_message()` 返回 `ToolResultMessage(call.id, content, is_error)`，供 V1-04 写入模型历史。

### 6.3 Registry

```python
class ToolRegistry:
    def register(self, tool: ToolDefinition) -> Callable[[], None]: ...
    def include(self, registry: ToolRegistry) -> Callable[[], None]: ...
    def get(self, name: str) -> ToolDefinition | None: ...
    def get_all(self) -> tuple[ToolDefinition, ...]: ...
    def model_schemas(self) -> tuple[ToolSchema, ...]: ...
```

- 同名重复注册 fail；返回的 disposer 幂等。
- include 是活视图：源 registry 后续增删在下一次 `get` / `get_all` 可见。
- include 自身或循环 include fail。
- 跨 include 出现同名条目时 fail-closed，抛 `ToolCompositionError`，不做静默 shadow。
- `model_schemas()` 只投影 name/description/parameters，不带 execute/timeout/output。

### 6.4 JSON Schema 子集

支持：

- `type`: `object` / `array` / `string` / `number` / `integer` / `boolean` / `null`；
- `properties` / `required` / 布尔 `additionalProperties`（object）；
- `items`（array）；
- scalar `enum` / `const`（仅 scalar type；`const` 必须在 `enum` 内）；
- exact-one `oneOf`（至少两个分支；不能与 `type`、properties/required/additionalProperties/items/enum/const 同用）；
- 注解 `description` / `title` / `default` / `examples`（`description`/`title` 必须是字符串；`default`/`examples` 必须是 lossless JSON）。

没有 `type` 也没有 `oneOf` 的 schema 只能是 annotation-only；其他约束关键字在注册时 fail。不支持的关键字或位置错误的 keyword 同样在注册时 fail，不静默忽略。

参数校验规则：

- 空字符串 arguments 解析为 `{}`；
- 非法 JSON 原样保留为字符串，交给参数校验产生 `INVALID_ARGS`；
- 参数先做无损 JSON snapshot，再验证、再深冻结；
- 非 JSON 值、非字符串 object key、NaN/Infinity、循环引用直接失败；过深嵌套触发 Python 序列化限制时也转成结构化错误；
- 数字必须是有限 double 域：超出 float 范围的大整数、`-0.0` 拒绝；这是 DSH `isJsonNumber` 的 Python 对齐。

### 6.5 Pipeline

```python
pipeline = ToolPipeline(
    registry,
    approval=approval_provider_or_none,
    pre_execute=pre_execute_or_none,
)
prepared = pipeline.prepare(call, cancel)
result = pipeline.dispatch(prepared, cancel)
```

prepare：

1. 解析 arguments；
2. 无损 JSON snapshot + deep freeze；
3. schema 校验；
4. `pre_execute(execution)`，默认 allow；
5. ask 时调用 approval；没有 provider -> `APPROVAL_UNAVAILABLE`；
6. 检查取消；
7. 生成纯 `call_view`。

dispatch：

1. 再次检查 caller cancel；
2. 派生 deadline token（timeout）；
3. 调 `execute(args, ctx)`；
4. deadline 触发后先发取消信号，等协作式 body drain 到 quiescence，再返回 `TOOL_TIMEOUT`；
5. body 返回后检查 timeout/cancel；
6. snapshot output + `output.schema` 校验；
7. `render` -> `TextBlock`；
8. `presentation_meta`（如果有）；
9. `present_result`（如果有）；
10. 返回 `ToolResult`。

错误映射：

| 条件 | code |
|---|---|
| 未知工具 | `UNKNOWN_TOOL` |
| registry 重名/循环 | `TOOL_COMPOSITION_ERROR` |
| 工具 schema 超出子集 | `UNSUPPORTED_SCHEMA`（注册时拒绝） |
| JSON/参数/schema 错误 | `INVALID_ARGS` |
| 输出 schema / render / presentation_meta 错误 | `INVALID_TOOL_OUTPUT` |
| tool body 普通异常 | `TOOL_ERROR` |
| 超时 | `TOOL_TIMEOUT` |
| body 启动后取消 | `ABORTED` |
| body 启动前取消 | `ABORTED_BEFORE_DISPATCH` |
| pre-execute deny | `TOOL_DENIED` |
| approval reject | `APPROVAL_REJECTED` |
| approval cancel | `APPROVAL_CANCELLED` |
| approval 不可用 | `APPROVAL_UNAVAILABLE` |

失败结果内容为 text（`Error: ...`），并带 structured `ToolFailure`；不会抛出到 batch 外层。

### 6.6 Batch

```python
result = execute_tool_batch(
    calls,
    pipeline,
    cancel=cancel_or_none,
    max_parallel=10,
)
```

- 连续 parallel 调用组成一组；exclusive 调用单独成组并形成屏障；
- `max_parallel` 只限制并行 dispatch；
- dispatch 可重叠，结果按模型调用顺序提交；
- 取消时：已启动调用先 drain；未启动调用合成 `ABORTED_BEFORE_DISPATCH`；
- prepare 失败的结果仍按模型顺序占位，不改变后续 index；
- batch 不抛 tool 失败，只返回 `ToolBatchResult(results, aborted)`。

### 6.7 Approval seam

```python
@dataclass(frozen=True)
class ApprovalRequest:
    tool_name: str
    call_id: str
    arguments: Mapping[str, Any]
    reason: str | None = None
    cancel: CancelToken | None = None

ApprovalOutcome = Literal[
    "allow_once", "rejected", "cancelled", "unavailable"
]

class ApprovalProvider(Protocol):
    def request(self, request: ApprovalRequest) -> ApprovalOutcome: ...
```

- `pre_execute` 返回 `ask` 时才请求 approval；
- 只有 `allow_once` 继续；其余全部 deny/fail-closed；
- 没有 provider -> `APPROVAL_UNAVAILABLE`；
- V1-03 不写 Session；approval 审计由 V1-04/V1-06 接上。

### 6.8 Presentation

提供 card-tagged view 词汇：

- call：`generic` / `terminal` / `diff`；
- result：`generic` / `terminal` / `diff` / `search` / `read` / `web`。

V1-03 只定义纯数据结构和 presenter 调用；UI bridge、持久化、replay 展示留给 V1-06。

## 7. 验收标准

1. **Registry**
   - 注册/解析/注销/include 正常工作；
   - 同名、循环 include、跨 include 重名 fail-closed；
   - `model_schemas()` 不泄漏 host 字段。
2. **Schema**
   - object/array/scalar、required、additionalProperties、items、enum/const、oneOf 的合法/非法用例正确；
   - 不支持 keyword 在注册时拒绝；
   - 非 JSON 参数、非法 JSON、NaN、非字符串 key 有确定错误。
3. **Pipeline**
   - 成功结果带 value/content/meta；
   - 参数错误、未知工具、body 异常、输出错误、render 错误、超时、取消都有确定 code；
   - timeout 能中断协作式 body 并返回 `TOOL_TIMEOUT`；
   - approval allow/reject/cancel/unavailable 都有确定结果；
   - pre-execute deny/cancel 生效。
4. **Batch**
   - concurrency-safe 调用真实重叠；
   - exclusive 调用不与前后并行，并形成屏障；
   - 结果严格按模型顺序；
   - max_parallel 生效；
   - 取消时已启动调用完成、未启动调用得到 `ABORTED_BEFORE_DISPATCH`。
5. **模型历史**
   - `ToolResult.to_message()` 产出 `ToolResultMessage`；
   - `ToolRegistry.model_schemas()` 产出 02a 可用的 `ToolSchema`；
   - 新增工具不需要改 pipeline/batch。
6. **边界/回归**
   - 不写 Session，不改 API/前端，不 import 旧 `novel_harness`；
   - V1-01/02a/02b 测试继续通过；
   - ruff clean；wiki 证据审计 0/0/0/0。

## 8. 测试计划

```text
tests/test_harness_v1_03_schema.py
tests/test_harness_v1_03_registry.py
tests/test_harness_v1_03_pipeline.py
tests/test_harness_v1_03_batch.py
tests/test_harness_v1_03_presentation.py
tests/test_harness_v1_03_conformance.py
```

覆盖：

- schema：合法/非法 schema、嵌套对象、数组、enum/const、oneOf、additionalProperties、无损 JSON；
- registry：注册/注销/include/循环/重名/model_schemas；
- pipeline：成功、参数错误、未知工具、异常、输出错误、render 错误、timeout、cancel、approval；
- batch：并行重叠、exclusive 屏障、顺序提交、max_parallel、abort 合成结果；
- presentation：generic/terminal/diff 的纯 presenter 和 fallback；
- conformance：ToolResult -> ToolResultMessage，ToolDefinition -> ToolSchema，新增工具不改 pipeline。

## 9. 风险与回滚

| 风险 | 处理 |
|---|---|
| Python 线程无法硬杀不合作工具 | timeout 用协作式 CancelToken；触发后等待 body drain 到 quiescence 再返回 `TOOL_TIMEOUT`；不合作 body 会阻塞在 drain，这是 DSH 的协作式契约 |
| 并行工具共享状态竞争 | 只有 exact `True` 才并行；工具声明为 concurrency-safe 即承诺线程安全 |
| approval 被绕过 | `ask` 必须在 pipeline 内解析；无 provider fail-closed；测试覆盖 |
| schema 子集过窄 | 只接受明确支持的 keyword；不支持时注册失败，不静默忽略 |
| batch 结果顺序错乱 | 结果按模型 index 提交；测试用完成顺序相反的并行工具验证 |
| 改动 V1-02a 公共契约 | 只 import `ToolSchema` / `ToolCallBlock` / `ToolResultMessage`，不改 02a 类型 |

回滚：

- V1-03 只新增 `harness/tools/` 与测试；
- 删除包即可回滚；不涉及 Session/API/前端。

## 10. Wiki 反哺项

实现完成后：

1. `docs/dsh-wiki/17-migration-saas.md` 增加“V1-03 实施注记”：
   - 扁平 registry vs DSH scope；
   - JSON Schema 子集；
   - timeout/approval/batch 的差异；
   - 测试和真实工具数量。
2. 如果发现 wiki 06 的 DSH 行号/片段漂移，按源码修正并重跑证据审计。
3. 证据审计保持 0/0/0/0。

## 11. 实现结果（2026-12-11）

新增：

```text
src/bookfriend/harness/tools/
  __init__.py
  approval.py
  batch.py
  errors.py
  pipeline.py
  presentation.py
  registry.py
  schema.py
  types.py
tests/v1_03_helpers.py
tests/test_harness_v1_03_schema.py
tests/test_harness_v1_03_registry.py
tests/test_harness_v1_03_pipeline.py
tests/test_harness_v1_03_batch.py
tests/test_harness_v1_03_presentation.py
tests/test_harness_v1_03_conformance.py
```

结果：

- V1-03 子集：69 passed；
- 全量后端：646 passed + 4 skipped（4 个 skip 为 02b live smoke）；
- ruff：clean；
- wiki 证据审计：0/0/0/0；
- 未写 Session，未改 API/前端/旧应用，未改 02a 公共契约；
- 未注册具体业务工具；V1-04 可直接用 `ToolRegistry.model_schemas()` 和 `ToolResult.to_message()`。

说明：

- Python timeout 用 `CancelToken` + deadline；协作式 body 在 deadline 后返回 `TOOL_TIMEOUT`；
- batch 用线程池实现并行 dispatch，结果按模型顺序提交；
- `ToolResult.value` 是 execution-local；`to_record()` 不持久化 value，和 DSH 一致；
- approval 只定义 seam 和 fail-closed 结果；Session 审计留给 V1-04/V1-06。

## 12. 审查记录

### 12.1 第一轮独立审查（2026-12-11）

阻塞项及修复：

1. **非法 `PreToolDecision.kind` 会 fail-open 执行工具**：`PreToolDecision` 只做类型注解，未知 kind 落到默认 allow。
   - 修复：`PreToolDecision.__post_init__` 校验 kind/reason/code；pipeline 对未知 kind 也返回 `TOOL_DENIED`。
   - 测试：rogue decision、非法字段、`PreToolDecision("bogus")`。
2. **JSON Schema 子集比 DSH 宽**：允许 `type + oneOf`、无 type 的 enum/const、object/array 上的 enum/const、const 不在 enum 内、非字符串 description/title。
   - 修复：`assert_supported_schema` 对齐 DSH 子集；annotation-only 只允许注解；const 必须属于 enum。
   - 测试：上述每个非法用例。
3. **deep freeze 可被 `|=` / `__init__` 绕过**。
   - 修复：`FrozenDict` 增加 `__ior__` 和 `__init__` guard；嵌套字典仍只读。
   - 测试：`|=`、嵌套赋值、重复 `__init__`。
4. **循环/深层 JSON 会抛 `RecursionError`，不是结构化错误**。
   - 修复：`_assert_lossless_json` 改为带 active 集合的迭代遍历；`snapshot_json` / `parse_tool_arguments` 捕获 `RecursionError`；pipeline 在参数/输出边界兜底。
   - 测试：循环 list、深层值、循环工具输出。
5. **batch 让 registry composition error 逃逸**。
   - 修复：`prepare` 捕获 registry 查找异常并返回结构化结果；batch 对每个 prepare 再做一层兜底。
   - 测试：duplicate included registry 的 batch 结果。
6. **timeout 在 body 未 drain 时就提交结果**。
   - 修复：deadline 触发后先发取消信号，再等协作式 body 返回/清理，然后提交 `TOOL_TIMEOUT`；非合作 body 会阻塞 drain，这是 DSH 的协作式契约。
   - 测试：协作式 body 的 `finished` 必须在 result 前置位。
7. **render / presentation_meta 错误码与 DSH 不一致**。
   - 修复：统一为 `INVALID_TOOL_OUTPUT`（`ToolOutputError`），删除 `PROJECTION_ERROR`。
   - 测试：render 抛错、render 非 text、presentation_meta 抛错。

同时修复的非阻塞项：

- batch `max_parallel` 要求正整数；
- batch aborted 由 caller cancel 决定，不再单看结果 code；
- approval request 携带 caller cancel；
- approval cancelled + caller cancelled 归一为 `ABORTED_BEFORE_DISPATCH`；
- `ToolResult.error` 类型校验；
- 文档同步 schema/timeout/error code/presenter fallback 语义。

检查表：

- [x] ToolDefinition / output / registry 契约；
- [x] JSON Schema 子集与失败路径；
- [x] 参数 snapshot/freeze；
- [x] approval fail-closed；
- [x] timeout/cancel 两个 canonical code；
- [x] batch 并行重叠、exclusive 屏障、顺序提交、abort 合成；
- [x] tool result -> 模型历史；
- [x] 未改 Session/API/前端/02a 公共契约；
- [x] 无 key/敏感数据泄漏。

### 12.2 第二轮独立审查（2026-12-11）

阻塞项及修复：

1. **超长 JSON 整数让 `prepare` 抛 `ValueError`**：`json.loads` 的整数位数限制不是 `JSONDecodeError`。
   - 修复：`parse_tool_arguments` 捕获 `ValueError`；pipeline 参数边界捕获所有 `Exception`，统一 `INVALID_ARGS`。
   - 测试：5000 位整数参数的 direct `prepare`。
2. **大整数让 schema 校验/输出校验抛 `OverflowError`**：`math.isfinite` / `float()` 对任意 Python int 不安全。
   - 修复：统一 `_is_finite_number`，拒绝超出 double 域的大整数和 `-0.0`；参数/输出边界总兜底。
   - 测试：10**400 参数、10**400 输出、enum 大整数、巨大 timeout。
3. **输出/异常吞吐不完整，exclusive batch 仍可能抛**：自定义 Mapping 的 `items()`、自定义异常的 `__str__` 可以逃逸。
   - 修复：`snapshot_json` 包裹任意 `_assert_lossless_json` 异常；`exception_failure` 用安全 `str`；pipeline 输出 snapshot/validate/freeze 捕获所有 `Exception`；batch exclusive dispatch 加兜底。
   - 测试：BadMapping output、坏 `__str__` exception、exclusive batch containment。

同时修复：

- approval outcome 先做 `isinstance(str)` + 白名单校验；
- timeout 提交前检查已取消；
- 成功结果在 render/presentation 后再次检查 deadline/cancel；
- render/presentation_meta 异常消息走 `_safe_message`，坏 `__str__` 不再逃逸；
- 文档同步 drain/schema/error table。

第二轮阻塞项已清零，等待第三轮独立审查。

### 12.3 第三轮独立审查（2026-12-11）

阻塞项及修复：

1. **caller cancel 可能被误报为 `TOOL_TIMEOUT`**：`_run_with_timeout` 把所有 combined cancel 都当 timeout；body 异常在 caller cancel 后也被吞成 timeout/abort。
   - 修复：新增 `_AbortTracker`，记录 caller/deadline 谁先触发；`TOOL_TIMEOUT` 只在 deadline 先触发时产生；caller 先触发 -> `ABORTED_BEFORE_DISPATCH`（body 未启动）或 `ABORTED`（body 已启动）；body 的真实异常保留为 `TOOL_ERROR`。
   - 测试：caller cancel + 较长 timeout、caller cancel 后 body 抛错。
2. **malformed `ToolRuntimeError` 让 direct dispatch 抛 `TypeError`**：工具可传非字符串 `name`/`code`。
   - 修复：`exception_failure` 对 name/code 做字符串兜底；结果仍为结构化 `TOOL_ERROR`。
   - 测试：`ToolRuntimeError(name=123, code=123)`。

同时处理：

- approval outcome 使用 exact `str`/白名单，避免 `__hash__`/`__eq__` 异常；
- `snapshot_json` 的通用错误消息走安全格式化；
- 文档记录 timeout drain、schema 子集和错误码。

第三轮阻塞项已清零，等待第四轮独立审查。

### 12.4 第四轮独立审查（2026-12-11）

阻塞项及修复：

1. **body 自己的 `TimeoutError` 被误判为 harness timeout**：Python 3.11+ 两者同类。
   - 修复：捕获 `TimeoutError` 时先看 `future.done()`；done 表示是 body 抛出的错误，原样交给 `TOOL_ERROR`。
   - 测试：`timeout_s=5`，body 立即抛 `TimeoutError` -> `TOOL_ERROR`。
2. **timeout drain 在 caller-first 时吞掉 body 真实异常**：`future.result()` 的异常被 `pass`。
   - 修复：drain 捕获 `body_error`；caller 先触发时重新抛出，让 dispatch 映射 `TOOL_ERROR`；timeout 先触发才返回 `TOOL_TIMEOUT`。
   - 测试：caller cancel 后 body 延迟抛 `RuntimeError` -> `TOOL_ERROR`。
3. **approval exact-str 白名单未真正实现**：`str` 子类可让 set membership 抛异常。
   - 修复：先用 `type(outcome) is str`，再做白名单；hostile `str` 子类 -> `APPROVAL_UNAVAILABLE`。
   - 测试：`__hash__` 抛错的 `str` 子类。
4. **malformed `ToolRuntimeError` 仍可被 hostile `str` 子类绕过**：`isinstance` + truthiness 触发 `__bool__`。
   - 修复：name/code 用 exact `type(...) is str`，不再对不可信子类做 truthiness。
   - 测试：`__bool__` 抛错的 `str` 子类。

同时处理：

- `PreToolDecision` 的 kind/reason/code 使用 exact type 校验；
- `snapshot_json` 的错误消息安全格式化；
- 文档状态与轮次同步。

第四轮阻塞项已清零，等待第五轮独立审查。

### 12.5 第五轮独立审查（2026-12-11）

阻塞项及修复：

1. **timeout-first 时 body 异常可能变成 `TOOL_ERROR`**：deadline 先触发但 body 随后抛错，generic handler 未看 tracker。
   - 修复：generic body exception 先检查 `tracker.first == "timeout"`，命中则返回 `TOOL_TIMEOUT`；`future.done()` 路径改为返回 body 的成功值/重新抛 body 自己的异常，不再把 wait timeout 当成 body 异常。
   - 测试：timeout + body 异常（调用方先/超时先）、timeout 后 render 抛错。
2. **Python 3.10 的 `concurrent.futures.TimeoutError` 未捕获**：3.10 与 builtin 不同类。
   - 修复：同时捕获 `FutureTimeoutError` 和 builtin `TimeoutError`；`requires-python >=3.10` 保持。
3. **hostile message 字符串仍可逃逸**：异常 `__str__` 返回带坏 `__bool__`/`__format__` 的 `str` 子类。
   - 修复：`ToolFailure`/`exception_failure`/`_safe_message`/schema 安全消息统一转 exact `str`，不再对子类做 truthiness/format。
   - 测试：hostile body 异常、hostile render 异常。
4. **缺少 wiki V1-03 实施注记**。
   - 修复：`docs/dsh-wiki/17-migration-saas.md` 增加 V1-03 注记。

同时处理：

- render/presentation_meta 失败统一走 `_output_failure`，deadline 先触发时返回 `TOOL_TIMEOUT`；
- presenter 之后再次检查 deadline/cancel；
- 文档状态/计数同步。

第五轮阻塞项已清零，等待第六轮独立审查。

### 12.6 第六轮独立审查（2026-12-11）

阻塞项及修复：

1. **malformed `ToolRuntimeError` 缺失/不可读 `name`/`code` 时，direct dispatch 抛 `AttributeError`**。
   - 修复：`exception_failure` 用受保护的 `getattr` 读取 name/code；缺失/抛错时回退到异常类型名和 `TOOL_ERROR`。
   - 测试：不调用基类 `__init__` 的 `Incomplete(ToolRuntimeError)`。
2. **§12.5 声称的 timeout 回归测试实际不存在**。
   - 修复：新增 timeout-first body 异常、render 超时压过 render 错误、post-presenter 超时、incomplete `ToolRuntimeError` 测试。
   - 这些测试覆盖第五轮声称但未落地的分支，§12.5 不再作为“已测试”依据。

同时修复：

- `failure_result` 在拼 `Error:` 前先 exact-str 化 message；
- presenter 返回对象的 `isinstance` 检查加异常兜底；
- `max_parallel` 改为 exact `int` 校验；
- wiki 注记补“0 个业务工具”。

第六轮完成条件已满足：

- V1-03 子集：69 passed；
- 全量后端：646 passed + 4 skipped；
- ruff clean；wiki 证据审计 0/0/0/0；
- 六轮审查记录完整；第六轮后无已知阻塞项。

**V1-03 完成并审查通过。**
