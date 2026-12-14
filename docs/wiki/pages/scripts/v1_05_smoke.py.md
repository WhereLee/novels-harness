# scripts/v1_05_smoke.py

- sha256: bd2cb016d7a43e5bc3a564d2be83dd1d1a0796b5976e307072e6bb9c7980214a
- category: code
- loc: 157
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

S9 接线证明：用脚本化模型跑两轮 agent，在两轮之间通过公开维护 API `compact_now()` 压缩会话，验证 `compaction/summary` 事件、compact checkpoint 与续写文本，并把摘要写入 `docs/harness-v1/V1-05-wiring.json`。运行 `python scripts/v1_05_smoke.py`，退出码 0/1（L153）。

## 关键实现

- `SUMMARY`（L37-L40）：压缩摘要常量；`ScriptedAdapter`（L43-L65）记录每次 `GenerateOptions`，`purpose=="compaction"` 时回 SUMMARY，否则回 "continued draft"，均含 `BlockStart/TextDelta/UsageChunk(100,20)/FinishChunk(Stop())`。
- 装配（L68-L94）：`SystemPrompt(default_text=...)` 且 `prompt.context("time-context","2026-12-11")`（L72-L73）；`TokenMeter`；`LlmSummarizer(runtime, provider="scripted", model="small")`；`BasicCompactionEngine(ask_model, meter, CompactSpec(context_window=200_000, threshold_ratio=0.9, retain_tokens=0, summary_max_tokens=256), provider, model)`（L76-L87）；`AgentLoop(llm, tool_registry=ToolRegistry(), system_prompt=prompt, token_meter=meter, compaction=engine)`（L88-L94）。
- 两轮与压缩（L95-L106）：首轮提问为提示句加 `"notes " * 400` 撑大用量；`handle.compact_now()` 返回 compaction 句柄或 None；第二轮 "Continue the marsh chapter."；结束前 `handle.dispose()`。
- 事件统计（L108-L124）：筛 `turn/end`、`compaction/summary`、以及 `source.kind=="compact-checkpoint"` 的 `user/message`（L110-L116）；`session.derive_messages()` 后取所有 assistant 文本块列表。
- 产物与判定（L125-L146）：含 session、seq、model_calls、`compaction_id`、summary_count、checkpoint_count、`shadowed_seqs`、`turn_end` 原因 kind、`final_assistant_text`、`derived_roles`、`event_types`；pass 需同时满足 summaries 非空、checkpoint 非空、`turn_end=="completed"`、最终助手文本等于 "continued draft"。
- 写盘（L147-L153）：`Path("docs/harness-v1/V1-05-wiring.json").write_text(...)`，打印 JSON，按 verdict 返回 0/1。

## 依赖与契约

依赖 `bookfriend.harness` 的 agent/compaction/context/llm/meter/session/tools 子包（脚本未插入 sys.path，需已安装包或 `PYTHONPATH=src`）。输出为相对路径，须在仓库根执行，脚本不创建目录、不写 provenance；无环境变量、无网络。

## 风险与边界

- `compact_now()` 返回 None 时 `compaction_id` 为 None、`shadowed_seqs` 为空，判定不直接要求 `compaction_id`，仅靠 summaries/checkpoint 存在间接约束。
- `"continued draft"` 与 `SUMMARY` 文本是硬编码比对值，改文案或改 summarizer 输出即判失败。
- 相对路径写文件且不建目录：cwd 不在仓库根时抛 FileNotFoundError，进程非零退出且无产物。
- 断言依赖固定 `context_window=200_000` 与 `threshold_ratio=0.9`，阈值语义随引擎实现变化时脚本不报错、仅 verdict 可能翻转。
