# tests/test_probe_judge.py
- sha256: 4aee04fce100ce3461cd231ed9f2723a6080b3a80dc6ed3f9c6f4e8614d4a383
- category: test
- loc: 148
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 ProbeJudge 的触发条件：无 judge 评分项时不调用模型直接通过。
- 验证 JSON 输出解析（passed/reason）、失败裁决、字符串 "false"、围栏代码块。
- 验证非 JSON 输出与模型调用异常时的保守失败与 usage 计数。
- 验证非 dict 的 expect 视为无评分项，以及提示词确实携带问题/评分标准/答案。

## 关键实现
- `FakeJudgeClient`（L10-L32）：chat 记录 messages，可抛异常；默认返回含 tokens 11/3 与 cached_tokens=2 的 LLMResponse。
- `make_probe`（L35-L41）：构造固定问题的 ProbeCase，expect 可定制。
- `test_judge_without_rubric_passes_without_calling_the_model`（L44-L54）：无 judge 键或用例含 must_include 时返回 (True, "", {}) 且 client.calls 为空。
- `test_judge_reads_passed_and_reason_from_json`（L57-L70）：passed True、reason 透传，usage 含 llm_calls=1 与三项 token 计数。
- `test_judge_reports_failure_from_json`（L73-L82）：passed False 且 reason 含"回避了问题"。
- `test_judge_treats_string_false_as_false`（L85-L92）：passed 为字符串 "false" 时判失败。
- `test_judge_accepts_fenced_json`（L95-L103）：```json 围栏内 JSON 可解析，reason 为 "ok"。
- `test_judge_fails_when_output_is_not_json`（L106-L115）/`test_judge_fails_when_the_model_call_explodes`（L118-L127）：非 JSON 与调用异常均返回失败、非空 reason 且 llm_calls=1。
- `test_judge_treats_non_dict_expect_as_no_rubric`（L130-L136）：expect 为字符串时直接通过且不调用模型。
- `test_judge_sends_question_rubric_and_answer_to_the_model`（L139-L148）：首条消息 role=system，末条 content 同时含问题、评分标准与答案正文。

## 依赖与契约
- 依赖 bookfriend.probe_judge.ProbeJudge、bookfriend.knowledge.ProbeCase、harness.llm.compat.LLMResponse。
- 契约：judge(probe, answer) 返回 (bool, reason str, usage dict)；usage 至少含 llm_calls/prompt_tokens/completion_tokens/cached_tokens；评分项由 probe.expect["judge"] 提供。
- 纯内存，无网络调用。

## 风险与边界
- 解析容错仅围绕 JSON 子串/围栏/字符串布尔，若模型输出格式演进（例如嵌套字段）会判失败。
- 断言 usage 键名，客户端 token 字段改名会破坏。
- 未覆盖超长答案截断或 judge 提示词注入防护。
