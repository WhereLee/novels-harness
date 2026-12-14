# src/bookfriend/harness/context/system_prompt.py
- sha256: 7f13459c2b1f3c682f5b16b0861fd2c5971b25f11ed9a2a643e9b1d0bcf89df9
- category: code
- loc: 311
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供全局系统提示层 SystemPrompt：命名段落、动态上下文、tool_order 的注册与幂等注销。
- 把注册内容渲染为 PromptAssembly（段落、上下文、工具排序、变量插值），并接入 admission 生成 system_updates。
- 定义保留的上下文段落名（agent-instructions、time-context、session-reference，注释说明为 V1-10a 插件保留）。

## 关键实现
- `PromptSection`（L22-L30）/`PromptContext`（L42-L48）/`AssembleContext`（L33-L39）：段落的 order、complete、replacement、retire、interpolate 与上下文的 order、required、interpolate；上下文 text 支持静态字符串或 (AssembleContext) 可调用。
- `SystemPrompt.section`（L61-L101）/`context`（L103-L137）：校验 name 非空、order 为 int（排除 bool），用自增计数器登记并返回幂等 dispose 删除对应条目。
- `tool_order`（L139-L159）：拒绝空名与重复名；dispose 时恢复注册前的 `_tool_order` 快照。
- `_registered_sections`（L169-L176）：同名段落以最后注册者为准；若 default_text 非空且无 "base" 段落，则以 order=-1_000_000 合成 base 段落；最终按 (order, 注册序号) 排序。
- `_ordered_tools`（L178-L204）：无 tool_order 时按名称字母序；有则先把 order 中出现的工具排前（未出现的名称结合 known_names 校验，未知即 ValueError），其余工具按名称排序追加。
- `_interpolate`（L206-L214）：`{{var}}` 替换，变量缺失直接抛 ValueError。
- `assemble`（L216-L288）：注入 sessionId / turn / step / tools 及外部 variables；complete=True 的段落最多一个，存在时只渲染它（L238-L242）；retire 段落被跳过；上下文按 (order, 序号) 排序，suppress=True 时跳过非 required 上下文；system_updates 闭包基于 read_admission 与 assemble_system_admission 产出 SystemUpdate；返回 PromptAssembly（system_messages 为空、sections/contexts/tools 已排序、complete 汇总）。
- `render_prompt`（L291-L299）：拼接段落文本用于诊断；其中对 `retire` 键的判断在渲染产物中恒为假（渲染字典不含 retire 键）。

## 依赖与契约
- 依赖 `..agent.prompt`（PromptAssembly、SystemUpdate）、`..llm.types.ToolSchema`、`..session.session.Session`、`.admission`（assemble_system_admission、read_admission）。
- 段落名约定：同名后注册覆盖先注册；DomainPackRegistry 挂载前会用 section_names / context_names 做冲突检查。
- PromptAssembly.system_updates 为 (retry: bool) -> SystemUpdate 的回调，由执行器在每次组装时调用。

## 风险与边界
- SystemPrompt 内部无锁，注册/注销与 assemble 并发时的可见性不由本文件保证。
- 变量插值只覆盖声明 interpolate=True 的段落与上下文，未定义变量会抛错而非保留占位符。
- render_prompt 的 retire 过滤条件在当前数据结构下不生效，属于诊断函数的冗余分支。
