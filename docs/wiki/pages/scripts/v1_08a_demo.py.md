# scripts/v1_08a_demo.py

- sha256: 4a66c88c4f0ab7806d3088a99312109267d83c702de9fb770677510896d6a36c
- category: code
- loc: 573
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-08a 消费方演示：完全基于脚本化 LLM 输出与临时 JSONL 会话存储，验证异步委派（并行子代理）、通知、控制（steer/interrupt/cancel）、上下文分叉（fork）、结构化输出与重启恢复等行为。无网络、无凭据，结果写入 `docs/harness-v1/V1-08a-demo.json`，全部 check 通过才退出 0。

## 关键实现

- `DemoAdapter`（L126-L177）：按 `session_id` 排队脚本，`stream` 在 `Condition` 上等待（最长 5 秒），未注册脚本即断言失败；`demo-root` 无脚本时回退为"notice handled N"文本，避免通知触发的回合阻塞。
- 脚本构造（L76-L123）：文本脚本、工具调用脚本、`two_delegate_script`（一次产出两个 `subagent` 工具调用：researcher-a/b）、`gated_text`（Event 门控 + 超时断言）、`error_script`（`FinishChunk(Error(LlmFailure(code="SCRIPTED")))`）。
- 装配（L196-L222）：临时 `JsonlSessionPersistence`、`LlmRuntime` 注册 adapter "p"、`AgentLoop`、`SubagentRuntime(loop, persistence)`、`register_subagent_tools`；建 `demo-root` 会话注册父 agent 后喂两个脚本。
- 委派与 steer（L224-L264）：父回合在子代理未完成前结束（断言两个 gate 未置位），按 `subagent/catalog` 取名与 `childId`，对 researcher-a `send_message` 追加约束并等待子会话出现 steer 与消费。
- 控制语义（L266-L288、L330-L382）：`interrupt` 后子代理 `subagent/end.stopReason == "aborted"`；被 steer 的子代理只产生一次 run pair 且 `completed`；父回合取消后 `turn/end.reason.kind == "aborted"` 而阻塞工具中的子代理仍存活并最终 completed。
- 通知与隔离（L290-L328）：父会话收到 `source.kind == "subagent-settled"` 通知且覆盖 `completed`/`aborted`；子代理脚本失败只产生自身 `stopReason == "error"`，父会话没有 `turn/end reason=error`。
- fork 与结构化输出（L384-L439）：用私有 `_completed_turn_prefix(parent.session)` 作为种子，校验子会话前段事件与种子全等、随后紧跟 `session/end-seed`、header `is_seeded` 且 `delegation_depth == 1`；带 `output_schema` 的激活通过 `structured_output` 工具回传 `{"answer":"42"}`。
- 恢复与产物（L441-L569）：手工构造"有 `subagent/start` 无 `subagent/end`"的孤儿会话并登记 catalog，`runtime.recover("demo-root")` 返回 1 且写入 `aborted`+`orphaned` 诊断，`subagent_registry().snapshot` 显示 `status=aborted`、`interrupted=True`；最后汇总 children/notices/parentTurns/checks 落盘并 `shutdown/dispose/close`。

## 依赖与契约

依赖 `bookfriend.harness.{agent,llm,session,subagent,tools}`，含私有符号 `bookfriend.harness.subagent.runtime._completed_turn_prefix`（L50）与 `DESCRIPTOR_VERSION`、`subagent_registry`（L43-L49）。`sys.path` 插入 `<root>/src`（L20）。仅写 `docs/harness-v1/V1-08a-demo.json`（先 `mkdir(parents=True)`，L561）；会话数据落在 `tempfile.mkdtemp("v1-08a-demo-")`（L197）。无命令行参数与环境变量。

## 风险与边界

- 大量 `wait_until` 默认 8 秒超时（L67-L73、L253、L298 等），CI 慢机或调度抖动会以 `AssertionError` 中断，产物不会写出。
- 临时工作区 `mkdtemp` 未被清理（L197，无对应 `rmtree`），重复运行会在系统临时目录累积会话文件。
- 断言依赖 `subagent/catalog` 事件字段（`childId/name/version`）、`stopReason` 取值与中文无关的英文标签，事件结构演进会同时打破多处断言。
- `DSH_COMMIT` 为硬编码常量（L59），仅写入产物（L538），脚本不校验其与实际依赖版本的关系。
