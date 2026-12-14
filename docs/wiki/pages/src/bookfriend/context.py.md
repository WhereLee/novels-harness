# src/bookfriend/context.py
- sha256: 44a3e74fd9e621e21154c1719797d5c06ffc5b7a571eb606bb84ab2f1e286c06
- category: code
- loc: 266
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义模型上下文预算 ContextBudget（上下文总量、输出预留、压缩触发线、保留近期量、工具结果上限、摘要上限）及其环境变量装载与不变量校验。
- 实现保守的本地 token 估算器 TokenEstimator，按字符类别加权并用 provider 真实 prompt_tokens 做在线校准。
- 为压缩与计量子系统提供默认阈值常量。

## 关键实现
- 默认常量（L11-L16）：context 650000、output_reserve 65536、compact_at 520000、keep_recent 120000、tool_result 120000、compaction_summary 2000；校准夹取范围 MIN/MAX 为 0.55/1.6（L18-L19, L22-L23）。
- `_env_int`（L26-L43）：解析环境变量，支持去掉 `_`/`,` 与 K/M 后缀（如 650K），非法值以中文错误信息抛 ValueError。
- `ContextBudget`（L46-L139）：frozen dataclass；`__post_init__` 校验各值 >0、compact_at < context、compact_at+output_reserve <= context、keep_recent < compact_at、tool_result <= context、compaction_summary < compact_at（L57-L94）；`from_env`（L96-L120）读取 BOOKFRIEND_ 前缀六个环境变量；`compact_trigger_tokens`（L122-L128）取 compact_at 与 context-output_reserve 的较小值；`to_dict`（L130-L139）附带派生字段。
- `_is_wide_char`（L142-L150）：识别 CJK 统一表意、扩展区、假名、韩文等宽字符区间。
- `TokenEstimator.__init__`（L156-L169）：calibration 经夹取，safety_factor=1.06、message_overhead=4.0、tool_overhead=8.0、alpha=0.25。
- `raw_text`（L171-L188）：宽字符 1.0、ASCII 字母数字 0.28、空白 0.25、其他 ASCII 标点 0.55、非 ASCII 0.9。
- `raw_message`（L190-L207）：content 为 str 时直接计，None 记 0，其他 json.dumps 后计；加 message_overhead；tool_calls 额外计 +4；name 计入。`raw_tools`（L212-L220）以 tool_overhead 起算，每个 schema 的 JSON 文本 +2。
- `adjust`（L230-L233）：ceil(raw * calibration * safety_factor)；estimate_text / estimate_message / estimate_messages / estimate_request（L235-L250）为对外估算入口。
- `observe`（L252-L260）：用实际 tokens / raw 估算得到比率，夹取后按 alpha 做指数滑动平均更新 calibration；`to_dict`（L262-L266）输出校准与安全系数。

## 依赖与契约
- 依赖 `novel_harness.config.load_env` 与 os/json/math；环境变量键均以 BOOKFRIEND_ 为前缀。
- 估算口径契约：raw_* 为未校准值，estimate_* 才是含校准与安全系数的上界；observe 接收 raw 估算与 provider 的 prompt_tokens。
- ContextBudget 的派生量 compact_trigger_tokens 是压缩触发判断的对外口径。

## 风险与边界
- 字符权重与开销常数是经验值，仅靠 observe 校准纠偏；calibration 为实例状态，未持久化，进程重启会回到 1.0。
- 环境变量解析用 float 中转，超大数值或小数会被截断/取整，负值最终由 ContextBudget 校验拒绝。
- 估算只覆盖 messages 与 tools 的 JSON 文本，不建模服务端隐藏开销，safety_factor 是唯一的兜底余量。
